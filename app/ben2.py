# BEN2 cut-out (2026-12-06): a concept image with a scene behind it, cut out alone on white for the 3D generator,
# on this computer and free. The pixels of the prop are kept (the Higgsfield "clean image" redraws it instead).
# Model: BEN2 (Background Erase Network 2) by Prama LLC, MIT licence, the ONNX file from Hugging Face PramaLLC/BEN2.
# Run with onnxruntime + numpy + Pillow only (no PyTorch): like their onnx_run.py it resizes to 1024 x 1024 and feeds a
# float 0..1 CHW batch. Their example then stretches the mask to min..max; the model's output is already a 0..1
# probability (max 1.0 where there is a prop, at most ~0.1 on pure noise, measured 2026-12-06), and stretching would turn
# noise into a fake prop, so the probability is used as it is.
# Where the model is looked for: <Prism project>/00_Pipeline/MenaProp/models/ (one copy for the team, put there by
# hand), then %LOCALAPPDATA%\PropPipeline\models\ (the app downloads it there after the user agreed, once).
import hashlib
import io
import os
import threading
import time
import urllib.request

NAME = 'BEN2_Base.onnx'
URL = 'https://huggingface.co/PramaLLC/BEN2/resolve/main/BEN2_Base.onnx'
SHA256 = '22cea62108ff53b7ccc20f7a008bf30494228d84b1687f29ecbe76936a998101'
SIZE = 222932053
INPUT = 1024                     # the model's input size
MARGIN = 0.08                    # white space around the cut-out prop, of its larger side
MAX_SIDE = 2048                  # the result is at most this large
MIN_COVER = 0.002                # less of the image than this counts as no object
LOCAL = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'PropPipeline', 'models', NAME)
DL = {'state': 'idle', 'got': 0, 'total': SIZE, 'error': '', 't': 0}
DL_LOCK = threading.Lock()


def paths(pipeline_dir=None):
    out = [os.path.join(pipeline_dir, 'MenaProp', 'models', NAME)] if pipeline_dir else []
    return out + [LOCAL]


def find(pipeline_dir=None):
    """The model file to use, or '' when it is not on this computer (or on the project drive) yet."""
    for p in paths(pipeline_dir):
        try:
            if os.path.getsize(p) == SIZE:
                return p
        except OSError:
            pass
    return ''


def status(pipeline_dir=None):
    with DL_LOCK:
        d = dict(DL)
    d.update(ready=bool(find(pipeline_dir)), size_mb=round(SIZE / 1048576, 1))
    return d


def _download(dst):
    tmp = dst + '.part'
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        h, got = hashlib.sha256(), 0
        req = urllib.request.Request(URL, headers={'User-Agent': 'MenaProp'})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, 'wb') as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                with DL_LOCK:
                    DL['got'] = got
        if got != SIZE or h.hexdigest() != SHA256:
            raise OSError('the downloaded file is not the expected BEN2 model (size or checksum differs)')
        os.replace(tmp, dst)
        with DL_LOCK:
            DL.update(state='done', error='')
    except Exception as e:  # noqa: BLE001  reported in the app; the half file is removed
        try:
            os.remove(tmp)
        except OSError:
            pass
        with DL_LOCK:
            DL.update(state='error', error=str(e)[:300])


def start_download(dst=None):
    """Download the model in the background (212.6 MB, once). The caller asked the user first."""
    with DL_LOCK:
        if DL['state'] == 'downloading':
            return dict(DL)
        DL.update(state='downloading', got=0, error='', t=time.time())
    threading.Thread(target=_download, args=(dst or LOCAL,), daemon=True).start()
    with DL_LOCK:
        return dict(DL)


_SESSIONS = {}


