"""Measure a reference walk clip and compare our render with it. Plain Python with Pillow and numpy (not Blender).

  python refmatch.py calib    ref_frames_dir rest_frame calib.json [--mesh-length 2.0 --mesh-height H] [--diff]
  python refmatch.py paws     ref_frames_dir calib.json first last [step]        # or a render dir instead of ref frames
  python refmatch.py iou      ref_frames_dir render_dir calib.json n [--tiles out.jpg]
  python refmatch.py bones    ref_frames_dir joints.json calib.json out.jpg front|hind f1 f2 ...
  python refmatch.py overlay  ref_frames_dir render_dir calib.json out_dir n [--joints joints.json]
  python refmatch.py head     ref_frames_dir render_dir calib.json n             # nose and ear height per frame, both
  python refmatch.py sync     ref_frames_dir render_dir calib.json n [--span 3]  # best time offset (start, ref_fps)
  python refmatch.py grid     ref_frames_dir calib.json out.jpg f1 f2 ...       # frames with world x / z drawn on them
  python refmatch.py diff     ref_frames_dir render_dir calib.json out_dir n | --frames 61,81,98   # red = missing, green = extra
  python refmatch.py parts    ref_frames_dir parts_render_dir calib.json out.jpg n | --frames 61,81   # overlap part by part

ref_frames_dir holds the reference as 0001.png ... (ffmpeg -i ref.mp4 dir/%04d.png). The animal must face LEFT, be
darker than a plain backdrop, and be seen from the side. render_dir is what match_cam.py wrote.

calib.json: "masks": a folder of masks made by ref_masks.py (BEN2) - use it whenever the model is on the machine; the
threshold settings below are the fallback. Then: width, height, pxm (reference pixels per model metre), nose_px, ground_py, scale (render scale, 0.5),
dark (how much darker than the backdrop counts as the animal, default 45; with "mode": "diff" how much it must
differ, darker or brighter - use that with dark 10 when the backdrop is mid-grey; add "shadow": 40 when the clip has a soft
shadow on the floor and "fill": "small" when the animal crouches, jumps or lies down), ref_fps, anim_fps, start (reference frame,
0-based and may be fractional, that our frame 1 lines up with).

Why measure instead of looking: reading a half-transparent overlay by eye gets left/right and ahead/behind wrong.
'paws' gives touch-down and lift-off frames and positions; 'iou' gives one number per region to tune against."""
import sys, json, math, os
import numpy as np
from PIL import Image, ImageDraw

def load_calib(p):
    K = json.load(open(p)); K.setdefault("scale", 0.5); K.setdefault("dark", 45); K.setdefault("ref_fps", 24); K.setdefault("anim_fps", 30); K.setdefault("start", 0.0)
    return K
def ref_img(d, i, K):
    im = Image.open(os.path.join(d, "%04d.png" % (i + 1))).convert("RGB")
    im = im.resize((int(K["width"] * K["scale"]), int(K["height"] * K["scale"]))); im.info["ri"] = i
    return im
