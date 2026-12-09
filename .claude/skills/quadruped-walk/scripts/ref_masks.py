"""Cut the animal out of every reference frame with BEN2 (a background-removal model), once, and save the masks.
Plain Python with onnxruntime, numpy and Pillow (not Blender).

  python ref_masks.py ref_frames_dir masks_dir [--model path/to/BEN2_Base.onnx] [--from 0 --to 191]
  python ref_masks.py ref_frames_dir masks_dir --ben3 path/to/BEN3_folder [--from 0 --to 191]

--ben3: use BEN3 instead (Prama LLC, December 2026; Hugging Face PramaLLC/BEN3, MIT): a folder holding its ben3.py and
ben3.pth (464 MB), run with a Python that has torch, transformers, opencv-python (not the onnxruntime build env).
Monkey rise clip, 192 frames on an RTX 3080 Ti: 9.5 frames a second against BEN2's 1.4, the two masks overlapping at
0.987 (BEN3's edge a pixel tighter, and it left out a gap between the legs that BEN2 filled). Checkpoints saved for
transformers 4 name the DINOv3 layers encoder.layer.*; transformers 5 calls them encoder.model.layer.* - renamed on load.

Then put "masks": "<masks_dir>" in calib.json: refmatch.py uses these instead of its own brightness threshold.

Why: the threshold in refmatch.py only works when the animal is clearly darker than a plain backdrop. A mid-grey
backdrop, a soft shadow on the floor, or a lit back that is the backdrop's own grey each needed its own patch
("mode": "diff", "shadow", "fill"), and each patch eats a little of the paws or leaves a sliver. A matting model
ignores the shadow and the lighting and gives the outline itself.

The model: MenaProp keeps it at %LOCALAPPDATA%/PropPipeline/models/BEN2_Base.onnx (its "Cut out (BEN2)" feature
downloads it), and its build environment at %LOCALAPPDATA%/PropPipeline/buildenv has onnxruntime-directml, which runs
it on the GPU (about half a second a frame; many times slower on the CPU). Each frame is cut twice: once whole to find
the animal, once cropped square around it, so a small animal in a wide frame still gets a sharp outline."""
import sys, os
import numpy as np
from PIL import Image

def opt(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default
src, dst = sys.argv[1], sys.argv[2]
B3 = opt("--ben3")
if B3:
    sys.path.insert(0, os.path.abspath(B3)); import torch
    from ben3 import BEN3
    _load = torch.load
    def _renamed(*a, **k):                                        # transformers 5 renamed the DINOv3 layers
        sd = _load(*a, **k)
        return {("encoder.model.layer." + x[len("encoder.layer."):] if x.startswith("encoder.layer.") else x): v for x, v in sd.items()}
    try: M3 = BEN3(os.path.join(B3, "ben3.pth"), device="cuda" if torch.cuda.is_available() else "cpu")
    except RuntimeError as e:
        if "encoder.model.layer" not in str(e): raise
        torch.load = _renamed
        try: M3 = BEN3(os.path.join(B3, "ben3.pth"), device="cuda" if torch.cuda.is_available() else "cpu")
        finally: torch.load = _load
    print("MASKS BEN3 on", M3.device)
    def alpha(img): return M3.inference(img.convert("RGB"))[1].convert("L").resize(img.size, Image.BILINEAR)
model = opt("--model", os.path.join(os.environ.get("LOCALAPPDATA", ""), "PropPipeline", "models", "BEN2_Base.onnx"))
if not B3 and not os.path.exists(model): sys.exit("MASKS no model at %s - pass --model" % model)
if not B3:
  import onnxruntime
  def session(gpu):
      o = onnxruntime.SessionOptions(); o.log_severity_level = 3
      if gpu: o.enable_mem_pattern = False; o.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL   # DirectML needs both
      return onnxruntime.InferenceSession(model, o, providers=["DmlExecutionProvider", "CPUExecutionProvider"] if gpu else ["CPUExecutionProvider"])
  try: S = session("DmlExecutionProvider" in onnxruntime.get_available_providers())
  except Exception: S = session(False)
  print("MASKS model on", S.get_providers()[0])
  INP = S.get_inputs()[0]; SIZE = INP.shape[2] if isinstance(INP.shape[2], int) else 1024

  def alpha(img):
      x = np.asarray(img.convert("RGB").resize((SIZE, SIZE), Image.BILINEAR), dtype=np.float32) / 255.0
      out = np.clip(np.squeeze(S.run(None, {INP.name: x.transpose(2, 0, 1)[None]})[0]).astype(np.float32), 0.0, 1.0)
      return Image.fromarray((out * 255).astype(np.uint8), "L").resize(img.size, Image.BILINEAR)

os.makedirs(dst, exist_ok=True)
names = sorted(n for n in os.listdir(src) if n.lower().endswith(".png"))
a, b = int(opt("--from", 0)), int(opt("--to", len(names) - 1))
for n in names[a:b + 1]:
    im = Image.open(os.path.join(src, n)).convert("RGB"); m = alpha(im)
    ys, xs = np.nonzero(np.asarray(m) > 128)
    if len(xs):                                                   # second pass, cropped square around the animal
        cx, cy = (xs.min() + xs.max()) / 2.0, (ys.min() + ys.max()) / 2.0
        r = max(xs.max() - xs.min(), ys.max() - ys.min()) * 0.62 + 24
        box = (int(max(0, cx - r)), int(max(0, cy - r)), int(min(im.width, cx + r)), int(min(im.height, cy + r)))
        if (box[2] - box[0]) < 0.8 * im.width:
            m2 = Image.new("L", im.size, 0); m2.paste(alpha(im.crop(box)), box[:2]); m = m2
    m.save(os.path.join(dst, n))
print("MASKS", len(names[a:b + 1]), "frames ->", dst)
