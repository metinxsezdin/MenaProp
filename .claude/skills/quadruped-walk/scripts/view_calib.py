"""Calibrate one panel of a multi-view reference clip (front, three-quarter, ...) as an orthographic camera.

  blender --background --factory-startup --python view_calib.py -- rig.blend masks_dir frame out.json --az 90 --el 0
          [--width 1280 --height 720] [--fix-az] [--body-x 0] [--start 0 --ref-fps 24]

masks_dir: BEN2 masks of that panel (ref_masks.py); frame: a frame (0-based) in which the animal stands as in the
rest pose. Give a first guess of where the camera is: az = how far round from the left side towards the front
(0 = side, 90 = front, 45 = three-quarter front-left), el = how far above. It then searches az, el, the scale and
the picture position for the best overlap of the standing mesh with that mask and writes a calibration that
match_cam.py, refmatch.py and fit_pose.py ("views") understand. --body-x: how far forward the animal stands in that
frame compared with the rest pose (from the side view's calibration), if it has moved.

Prints the overlap reached: above ~0.85 the panel is usable; much lower means the panel is not an orthographic view
of the same animal (a generated clip may draw a panel with perspective, or freeze it)."""
import bpy, sys, math, json, os
import numpy as np
from mathutils import Vector
A = sys.argv[sys.argv.index("--") + 1:]
def opt(n, d): return type(d)(A[A.index(n) + 1]) if n in A else d
rig_blend, masks, frame, outp = A[0], A[1], int(A[2]), A[3]
W0, H0 = opt("--width", 1280), opt("--height", 720); bx = opt("--body-x", 0.0)
bpy.ops.wm.open_mainfile(filepath=rig_blend); mesh = bpy.data.objects["Lion"]
co = np.array([v.co[:] for v in mesh.data.vertices], dtype=np.float32); co[:, 0] += bx
sc = 640.0 / W0; W, H = int(W0 * sc), int(H0 * sc)
im = bpy.data.images.load(os.path.join(masks, "%04d.png" % (frame + 1))); a = np.array(im.pixels[:], dtype=np.float32).reshape(im.size[1], im.size[0], -1)[::-1, :, 0]
ys = (np.arange(H) / sc).astype(int).clip(0, a.shape[0] - 1); xs = (np.arange(W) / sc).astype(int).clip(0, a.shape[1] - 1)
def grow(m, r):
    src = m if r > 0 else ~m; d = src.copy()
    for dy in range(-abs(r), abs(r) + 1):
        for dx in range(-abs(r), abs(r) + 1): d |= np.roll(np.roll(src, dy, 0), dx, 1)
    return d if r > 0 else ~d
R = grow(a[ys][:, xs] > 0.5, 1); ry, rx = np.nonzero(R)
def score(p):
    az, el, pxm, ox, oy = p; az, el = math.radians(az), math.radians(el)
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = (-d).cross(u)
    px = np.clip((ox + (co @ np.array(r, dtype=np.float32)) * pxm).astype(int), 1, W - 2); py = np.clip((oy - (co @ np.array(u, dtype=np.float32)) * pxm).astype(int), 1, H - 2)
    m = np.zeros((H, W), bool); m[py, px] = True; m = grow(grow(m, 2), -1)
    return float((R & m).sum()) / max(1, (R | m).sum())
az0, el0 = opt("--az", 90.0), opt("--el", 0.0)
# first guess of scale and position from the two bounding boxes
def bbox(p):
    az, el = math.radians(p[0]), math.radians(p[1])
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el))); u = (Vector((0, 0, 1)) - d * d.z).normalized(); r = (-d).cross(u)
    a_, b_ = co @ np.array(r, dtype=np.float32), co @ np.array(u, dtype=np.float32); return a_.min(), a_.max(), b_.min(), b_.max()
x0, x1, z0, z1 = bbox((az0, el0)); pxm = ((ry.max() - ry.min()) / (z1 - z0) + (rx.max() - rx.min()) / (x1 - x0)) / 2
p = [az0, el0, pxm, rx.min() - x0 * pxm, ry.max() + z0 * pxm]; best = score(p)
steps = [0.0 if "--fix-az" in A else 6.0, 4.0, pxm * 0.04, 6.0, 6.0]
for scale in (1.0, 0.5, 0.25, 0.1):
    for _ in range(8):
        moved = False
        for i in range(5):
            if steps[i] == 0: continue
            for sg in (1, -1):
                for _n in range(8):
                    q = list(p); q[i] += sg * steps[i] * scale; s = score(q)
                    if s > best + 1e-5: p, best, moved = q, s, True
                    else: break
        if not moved: break
K = {"width": W0, "height": H0, "scale": 0.5, "az": round(p[0], 2), "el": round(p[1], 2), "pxm": round(p[2] / sc, 2), "ox": round(p[3] / sc, 1), "oy": round(p[4] / sc, 1),
     "masks": masks.replace("\\", "/"), "ref_fps": opt("--ref-fps", 24.0), "anim_fps": 30, "start": opt("--start", 0.0)}
json.dump(K, open(outp, "w"), indent=1)
print("VIEWCALIB overlap %.3f | az %.1f el %.1f pxm %.1f ox %.0f oy %.0f -> %s" % (best, K["az"], K["el"], K["pxm"], K["ox"], K["oy"], outp))
