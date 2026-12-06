# Colour-clustered ID map from an object's base colour texture (numpy + Pillow only).
# A Tripo model is one mesh with one texture, so Painter's baked ID map is flat; grouping the base colour in CIE Lab
# gives Painter a flat ID map in the same UV layout so material layers can be masked per region.
import os

import numpy as np
from PIL import Image

# Well-separated ID colours: same region rank always gets the same colour.
PALETTE = [
    (255, 0, 0),      # red
    (0, 255, 0),      # green
    (0, 0, 255),      # blue
    (255, 255, 0),    # yellow
    (0, 255, 255),    # cyan
    (255, 0, 255),    # magenta
    (255, 128, 0),    # orange
    (128, 0, 255),    # purple
    (0, 255, 128),    # spring green
    (255, 0, 128),    # rose
    (128, 255, 0),    # lime
    (0, 128, 255),    # azure
]


def preview_path(out_png):
    base = out_png[:-4] if out_png.lower().endswith('.png') else out_png
    return base + '_preview.jpg'


def _srgb_to_lab(rgb_u8):
    """(N, 3) uint8 sRGB -> (N, 3) float32 CIE Lab (D65)."""
    rgb = rgb_u8.astype(np.float32) * (1.0 / 255.0)
    lin = np.where(rgb <= 0.04045, rgb * (1.0 / 12.92), ((rgb + 0.055) * (1.0 / 1.055)) ** 2.4)
    # sRGB to CIE XYZ (D65), divided by the D65 white point (0.95047, 1.0, 1.08883)
    x = (0.4124564 * lin[:, 0] + 0.3575761 * lin[:, 1] + 0.1804375 * lin[:, 2]) * (1.0 / 0.95047)
    y = (0.2126729 * lin[:, 0] + 0.7151522 * lin[:, 1] + 0.0721750 * lin[:, 2])
    z = (0.0193339 * lin[:, 0] + 0.1191920 * lin[:, 1] + 0.9503041 * lin[:, 2]) * (1.0 / 1.08883)
    eps = 0.008856
    fx = np.where(x > eps, np.cbrt(x), 7.787 * x + 16.0 / 116.0)
    fy = np.where(y > eps, np.cbrt(y), 7.787 * y + 16.0 / 116.0)
    fz = np.where(z > eps, np.cbrt(z), 7.787 * z + 16.0 / 116.0)
    return np.stack((116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)), axis=1)


def _nearest(lab, centers, chunk=65536):
    """Index of the nearest centre in Lab space for each row, in chunks so 4K stays small in RAM."""
    n = lab.shape[0]
    out = np.empty(n, dtype=np.int16)
    c2 = np.sum(centers * centers, axis=1)  # ||x - c||^2 = ||x||^2 + ||c||^2 - 2 x.c; ||x||^2 is constant per row
    for i in range(0, n, chunk):
        blk = lab[i:i + chunk]
        d = c2[None, :] - 2.0 * (blk @ centers.T)
        out[i:i + chunk] = np.argmin(d, axis=1)
    return out


def _kmeans(lab, k, max_iter=25, seed=0):
    """Deterministic k-means++ clustering in Lab space. Returns (k, 3) float32 centres."""
    rng = np.random.default_rng(seed)
    n = lab.shape[0]
    # Subsample if very large so k-means++ init stays fast while still deterministic
    fit = lab[rng.choice(n, 100000, replace=False)] if n > 100000 else lab
    m = fit.shape[0]
    centers = np.empty((k, 3), dtype=np.float32)
    centers[0] = fit[int(rng.integers(m))]
    min_d2 = np.sum((fit - centers[0]) ** 2, axis=1)
    for c in range(1, k):
        total = float(min_d2.sum())
        if total <= 1e-12:
            idx = int(rng.integers(m))
        else:
            probs = (min_d2 / total).astype(np.float64)
            probs /= probs.sum()
            idx = int(rng.choice(m, p=probs))
        centers[c] = fit[idx]
        d2 = np.sum((fit - centers[c]) ** 2, axis=1)
        np.minimum(min_d2, d2, out=min_d2)

    for _ in range(max_iter):
        labels = _nearest(fit, centers)
        new_centers = centers.copy()
        for c in range(k):
            pts = fit[labels == c]
            if pts.shape[0] > 0:
                new_centers[c] = pts.mean(axis=0)
        if np.max(np.abs(new_centers - centers)) < 1e-3:
            centers = new_centers
            break
        centers = new_centers
    return centers


