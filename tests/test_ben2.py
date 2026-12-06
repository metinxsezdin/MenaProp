"""BEN2 cut-out (app/ben2.py): where the model is found, the download check, and the cut-out itself with a fake ONNX
session (the real model is 212 MB and not part of the tests)."""
import hashlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import ben2  # noqa: E402


class FakeSession:
    """Answers like BEN2: a 1024 x 1024 mask, here a filled box (prop) on 0 (background), with faint noise at the edge."""

    def __init__(self, box=(300, 200, 700, 900)):
        self.box = box

    def get_inputs(self):
        return [type('I', (), {'name': 'input'})()]

    def run(self, _, feed):
        x = feed['input']
        assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32 and 0 <= x.min() and x.max() <= 1
        m = np.zeros((1, 1, 1024, 1024), np.float32)              # BEN2 answers a 0..1 probability per pixel
        m[0, 0, 0, :] = 0.15                                       # a faint line along the top: must not widen the crop
        x0, y0, x1, y1 = self.box
        m[0, 0, y0:y1, x0:x1] = 1.0
        return [m]


def png(w, h, colour=(40, 90, 160), mode='RGB'):
    buf = io.BytesIO()
    Image.new(mode, (w, h), colour if mode == 'RGB' else colour + (255,)).save(buf, 'PNG')
    return buf.getvalue()


class Ben2Tests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='menaprop_ben2_')
        ben2._SESSIONS.clear()

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)
        ben2._SESSIONS.clear()

    def test_the_model_on_the_project_drive_comes_first(self):
        pipe = os.path.join(self.t, '00_Pipeline')
        shared = os.path.join(pipe, 'MenaProp', 'models', ben2.NAME)
        local = os.path.join(self.t, 'local', ben2.NAME)
        with mock.patch.object(ben2, 'LOCAL', local), mock.patch.object(ben2, 'SIZE', 4):
            self.assertEqual(ben2.find(pipe), '')
            os.makedirs(os.path.dirname(local))
            open(local, 'wb').write(b'1234')
            self.assertEqual(ben2.find(pipe), local)
            os.makedirs(os.path.dirname(shared))
            open(shared, 'wb').write(b'12')                         # a half copy is not used
            self.assertEqual(ben2.find(pipe), local)
            open(shared, 'wb').write(b'1234')
            self.assertEqual(ben2.find(pipe), shared)
            self.assertTrue(ben2.status(pipe)['ready'])

    def test_a_download_is_checked_before_it_is_used(self):
        data = b'x' * 3000
        dst = os.path.join(self.t, 'm', ben2.NAME)

        def fake_urlopen(req, timeout=None):
            return io.BytesIO(data)
        for sha, want in ((hashlib.sha256(data).hexdigest(), 'done'), ('0' * 64, 'error')):
            ben2.DL.update(state='idle')
            with mock.patch.object(ben2, 'SHA256', sha), mock.patch.object(ben2, 'SIZE', len(data)), \
                    mock.patch.object(ben2.urllib.request, 'urlopen', fake_urlopen):
                ben2.start_download(dst)
                for _ in range(100):
                    if ben2.DL['state'] != 'downloading':
                        break
                    time.sleep(0.05)
            self.assertEqual(ben2.DL['state'], want)
            self.assertEqual(os.path.isfile(dst), want == 'done')
            self.assertFalse(os.path.exists(dst + '.part'))           # never a half file left
            if os.path.isfile(dst):
                os.remove(dst)

    def test_cut_crops_centres_and_puts_it_on_white(self):
        with mock.patch.object(ben2, '_session', lambda m: FakeSession()):
            out, info = ben2.cut(png(2048, 1024), 'model.onnx')
        im = Image.open(io.BytesIO(out))
        self.assertEqual(im.mode, 'RGB')
        self.assertEqual(im.size[0], im.size[1])                      # square
        self.assertEqual(info['size'], im.size[0])
        x0, y0, x1, y1 = info['box']                                  # the box scaled from 1024 x 1024 to 2048 x 1024
        self.assertAlmostEqual(x0, 600, delta=6)
        self.assertAlmostEqual(y0, 200, delta=6)                      # the faint top line did not widen it
        self.assertAlmostEqual(x1, 1400, delta=6)
        self.assertAlmostEqual(y1, 900, delta=6)
        self.assertEqual(im.getpixel((2, 2)), (255, 255, 255))       # white around it
        c = im.getpixel((im.size[0] // 2, im.size[1] // 2))
        self.assertEqual(c, (40, 90, 160))                            # the prop's own pixels are kept

    def test_large_results_are_capped_and_empty_masks_refused(self):
        with mock.patch.object(ben2, '_session', lambda m: FakeSession((4, 4, 1020, 1020))):
            out, info = ben2.cut(png(3000, 3000), 'model.onnx')
        self.assertEqual(Image.open(io.BytesIO(out)).size, (ben2.MAX_SIDE, ben2.MAX_SIDE))
        with mock.patch.object(ben2, '_session', lambda m: FakeSession((0, 0, 0, 0))):
            with self.assertRaises(ValueError):
                ben2.cut(png(800, 600), 'model.onnx')
        with mock.patch.object(ben2, '_session', lambda m: FakeSession((500, 500, 520, 520))):   # a speck is no object
            with self.assertRaises(ValueError):
                ben2.cut(png(800, 600), 'model.onnx')

    def fake_ort(self, have, gpu_fails=False):
        made = []

        class Opts:
            pass

        class Sess:
            def __init__(self, model, opts, providers):
                if gpu_fails and providers[0] == 'DmlExecutionProvider':
                    raise RuntimeError('no DirectML device')
                made.append((providers, getattr(opts, 'enable_mem_pattern', True)))
                self.p = providers

            def get_providers(self):
                return self.p
        mod = type(sys)('onnxruntime')
        mod.SessionOptions, mod.InferenceSession = Opts, Sess
        mod.ExecutionMode = type('E', (), {'ORT_SEQUENTIAL': 1})
        mod.get_available_providers = lambda: have
        return mod, made

    def test_the_gpu_is_used_and_the_cpu_takes_over_when_it_cannot(self):
        for have, fails, want in ((['DmlExecutionProvider', 'CPUExecutionProvider'], False, 'GPU'),
                                  (['DmlExecutionProvider', 'CPUExecutionProvider'], True, 'CPU'),
                                  (['CPUExecutionProvider'], False, 'CPU')):
            ben2._SESSIONS.clear()
            mod, made = self.fake_ort(have, fails)
            with mock.patch.dict(sys.modules, {'onnxruntime': mod}):
                self.assertEqual(ben2.device('m.onnx'), want, (have, fails))
                ben2._session('m.onnx')                                    # made once, then reused
            self.assertEqual(len(made), 1)
            self.assertEqual(made[0][1], want == 'CPU')                    # DirectML: memory pattern off

    def test_main_writes_the_result(self):
        src, dst = os.path.join(self.t, 'in.png'), os.path.join(self.t, 'out.png')
        open(src, 'wb').write(png(512, 512))
        with mock.patch.object(ben2, 'find', lambda *a: 'model.onnx'), mock.patch.object(ben2, '_session', lambda m: FakeSession()):
            self.assertEqual(ben2.main([src, dst]), 0)
        self.assertTrue(os.path.isfile(dst) and os.path.isfile(dst + '.json'))
        self.assertEqual(ben2.main([src]), 2)


if __name__ == '__main__':
    unittest.main()
