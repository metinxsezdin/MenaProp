"""Measure a reference walk clip and compare our render with it. Plain Python with Pillow and numpy (not Blender).

  python refmatch.py calib    ref_frames_dir rest_frame calib.json [--mesh-length 2.0 --mesh-height H] [--diff]
  python refmatch.py paws     ref_frames_dir calib.json first last [step]        # or a render dir instead of ref frames
  python refmatch.py iou      ref_frames_dir render_dir calib.json n [--tiles out.jpg]
  python refmatch.py bones    ref_frames_dir joints.json calib.json out.jpg front|hind f1 f2 ...
  python refmatch.py overlay  ref_frames_dir render_dir calib.json out_dir n [--joints joints.json]
  python refmatch.py head     ref_frames_dir render_dir calib.json n             # nose and ear height per frame, both
  python refmatch.py sync     ref_frames_dir render_dir calib.json n [--span 3]  # best time offset (start, ref_fps)

ref_frames_dir holds the reference as 0001.png ... (ffmpeg -i ref.mp4 dir/%04d.png). The animal must face LEFT, be
darker than a plain backdrop, and be seen from the side. render_dir is what match_cam.py wrote.

calib.json: width, height, pxm (reference pixels per model metre), nose_px, ground_py, scale (render scale, 0.5),
dark (how much darker than the backdrop counts as the animal, default 45; with "mode": "diff" how much it must
differ, darker or brighter - use that with dark 10 when the backdrop is mid-grey), ref_fps, anim_fps, start (reference frame,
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
    return im.resize((int(K["width"] * K["scale"]), int(K["height"] * K["scale"])))
def ref_mask(im, K):
    a = np.asarray(im).astype(float); bg = a[:20, :20].mean(); g = a.mean(axis=2)
    if K.get("mode") != "diff": return g < bg - K["dark"]
    # "mode": "diff" - for a mid-grey backdrop, where the lit parts of the animal are BRIGHTER than the backdrop and the
    # shaded parts darker: anything that differs from the backdrop counts, and the holes this leaves in the body (where
    # the animal happens to be the backdrop's own grey) are filled. Only above the belly: a gap between two crossing
    # legs is a real hole.
    m = np.abs(g - bg) > K["dark"]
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
