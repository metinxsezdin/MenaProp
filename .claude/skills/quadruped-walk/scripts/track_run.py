"""Follow the points chosen by track_points.py through a reference clip with Track-On (a point tracker).
Plain Python with torch (not Blender).

  python track_run.py ref_frames_dir queries.json out_tracks.json --repo path/to/track_on --ckpt checkpoint.pt
                      [--config path/to/track_on/config/test_dinov2.yaml] [--masks masks_dir] [--max-width 1280]

Then put "tracks": "<out_tracks.json>" in that camera's calib.json: fit_pose.py adds a price for every tracked point
that the posed mesh's same vertex is away from (see fit_pose.py --tracks).

The tracker (github.com/gorkaydemir/track_on, MIT):
  - Track-On2 with DINOv2: branch "track-on2", checkpoint trackon2_dinov2_checkpoint.pt (94 MB, Hugging Face
    gorkaydemir/track_on2), give --config .../config/test_dinov2.yaml. No permission needed. This is what was tested.
  - Track-On-R (newer, better on real video): branch "main", checkpoint track_on_r.pt, no --config. Its DINOv3 backbone
    is gated on Hugging Face (facebook/dinov3-vits16plus-pretrain-lvd1689m): the user has to ask for access there.
It needs timm, and mmcv's deformable attention, which has no ready build for Windows with a recent torch: the folder
mmcv_shim next to this script is a plain-PyTorch stand-in with the same parameter names, put on the path first.

The tracker only looks forward in time, so for points that start at a later frame ("frame" in queries.json) the part
before it is tracked on the reversed clip. A point counts ("ok") in a frame when the tracker calls it visible and,
with --masks (the BEN2 masks of ref_masks.py), it is on the animal: a point that slid onto the backdrop is dropped."""
import sys, os, json, types
import numpy as np
from PIL import Image
def opt(name, default=None): return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default
ref, qp, out = sys.argv[1:4]; repo, ckpt, cfg, masks = opt("--repo"), opt("--ckpt"), opt("--config"), opt("--masks")
if not repo or not ckpt: sys.exit("TRACK needs --repo and --ckpt")
sys.path.insert(0, os.path.abspath(repo)); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mmcv_shim"))
for m in ("wandb", "mediapy"):                             # logging / notebook helpers the tracker itself never calls
    try: __import__(m)
    except ImportError:
        import importlib.machinery                         # a spec: newer accelerate / transformers call find_spec() on it
        stub = types.ModuleType(m); stub.__spec__ = importlib.machinery.ModuleSpec(m, None); sys.modules[m] = stub
ref, qp, out, ckpt = (os.path.abspath(p) for p in (ref, qp, out, ckpt)); cfg = os.path.abspath(cfg) if cfg else None; masks = os.path.abspath(masks) if masks else None
os.chdir(repo)
import torch
try:                                                       # transformers 5 renamed two parts of the DINOv3 model that Track-On-R reaches into
    from transformers.models.dinov3_vit.modeling_dinov3_vit import DINOv3ViTModel as _D
    _D.layer = property(lambda m: m._modules["layer"] if "layer" in m._modules else m.model.layer)
    _D.rope_embeddings = property(lambda m: m._modules["rope_embeddings"] if "rope_embeddings" in m._modules else m.rotary_emb)
except Exception: pass
from model.trackon_predictor import Predictor
Q = json.load(open(qp)); pts = Q["points"]; t0 = int(Q.get("frame", 0))
files = sorted(f for f in os.listdir(ref) if f.lower().endswith(".png"))
# The whole clip goes to the graphics card at once, and the tracker works at 512 pixels wide inside anyway: frames wider
# than --max-width are shrunk for it (a 2560-wide clip of 192 frames would need 8 GB), the result is scaled back.
MAXW = int(opt("--max-width", 1280)); im0 = Image.open(os.path.join(ref, files[0])); FW, FH = im0.size; SC = min(1.0, MAXW / FW)
size = (int(round(FW * SC)), int(round(FH * SC)))
vid = np.stack([np.asarray(Image.open(os.path.join(ref, f)).convert("RGB").resize(size, Image.BILINEAR) if SC < 1 else Image.open(os.path.join(ref, f)).convert("RGB")) for f in files]); T = len(files)
dev = "cuda" if torch.cuda.is_available() else "cpu"
if cfg:
    import yaml
    from argparse import Namespace
    model = Predictor(Namespace(**yaml.safe_load(open(cfg))), checkpoint_path=ckpt)
else: model = Predictor(checkpoint_path=ckpt)
model = model.to(dev).eval()
q = torch.tensor([[0.0, p["xy"][0] * SC, p["xy"][1] * SC] for p in pts], dtype=torch.float32)[None].to(dev)
def run(frames):
    v = torch.from_numpy(np.ascontiguousarray(frames)).permute(0, 3, 1, 2)[None].float().to(dev)
    with torch.no_grad(): tr, vs = model(v, q)
    return tr[0].cpu().numpy(), vs[0].cpu().numpy().astype(bool)
xy = np.zeros((T, len(pts), 2), dtype=np.float32); ok = np.zeros((T, len(pts)), dtype=bool)
xy[t0:], ok[t0:] = run(vid[t0:])
if t0 > 0:
    a, b = run(vid[t0::-1]); xy[:t0 + 1] = a[::-1]; ok[:t0 + 1] = b[::-1]
xy /= SC
if masks:
    for t, f in enumerate(files):
        M = np.asarray(Image.open(os.path.join(masks, f)).convert("L").resize((FW, FH))) > 128
        for i in range(len(pts)):
            x, y = int(round(float(xy[t, i, 0]))), int(round(float(xy[t, i, 1])))
            ok[t, i] &= bool(0 <= x < M.shape[1] and 0 <= y < M.shape[0] and M[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any())
json.dump({"names": [p["name"] for p in pts], "v": [p["v"] for p in pts], "xy": np.round(xy, 2).tolist(), "ok": ok.astype(int).tolist()}, open(out, "w"))
print("TRACK %d frames, %d points, counted in %.0f%% of the frames -> %s" % (T, len(pts), ok.mean() * 100, out))