def _session(model):
    import onnxruntime                                   # imported here: the app starts without it being loaded
    s = _SESSIONS.get(model)
    if s is None:
        # The GPU through DirectML (the app bundles onnxruntime-directml: about 0.4 s for one image on an RTX 3080 Ti,
        # the same mask as the CPU), else the CPU (about 18 s on a Ryzen 5 5600). A computer whose graphics card
        # DirectML cannot use falls back to the CPU instead of failing.
        def make(gpu):
            opts = onnxruntime.SessionOptions()
            opts.log_severity_level = 3
            if gpu:                                      # what DirectML asks for (Microsoft's onnxruntime docs)
                opts.enable_mem_pattern = False
                opts.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
            return onnxruntime.InferenceSession(model, opts, providers=['DmlExecutionProvider', 'CPUExecutionProvider']
                                                if gpu else ['CPUExecutionProvider'])
        s = None
        if 'DmlExecutionProvider' in onnxruntime.get_available_providers():
            try:
                s = make(True)
            except Exception:  # noqa: BLE001  no usable GPU: the CPU does it, slower
                s = None
        s = _SESSIONS[model] = s or make(False)
    return s


def device(model):
    """'GPU' or 'CPU': where the cut-outs run (shown in the clean bar)."""
    try:
        return 'GPU' if _session(model).get_providers()[0] == 'DmlExecutionProvider' else 'CPU'
    except Exception:  # noqa: BLE001
        return 'CPU'


def mask(img, model):
    """The prop's alpha (a Pillow L image, the size of img) from BEN2."""
    import numpy as np
    from PIL import Image
    x = np.asarray(img.convert('RGB').resize((INPUT, INPUT), Image.BILINEAR), dtype=np.float32) / 255.0
    x = x.transpose(2, 0, 1)[None]                       # 1 x 3 x 1024 x 1024
    s = _session(model)
    out = np.squeeze(s.run(None, {s.get_inputs()[0].name: x})[0]).astype(np.float32)
    out = np.clip(out, 0.0, 1.0)
    return Image.fromarray((out * 255).astype(np.uint8), 'L').resize(img.size, Image.BILINEAR)


def cut(data, model):
    """An image (bytes) -> (PNG bytes: the prop cut out, centred on a square white canvas; info)."""
    import numpy as np
    from PIL import Image, ImageOps
    t = time.time()
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    img.load()
    rgb = img.convert('RGB')
    a = mask(rgb, model)
    if 'A' in img.getbands():                            # an image that already has transparency keeps it
        a = Image.fromarray(np.minimum(np.asarray(a), np.asarray(img.getchannel('A'))))
    box = a.point(lambda v: 255 if v > 64 else 0).getbbox()      # a few faint mask pixels reach the image edges
    cover = float((np.asarray(a) > 128).mean())
    if not box or cover < MIN_COVER:
        raise ValueError('BEN2 found no object in this image.')
    rgb, a = rgb.crop(box), a.crop(box)
    w, h = rgb.size
    side = int(round(max(w, h) * (1 + 2 * MARGIN)))
    canvas = Image.new('RGB', (side, side), (255, 255, 255))
    canvas.paste(rgb, ((side - w) // 2, (side - h) // 2), a)
    if side > MAX_SIDE:
        canvas = canvas.resize((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    canvas.save(buf, 'PNG', optimize=False)
    return buf.getvalue(), {'seconds': round(time.time() - t, 2), 'box': list(box), 'cover': round(cover, 3),
                            'size': canvas.size[0]}


def main(argv=None):
    """MenaProp.exe --ben2 <image> <out.png>: one cut-out from the command line (a check that BEN2 runs in the app)."""
    import json
    import sys
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 2:
        print('usage: --ben2 <image> <out.png>')
        return 2
    model = find()
    if not model:
        print('BEN2 model not found: %s' % LOCAL)
        return 1
    with open(a[0], 'rb') as f:
        png, info = cut(f.read(), model)
    with open(a[1], 'wb') as f:
        f.write(png)
    with open(a[1] + '.json', 'w', encoding='utf-8') as f:          # the windowed exe has no console to print to
        json.dump(dict(info, model=model), f)
    return 0
