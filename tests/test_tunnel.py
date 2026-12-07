"""The tunnel's cloudflared (app/remote.py, 2026-12-07): only one runs per PC, and it ends with the app.
A PC had 14 cloudflared on one tunnel (one left over per app start); Cloudflare spread the requests over them and the
ones whose app was gone answered "Bad gateway". These tests use a stand-in program, never the real cloudflared."""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_app  # noqa: E402,F401  (every app path in a temp folder first)
import remote  # noqa: E402

TOKEN = 'eyJ' + 'a' * 60


def alive(pid):
    out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], capture_output=True, text=True).stdout
    return str(pid) in out


@unittest.skipUnless(os.name == 'nt', 'Windows job objects')
class OneTunnel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='menaprop_tunnel_')
        # a stand-in for cloudflared.exe: Windows' own ping.exe under that name (it waits while it pings; a copied venv
        # python.exe does not start outside its venv)
        self.exe = os.path.join(self.tmp, 'cloudflared.exe')
        shutil.copyfile(os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'PING.EXE'), self.exe)
        self.started = []

    def tearDown(self):
        remote.tunnel_stop()
        for pid in self.started:
            subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)
        time.sleep(0.5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stray(self):
        """A cloudflared left over from an earlier app run: started from the same copy, not by this app."""
        p = subprocess.Popen([self.exe, '-n', '120', '127.0.0.1'], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        self.started.append(p.pid)
        return p

    def test_strays_from_this_copy_are_ended_others_are_not(self):
        left = [self.stray(), self.stray()]
        other = subprocess.Popen(['ping', '-n', '120', '127.0.0.1'], stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        self.started.append(other.pid)
        time.sleep(1)
        self.assertEqual(remote._clear_strays(self.exe), 2)
        time.sleep(1)
        self.assertFalse(any(alive(p.pid) for p in left))
        self.assertTrue(alive(other.pid))                                  # not our copy: untouched

    def test_it_ends_with_the_app(self):
        """The app in a child process starts the tunnel and is then killed hard (as an update or a crash would): the
        cloudflared it started must end with it."""
        code = textwrap.dedent('''
            import sys, time
            sys.path.insert(0, %r)
            import subprocess
            real = subprocess.Popen
            subprocess.Popen = lambda cmd, **k: real([cmd[0], "-n", "120", "127.0.0.1"], stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW) if cmd[0] == %r else real(cmd, **k)
            import remote
            remote.tunnel_start(%r, %r)
            print("CHILD", remote.TUNNEL["proc"].pid, flush=True)
            time.sleep(120)
        ''' % (os.path.join(test_app.ROOT, 'app'), self.exe, self.exe, TOKEN))
        app = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.started.append(app.pid)
        line = app.stdout.readline()
        self.assertTrue(line.startswith('CHILD'), line)
        child = int(line.split()[1])
        self.started.append(child)
        self.assertTrue(alive(child))
        subprocess.run(['taskkill', '/F', '/PID', str(app.pid)], capture_output=True)       # no clean shutdown
        for _ in range(20):
            if not alive(child):
                break
            time.sleep(0.25)
        self.assertFalse(alive(child), 'cloudflared outlived the app')


class TunnelPort(unittest.TestCase):
    """The tunnel was made when the app had port 8766; later the app got 8765 and every request was "Bad gateway".
    The app reads the tunnel's target port from cloudflared and listens there too."""
    CFG = {'config': {'ingress': [{'hostname': 'mp1.menaworks.xyz', 'service': 'http://localhost:8766'},
                                  {'hostname': '', 'service': 'http_status:404'}]}}

    def test_target_port_is_read(self):
        import server
        self.assertEqual(server.companion_target(self.CFG), 8766)
        self.assertEqual(server.companion_target(self.CFG, 'MP1.menaworks.xyz'), 8766)
        self.assertIsNone(server.companion_target(self.CFG, 'other.example.com'))
        self.assertIsNone(server.companion_target({'config': {'ingress': [{'service': 'https://example.com'}]}}))
        self.assertIsNone(server.companion_target({}))

    def test_the_app_also_listens_on_the_tunnels_port(self):
        import json
        import socket
        import threading
        import urllib.request
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import server

        def free():
            s = socket.socket()
            s.bind(('127.0.0.1', 0))
            p = s.getsockname()[1]
            s.close()
            return p
        target = free()
        cfg = {'config': {'ingress': [{'hostname': '', 'service': 'http://localhost:%d' % target}]}}

        class Metrics(BaseHTTPRequestHandler):            # cloudflared's metrics server, /config
            def do_GET(self):
                b = json.dumps(cfg).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b)

            def log_message(self, *a):
                pass
        ms = ThreadingHTTPServer(('127.0.0.1', 0), Metrics)
        threading.Thread(target=ms.serve_forever, daemon=True).start()
        old = server.COMPANION_PORT[0]
        server.COMPANION_PORT[0] = 1
        try:
            server.companion_bridge('2026-12-07T20:37:40Z INF Starting metrics server on 127.0.0.1:%d/metrics' % ms.server_address[1])
            self.assertIn(target, server.BRIDGES)
            with urllib.request.urlopen('http://127.0.0.1:%d/' % target, timeout=5) as r:
                self.assertEqual(r.status, 200)                        # the app's page, on the tunnel's port
        finally:
            server.COMPANION_PORT[0] = old
            b = server.BRIDGES.pop(target, None)
            if b:
                b.shutdown()
                b.server_close()
            ms.shutdown()


if __name__ == '__main__':
    unittest.main()