def _mode_filter(labels, k, passes=2):
    """3x3 majority filter to remove isolated specks; transparent pixels (-1) are untouched."""
    h, w = labels.shape
    if h < 3 or w < 3:
        return labels
    cur = labels
    for _ in range(passes):
        pad = np.pad(cur, 1, mode='edge')
        best_cnt = np.zeros((h, w), dtype=np.uint8)
        best_lbl = cur.copy()
        for c in range(k):
            m = (pad == c).astype(np.uint8)
            cnt = (m[0:h, 0:w] + m[0:h, 1:w + 1] + m[0:h, 2:w + 2]
                   + m[1:h + 1, 0:w] + m[1:h + 1, 1:w + 1] + m[1:h + 1, 2:w + 2]
                   + m[2:h + 2, 0:w] + m[2:h + 2, 1:w + 1] + m[2:h + 2, 2:w + 2])
            better = cnt > best_cnt
            best_cnt = np.where(better, cnt, best_cnt)
            best_lbl = np.where(better, c, best_lbl)
        cur = np.where(cur < 0, -1, best_lbl)
    return cur


EMPTY_MAX = 3          # a pixel whose channels are all at most this is the texture's empty (black) space


def _used(arr):
    """Pixels that belong to the object: not transparent and not the pure black of the texture's empty space."""
    return (arr[..., 3] > 0) & (arr[..., :3].max(axis=-1) > EMPTY_MAX)


def make(basecolor_png, out_png, count=5):
    """Cluster basecolor_png into `count` (2..12) colour regions, write the flat ID PNG and a 512 px blended preview."""
    k = int(count)
    if not 2 <= k <= 12:
        raise ValueError('count must be between 2 and 12')
    with Image.open(basecolor_png) as img:
        # the texture's empty space (outside the UV islands) is transparent or pure black in Tripo's maps: it is not
        # a region of the object, so it is left out like transparent pixels (else it takes one of the regions)
        has_alpha = True
        src = img.convert('RGBA')
        w, h = src.size
        if max(w, h) > 1024:
            scale = 1024.0 / max(w, h)
            small = src.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.BILINEAR)
        else:
            small = src.copy()
        small_arr = np.asarray(small)
        if has_alpha:
            sm_opaque = _used(small_arr)
            sm_rgb = small_arr[:, :, :3][sm_opaque]
        else:
            sm_rgb = small_arr.reshape(-1, 3)
        if sm_rgb.shape[0] == 0:
            raise ValueError('Image has no opaque pixels')
        centers = _kmeans(_srgb_to_lab(sm_rgb), k)

        # Assign every full-size pixel in row chunks to keep peak memory small on 4K maps
        full_arr = np.asarray(src)
        labels = np.full((h, w), -1, dtype=np.int16)
        step = max(1, (256 * 1024) // max(1, w))
        for y0 in range(0, h, step):
            y1 = min(h, y0 + step)
            blk = full_arr[y0:y1]
            if has_alpha:
                op = _used(blk)
                if np.any(op):
                    lbl = np.full((y1 - y0, w), -1, dtype=np.int16)
                    lbl[op] = _nearest(_srgb_to_lab(blk[:, :, :3][op]), centers)
                    labels[y0:y1] = lbl
            else:
                lab = _srgb_to_lab(blk.reshape(-1, 3))
                labels[y0:y1] = _nearest(lab, centers).reshape(y1 - y0, w)

        labels = _mode_filter(labels, k, passes=2)

        # Region stats (share and mean base colour), sorted largest first
        rgb_full = full_arr[:, :, :3]
        total_opaque = int(np.count_nonzero(labels >= 0))
        if total_opaque == 0:
            raise ValueError('Image has no opaque pixels')
        stats = []
        for c in range(k):
            mask = labels == c
            cnt = int(np.count_nonzero(mask))
            if cnt == 0:
                continue
            mean_rgb = [int(round(float(v))) for v in rgb_full[mask].mean(axis=0)]
            stats.append((cnt, c, mean_rgb))
        stats.sort(key=lambda x: (-x[0], x[1]))

        # Map cluster indices -> fixed palette colours in rank order; transparent stays black
        lut = np.zeros((k + 1, 3), dtype=np.uint8)   # index k is transparent (-1 -> k)
        regions = []
        for idx, (cnt, old_c, mean_rgb) in enumerate(stats):
            col = list(PALETTE[idx])
            lut[old_c] = col
            regions.append({
                'id': idx + 1,
                'color': col,
                'mean': mean_rgb,
                'share': round(cnt / total_opaque, 4),
            })

        idx_img = np.where(labels < 0, k, labels)
        id_rgb = lut[idx_img]
        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        id_im = Image.fromarray(id_rgb, mode='RGB')
        id_im.save(out_png)

        # 512 px preview: ID map blended 50% over base colour
        base_im = src.convert('RGB')
        if max(w, h) > 512:
            base_im.thumbnail((512, 512), Image.Resampling.LANCZOS)
            id_prev = id_im.resize(base_im.size, Image.Resampling.NEAREST)
        else:
            id_prev = id_im
        Image.blend(base_im, id_prev, 0.5).save(preview_path(out_png), quality=88)

    return {'file': out_png, 'size': [w, h], 'regions': regions}