def ref_mask(im, K):
    if K.get("masks"):                                   # masks made once by ref_masks.py (BEN2): the best outline there is
        p = os.path.join(K["masks"], "%04d.png" % (im.info["ri"] + 1))
        return np.asarray(Image.open(p).convert("L").resize(im.size)) > 128
    a = np.asarray(im).astype(float); bg = a[:20, :20].mean(); g = a.mean(axis=2)
    if K.get("mode") != "diff": return g < bg - K["dark"]
    # "mode": "diff" - for a mid-grey backdrop, where the lit parts of the animal are BRIGHTER than the backdrop and the
    # shaded parts darker: anything that differs from the backdrop counts, and the holes this leaves in the body (where
    # the animal happens to be the backdrop's own grey) are filled. Only above the belly: a gap between two crossing
    # legs is a real hole.
    m = np.abs(g - bg) > K["dark"]
    if K.get("shadow"):
        # a soft shadow on the floor counts as "differs from the backdrop" and glues itself to the paws. In the strip
        # near the ground only what is MUCH darker than the backdrop is the animal ("shadow": 40 or so), and anything
        # thinner than a paw (the dark contact line under it) is dropped.
        from scipy.ndimage import binary_opening
        top = int((K["ground_py"] - 0.14 * K["pxm"]) * K["scale"])
        m[top:] = binary_opening((bg - g[top:]) > K["shadow"], structure=np.ones((max(3, int(0.03 * K["pxm"] * K["scale"])), 1)))
    if K.get("fill") == "small":
        # fill only small holes, wherever they are: for an animal that crouches or dives, the "above the belly" rule
        # below would leave the body full of holes or fill the gaps between its legs
        from scipy.ndimage import binary_fill_holes, label
        lab, n = label(binary_fill_holes(m) & ~m)
        if n:
            area = np.bincount(lab.ravel()); small = area < 0.012 * (K["pxm"] * K["scale"]) ** 2; small[0] = False
            m = m | small[lab]
        return m
    try:
        from scipy.ndimage import binary_fill_holes                        # fast; Pillow's flood fill takes ~1 s a frame
        holes = binary_fill_holes(m) & ~m
    except ImportError:
        f = Image.fromarray((np.pad(m, 1) * 255).astype(np.uint8)).copy()  # .copy(): fromarray alone is read-only and the fill does nothing
        ImageDraw.floodfill(f, (0, 0), 128)                                 # padded by 1, so the flood starts outside the picture
        holes = np.asarray(f)[1:-1, 1:-1] == 0
    holes[int((K["ground_py"] - 0.45 * K["pxm"]) * K["scale"]):] = False
    return m | holes
def our_mask(d, f): return np.asarray(Image.open(os.path.join(d, "%04d.png" % (f + 1))).convert("RGBA"))[:, :, 3] > 128
def ref_index(f, K): return int(round(K["start"] + f * K["ref_fps"] / K["anim_fps"]))
def opt(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

cmd = sys.argv[1]
if cmd == "calib":
    d, rest, outp = sys.argv[2], int(sys.argv[3]), sys.argv[4]
    im = Image.open(os.path.join(d, "%04d.png" % (rest + 1))).convert("RGB"); a = np.asarray(im).astype(float)
    diff = "--diff" in sys.argv                    # mid-grey backdrop: the animal is partly brighter than it
    m = (np.abs(a.mean(axis=2) - a[:40, :40].mean()) > 10) if diff else (a.mean(axis=2) < a[:40, :40].mean() - 45)
    ys, xs = np.nonzero(m); L = float(opt("--mesh-length", 2.0)); H = opt("--mesh-height")
    pxm_len = float(xs.max() - xs.min()) / L
    K = {"width": im.width, "height": im.height, "pxm": round(pxm_len, 1), "nose_px": int(xs.min()), "ground_py": int(ys.max()) - 3, "scale": 0.5, "dark": 45,
         "ref_fps": 24, "anim_fps": 30, "start": 0.0}
    if diff: K.update({"mode": "diff", "dark": 10})
    if H:
        pxm_h = float(ys.max() - ys.min()) / float(H); K["pxm"] = round((pxm_len + pxm_h) / 2, 1)
        print("CALIB pixels per metre: by length %.0f, by height %.0f -> using %.0f (they differ when the generated mesh is not the same shape as the picture)" % (pxm_len, pxm_h, K["pxm"]))
    json.dump(K, open(outp, "w"), indent=1)
    print("CALIB", K, "\nCALIB next: render the rest pose with match_cam.py and run 'iou' on that one frame: a good calibration gives > 0.90.\nCALIB set ref_fps, and 'start' once you know which reference frame our frame 1 should line up with.")

elif cmd == "paws":
    d, K = sys.argv[2], load_calib(sys.argv[3]); a, b = int(sys.argv[4]), int(sys.argv[5]); st = int(sys.argv[6]) if len(sys.argv) > 6 else 2
    is_ref = not os.path.exists(os.path.join(d, "0001.png")) or np.asarray(Image.open(os.path.join(d, "0001.png"))).shape[2] == 3
    g = int(K["ground_py"] * K["scale"]); pxm = K["pxm"] * K["scale"]; nose = K["nose_px"] * K["scale"]
    for f in range(a, b + 1, st):
        m = ref_mask(ref_img(d, f, K), K) if is_ref else our_mask(d, f)
        cols = m[g - 12:g - 6].all(axis=0); segs = []; i = 0
        while i < len(cols):
            if cols[i]:
                j = i
                while j < len(cols) and cols[j]: j += 1
                if j - i >= 12: segs.append("[%.2f..%.2f]" % (1.0 - (i - nose) / pxm, 1.0 - (j - nose) / pxm))
                i = j
            else: i += 1
        print("PAWS f%03d" % f, " ".join(segs))
    print("PAWS each [front..rear] is a paw on the ground, in model x. A paw appearing = touch-down, disappearing = lift-off;\nPAWS its speed while planted is the treadmill speed. Far-side paws show late and narrow (perspective): trust the near ones.")

elif cmd == "diff":
    # The difference itself: RED = the reference is there and we are not, GREEN = we are there and the reference is
    # not, grey = both. A half-transparent overlay hides exactly this (blue on grey reads as "roughly the same").
    # Prints, per frame, how much red and green there is and where their middles are, in model units.
    d, rd, K, outd = sys.argv[2], sys.argv[3], load_calib(sys.argv[4]), sys.argv[5]
    fr = [int(x) for x in opt("--frames").split(",")] if opt("--frames") else list(range(1, int(sys.argv[6]) + 1))
    # (for a front or three-quarter calibration the printed "x" is across that picture, not the animal's length)
    sc = K["scale"]; pxm = K["pxm"] * sc; n0 = K.get("nose_px", K.get("ox", 0) - K["pxm"]) * sc; g = K.get("ground_py", K.get("oy", 0)) * sc; tiles = []
    os.makedirs(outd, exist_ok=True)
    for f in fr:
        im = ref_img(d, ref_index(f - 1, K), K); R = ref_mask(im, K); O = our_mask(rd, f - 1)
        a = np.full(R.shape + (3,), 255, np.uint8); a[R & O] = (175, 175, 175); a[R & ~O] = (225, 30, 30); a[O & ~R] = (30, 170, 60)
        def mid(M):
            ys, xs = np.nonzero(M)
            return "%.3f u2 around x %.2f z %.2f" % (M.sum() / pxm ** 2, 1 - (xs.mean() - n0) / pxm, (g - ys.mean()) / pxm) if len(xs) else "none"
        print("DIFF f%-4d overlap %.3f | red (missing) %s | green (extra) %s" % (f, (R & O).sum() / max(1, (R | O).sum()), mid(R & ~O), mid(O & ~R)))
        t = Image.fromarray(a)
        if opt("--frames"):
            ys, xs = np.nonzero(R | O); t = t.crop((max(0, xs.min() - 25), max(0, ys.min() - 25), min(t.width, xs.max() + 25), min(t.height, ys.max() + 15)))
            t = t.resize((t.width * 2, t.height * 2)); ImageDraw.Draw(t).text((6, 4), "f%d" % f, fill=(0, 0, 0)); tiles.append(t)
        else: t.save(os.path.join(outd, "%04d.png" % f))
    if tiles:
        w = max(t.width for t in tiles); h = max(t.height for t in tiles); cols = 3
        W = Image.new("RGB", (w * cols, h * ((len(tiles) + cols - 1) // cols)), (255, 255, 255))
        for i, t in enumerate(tiles): W.paste(t, ((i % cols) * w, (i // cols) * h))
        p = os.path.join(outd, "diff_%d.jpg" % fr[0]); W.save(p, quality=90); print("DIFF sheet", p)

elif cmd == "parts":
    # Part by part. parts_dir = our render with match_cam.py --parts (each body part its own colour). The reference
    # has no parts of its own, so each of its pixels takes the part of the nearest pixel of ours. Then for every part:
    # overlap of "the reference's share of it" with ours. One low part among high ones is the part to fix; the whole
    # number hides it. Writes a sheet (reference coloured by part | ours | red-green difference) and prints the table.
    from scipy.ndimage import distance_transform_edt
    d, pd, K, outp = sys.argv[2], sys.argv[3], load_calib(sys.argv[4]), sys.argv[5]
    fr = [int(x) for x in opt("--frames").split(",")] if opt("--frames") else list(range(1, int(sys.argv[6]) + 1))
    NAMES = ["head", "trunk", "tail", "arm_left", "arm_right", "leg_left", "leg_right"]
    PAL = np.array([(255, 234, 0), (160, 182, 229), (214, 151, 229), (243, 160, 111), (255, 208, 214), (111, 208, 142), (202, 239, 202)], float)   # what match_cam.py --parts renders
    rows = []; tiles = []
    for f in fr:
        ri = ref_index(f - 1, K)
        if not os.path.exists(os.path.join(d, "%04d.png" % (ri + 1))): break
        im = ref_img(d, ri, K); R = ref_mask(im, K)
        o = np.asarray(Image.open(os.path.join(pd, "%04d.png" % f)).convert("RGBA").resize(im.size)).astype(float); O = o[:, :, 3] > 128
        lab = np.argmin(((o[:, :, None, :3] - PAL[None, None]) ** 2).sum(axis=3), axis=2); lab[~O] = -1
        idx = distance_transform_edt(~O, return_distances=False, return_indices=True); rlab = lab[idx[0], idx[1]]; rlab[~R] = -1
        row = [f]
        for p in range(7):
            a, b = rlab == p, lab == p; row.append((a & b).sum() / max(1, (a | b).sum()))
        rows.append(row)
        if opt("--frames"):
            def paint(L):
                a = np.full(L.shape + (3,), 255, np.uint8)
                for p in range(7): a[L == p] = PAL[p]
                return a
            df = np.full(R.shape + (3,), 255, np.uint8); df[R & O] = (190, 190, 190); df[R & ~O] = (225, 30, 30); df[O & ~R] = (30, 170, 60)
            ys, xs = np.nonzero(R | O); box = (max(0, xs.min() - 20), max(0, ys.min() - 20), min(R.shape[1], xs.max() + 20), min(R.shape[0], ys.max() + 14))
            t = Image.fromarray(np.hstack([paint(rlab), paint(lab), df][i][box[1]:box[3], box[0]:box[2]] for i in range(3)) if False else np.hstack([x[box[1]:box[3], box[0]:box[2]] for x in (paint(rlab), paint(lab), df)]))
            ImageDraw.Draw(t).text((6, 4), "f%d   reference | ours | red = missing, green = extra      " % f + "  ".join("%s %.2f" % (NAMES[p], row[p + 1]) for p in range(7)), fill=(0, 0, 0)); tiles.append(t)
    A = np.array(rows)
    print("PARTS frames %d | " % len(A) + " | ".join("%s %.3f" % (NAMES[p], A[:, p + 1].mean()) for p in range(7)))
    for p in range(7): print("PARTS %-9s worst frames: %s" % (NAMES[p], " ".join("f%d:%.2f" % (A[i, 0], A[i, p + 1]) for i in np.argsort(A[:, p + 1])[:6])))
    if tiles:
        w = max(t.width for t in tiles); W = Image.new("RGB", (w, sum(t.height for t in tiles)), (255, 255, 255)); y = 0
        for t in tiles: W.paste(t, (0, y)); y += t.height
        W.save(outp, quality=90); print("PARTS sheet", outp)

elif cmd == "grid":
    # A reference frame with the model's own x and z drawn on it, to read poses off a clip in which the animal moves
    # (a jump, a pounce): where the pelvis is, where each toe tip is. pose_clip.py takes the same numbers.
    d, K, outp = sys.argv[2], load_calib(sys.argv[3]), sys.argv[4]; frames = [int(x) for x in sys.argv[5:]]; tiles = []
    sc = K["scale"]; pxm = K["pxm"] * sc; n0 = K["nose_px"] * sc; g = K["ground_py"] * sc
    for f in frames:
        im = ref_img(d, f, K); dr = ImageDraw.Draw(im); w, h = im.size
        x = math.ceil((1.0 - (w - n0) / pxm) * 5) / 5.0
        while 1.0 - (x * 1.0 - 1.0) * 0 and n0 + (1.0 - x) * pxm >= 0:
            px = n0 + (1.0 - x) * pxm
            if px <= w: dr.line((px, 0, px, h), fill=(255, 60, 60) if abs(x) < 1e-6 else (120, 160, 255), width=1); dr.text((px + 2, 2), "%.1f" % x, fill=(0, 0, 160))
            x += 0.2
        z = 0.0
        while g - z * pxm >= 0:
            py = g - z * pxm; dr.line((0, py, w, py), fill=(255, 60, 60) if z == 0 else (120, 160, 255), width=1); dr.text((2, py - 11), "%.1f" % z, fill=(0, 0, 160)); z += 0.2
        dr.text((60, 16), "ref frame %d" % f, fill=(200, 0, 0)); tiles.append(im)
    cols = 1 if len(tiles) == 1 else 2; w, h = tiles[0].size
    W = Image.new("RGB", (w * cols, h * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles): W.paste(t, ((i % cols) * w, (i // cols) * h))
    W.save(outp, quality=90); print("GRID", outp, "- vertical lines: world x every 0.2 (standing nose = 1.0), horizontal: height z every 0.2")

elif cmd == "sync":
    # Find the time offset: which reference frame our frame 1 lines up with ("start"), and how many reference frames
    # one of our seconds covers ("ref_fps"). The paws reading gets start to within a frame or two; one frame off costs
    # several points of overlap, and a generated clip does not repeat evenly, so sweep it on the first render.
    d, rd, K = sys.argv[2], sys.argv[3], load_calib(sys.argv[4]); n = int(sys.argv[5]); span = float(opt("--span", 3.0))
    O = [our_mask(rd, f) for f in range(n)]; cache = {}
    def rmask(ri):
        if ri not in cache: cache[ri] = ref_mask(ref_img(d, ri, K), K)
        return cache[ri]
    res = []
    for fps in sorted({K["ref_fps"], round(K["ref_fps"] - 0.5, 2), round(K["ref_fps"] + 0.5, 2)}):
        for ds in np.arange(-span, span + 0.01, 0.25):
            st = K["start"] + ds
            if st < 0 or not os.path.exists(os.path.join(d, "%04d.png" % (int(round(st + (n - 1) * fps / K["anim_fps"])) + 1))): continue
            v = [(rmask(int(round(st + f * fps / K["anim_fps"]))) & O[f]).sum() / max(1, (rmask(int(round(st + f * fps / K["anim_fps"]))) | O[f]).sum()) for f in range(n)]
            res.append((float(np.mean(v)), st, fps))
    res.sort(reverse=True)
    now = [r for r in res if abs(r[1] - K["start"]) < 1e-6 and abs(r[2] - K["ref_fps"]) < 1e-6]
    print("SYNC now: start %.2f ref_fps %.2f -> whole %.3f" % (K["start"], K["ref_fps"], now[0][0] if now else -1))
    for r in res[:5]: print("SYNC start %.2f ref_fps %.2f -> whole %.3f" % (r[1], r[2], r[0]))
    print("SYNC put the best pair in calib.json if it is clearly better; a different ref_fps means the cycle length is a little off")

elif cmd in ("iou", "overlay"):
    d, rd, K = sys.argv[2], sys.argv[3], load_calib(sys.argv[4])
    if cmd == "iou":
        n = int(sys.argv[5]); rows = []
        for f in range(n):
            ri = ref_index(f, K)
            if not os.path.exists(os.path.join(d, "%04d.png" % (ri + 1))): break
            rm = ref_mask(ref_img(d, ri, K), K); om = our_mask(rd, f)
            g = int(K["ground_py"] * K["scale"]); belly = g - int(0.43 * K["pxm"] * K["scale"]); half = rm.shape[1] // 2
            i = lambda A, B: (A & B).sum() / max(1, (A | B).sum())
            rows.append((f, i(rm, om), i(rm[belly:, :half], om[belly:, :half]), i(rm[belly:, half:], om[belly:, half:]), i(rm[:belly], om[:belly])))
        A = np.array(rows)
        print("IOU frames %d | whole %.3f (min %.3f) | front legs %.3f | hind legs + tail %.3f | body + head %.3f" % (len(A), A[:, 1].mean(), A[:, 1].min(), A[:, 2].mean(), A[:, 3].mean(), A[:, 4].mean()))
        print("IOU front by frame:", " ".join("%d:%.2f" % (r[0], r[2]) for r in rows[::3]))
        print("IOU hind  by frame:", " ".join("%d:%.2f" % (r[0], r[3]) for r in rows[::3]))
        print("IOU thin legs punish a 5 cm offset hard: ~0.65-0.70 on the legs with body ~0.93 is a close match for a hand-keyed cycle.")
        t = opt("--tiles")
        if t:
            worst = sorted({int(A[A[:, 2].argmin(), 0]), int(A[A[:, 3].argmin(), 0]), int(A[len(A) // 4, 0]), int(A[3 * len(A) // 4, 0])}); tiles = []
            for f in worst:
                im = ref_img(d, ref_index(f, K), K); om = our_mask(rd, f)
                edge = om & ~(np.roll(om, 2, 0) & np.roll(om, -2, 0) & np.roll(om, 2, 1) & np.roll(om, -2, 1))
                a = np.asarray(im).copy(); a[edge] = (255, 30, 30); im = Image.fromarray(a); ImageDraw.Draw(im).text((8, 6), "frame %d" % f, fill=(0, 0, 0)); tiles.append(im)
            W = Image.new("RGB", (tiles[0].width * 2, tiles[0].height * ((len(tiles) + 1) // 2)))
            for k, im in enumerate(tiles): W.paste(im, ((k % 2) * im.width, (k // 2) * im.height))
            W.save(t, quality=88); print("IOU worst frames with our outline in red:", t)
    else:
        outd, n = sys.argv[5], int(sys.argv[6]); J = json.load(open(opt("--joints"))) if opt("--joints") else None
        os.makedirs(outd, exist_ok=True)
        for f in range(n):
            ri = ref_index(f, K)
            if not os.path.exists(os.path.join(d, "%04d.png" % (ri + 1))): break
            ref = ref_img(d, ri, K); r = np.asarray(ref)
            o = np.asarray(Image.open(os.path.join(rd, "%04d.png" % (f + 1))).convert("RGBA")); om = o[:, :, 3] > 128
            a = r.astype(float).copy(); a[om] = a[om] * 0.45 + o[:, :, :3][om].astype(float) * 0.55
            b = ref.copy()
            if J:
                dr = ImageDraw.Draw(b)
                for k, col in (("leg_right", (255, 170, 0)), ("arm_right", (255, 170, 0)), ("leg_left", (255, 0, 0)), ("arm_left", (255, 0, 0))):
                    dr.line([tuple(p) for p in J[f][k]], fill=col, width=3)
            else:
                edge = om & ~(np.roll(om, 2, 0) & np.roll(om, -2, 0) & np.roll(om, 2, 1) & np.roll(om, -2, 1)); bb = np.asarray(b).copy(); bb[edge] = (255, 30, 30); b = Image.fromarray(bb)
            Image.fromarray(np.vstack([a.astype(np.uint8), np.asarray(b)])).save(os.path.join(outd, "%04d.png" % (f + 1)))
        print("OVERLAY frames in", outd, "(top: ours half-transparent on the reference; bottom: our bones or outline on the reference)")

elif cmd == "bones":
    d, J, K, outp, region = sys.argv[2], json.load(open(sys.argv[3])), load_calib(sys.argv[4]), sys.argv[5], sys.argv[6]
    frames = [int(x) for x in sys.argv[7:]]; tiles = []
    for f in frames:
        im = ref_img(d, ref_index(f, K), K); dr = ImageDraw.Draw(im)
        pts_all = [p for k in J[f] for p in J[f][k] if k.startswith("arm" if region == "front" else "leg")]
        for k, col in (("leg_right", (255, 170, 0)), ("leg_left", (255, 0, 0)), ("arm_right", (255, 170, 0)), ("arm_left", (255, 0, 0))):
            pts = [tuple(p) for p in J[f][k]]; dr.line(pts, fill=col, width=2)
            for p in pts: dr.ellipse((p[0] - 3, p[1] - 3, p[0] + 3, p[1] + 3), outline=col, width=1)
        xs = [p[0] for p in pts_all]; ys = [p[1] for p in pts_all]
        if not tiles: box = (int(min(xs) - 110), int(min(ys) - 40), int(max(xs) + 110), int(max(ys) + 30))
        dr.text((box[0] + 6, box[1] + 4), "frame %d" % f, fill=(0, 0, 0))
        tiles.append(im.crop(box).resize(((box[2] - box[0]) * 2, (box[3] - box[1]) * 2)))
    cols = 3; w, h = tiles[0].size; W = Image.new("RGB", (w * cols, h * ((len(tiles) + cols - 1) // cols)))
    for i, t in enumerate(tiles): W.paste(t, ((i % cols) * w, (i // cols) * h))
    W.save(outp, quality=88)
    print("BONES", outp, "- red = near side, orange = far side. Every joint should sit inside the reference limb where it bends;\nBONES a joint that is off in EVERY frame is a rig error (move the joint), one that is off in some frames is an animation error.")
elif cmd == "head":
    # Where the head is in every frame, reference against ours. The overlap number hardly sees the head (it is a small
    # part of "body + head"), yet a head that bobs twice as much, or at the wrong moment, is the first thing a viewer sees.
    d, rd, K = sys.argv[2], sys.argv[3], load_calib(sys.argv[4]); n = int(sys.argv[5])
    sc = K["scale"]; pxm = K["pxm"] * sc; nose0 = K["nose_px"] * sc; g = K["ground_py"] * sc
    def feats(m):
        xmin = np.nonzero(m)[1].min()
        tip = np.nonzero(m[:, xmin:xmin + 4].any(axis=1))[0]                                   # rows at the nose tip
        top = np.nonzero(m[:, xmin:xmin + int(0.45 * pxm)].any(axis=1))[0].min()             # ear tops
        return (1.0 - (xmin - nose0) / pxm, (g - tip.mean()) / pxm, (g - top) / pxm)
    R = np.array([feats(ref_mask(ref_img(d, ref_index(f, K), K), K)) for f in range(n)])
    O = np.array([feats(our_mask(rd, f)) for f in range(n)])
    for i, nm in enumerate(("nose x", "nose z", "ear top z")):
        print("HEAD %-9s ref mean %.3f (%.3f..%.3f) | ours mean %.3f (%.3f..%.3f) | ours - ref %+.3f" % (nm, R[:, i].mean(), R[:, i].min(), R[:, i].max(), O[:, i].mean(), O[:, i].min(), O[:, i].max(), (O[:, i] - R[:, i]).mean()))
    for i, nm in ((1, "nose z"), (2, "ear z")):
        print("HEAD %s ref  cm:" % nm, " ".join("%.0f" % (v * 100) for v in R[::2, i]))
        print("HEAD %s ours cm:" % nm, " ".join("%.0f" % (v * 100) for v in O[::2, i]))
    print("HEAD set in the walk params: head_z = the reference's mean nose z, head_bob = half its range, head_phase = where in the cycle (0..1, two bobs a cycle) the nose is highest")
else:
    print(__doc__)
