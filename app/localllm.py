# The local model (2026-12-07): Qwen3.5-4B (Apache-2.0) run by llama.cpp's llama-server (MIT, Vulkan build) on this PC.
# It does small, single-step jobs with a JSON schema (a chat tab's title, a note's kind, a Prism version note draft);
# the chats stay on Claude. Nothing depends on it: without the files every caller gets None and the app works as before.
#   files     %LOCALAPPDATA%/PropPipeline/llm/ (llama-server + the model), downloaded once from Settings, each checked
#             against a SHA-256 written here
#   server    started on the first job, on 127.0.0.1 only, stopped after IDLE_S without work
#   GPU       while Blender or Substance Painter runs (a bake, an edit) it runs on the CPU only (-ngl 0), so it takes
#             nothing from them; otherwise all on the GPU. A change restarts it before the next job (a few seconds)
# Tested on an RTX 3080 Ti (12 GB): 0.4-0.8 s per answer on the GPU, about 8 s on the CPU, 16/16 valid JSON.
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
import zipfile

import machine

LLM_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'PropPipeline', 'llm')
BIN_DIR = os.path.join(LLM_DIR, 'llama')
SERVER_EXE = os.path.join(BIN_DIR, 'llama-server.exe')
MODEL = os.path.join(LLM_DIR, 'Qwen3.5-4B-Q4_K_M.gguf')
BUILD = 'b13037'
FILES = {   # pinned: url, SHA-256 (GitHub's release digest, Hugging Face's LFS hash), size
    'server': {'url': 'https://github.com/ggml-org/llama.cpp/releases/download/%s/llama-%s-bin-win-vulkan-x64.zip' % (BUILD, BUILD),
               'sha256': 'cff0a662abeb40083e0f3f98e559346efac6f3d30b45a5c287b8874f988f4dbb', 'size': 37 * 2 ** 20,
               'version': BUILD, 'what': 'llama.cpp'},
    'model': {'url': 'https://huggingface.co/lmstudio-community/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf',
              'sha256': '25082a7dd3776cc3c741c6347d3bd04523f05796607b3fbc32fa3a25dfa1418c', 'size': 2707513696,
              'version': 'Q4_K_M', 'what': 'Qwen3.5-4B'},
}
GPU_APPS = ('blender.exe', 'adobe substance 3d painter.exe')
IDLE_S = 300
STATE = {'proc': None, 'port': None, 'gpu': None, 'last': 0.0, 'error': None}
LOCK = threading.Lock()          # one job at a time (llama-server runs with one slot)


def installed():
    return os.path.isfile(SERVER_EXE) and os.path.isfile(MODEL)


def public(enabled):
    """What Settings shows."""
    p = STATE['proc']
    return {'installed': installed(), 'enabled': bool(enabled), 'install': machine.INSTALLS.get('llm'),
            'running': bool(p and p.poll() is None), 'gpu': STATE['gpu'], 'error': STATE['error'],
            'model': 'Qwen3.5-4B', 'size_mb': FILES['model']['size'] // 2 ** 20}


def _unzip(z):
    with zipfile.ZipFile(z) as f:
        root = os.path.normpath(BIN_DIR) + os.sep
        for n in f.namelist():                         # stays inside BIN_DIR whatever the names in the zip say
            if not os.path.normpath(os.path.join(BIN_DIR, n)).startswith(root):
                raise ValueError('The llama.cpp download holds an unexpected path; nothing was used.')
        f.extractall(BIN_DIR)
    if not os.path.isfile(SERVER_EXE):
        raise ValueError('llama-server.exe is not in the llama.cpp download.')


def install():
    """Download llama-server and the model in the background (Settings shows machine.INSTALLS['llm'])."""
    def job(say, files):
        os.makedirs(LLM_DIR, exist_ok=True)
        if not os.path.isfile(SERVER_EXE):
            z = os.path.join(LLM_DIR, 'llama.zip')
            files.append(z)
            machine._download(FILES['server'], z, say, FILES['server']['what'])
            _unzip(z)
        if not os.path.isfile(MODEL):
            machine._download(FILES['model'], MODEL, say, FILES['model']['what'])
    machine._start_install('llm', 'Downloading the local model…', job)


def remove():
    with LOCK:
        stop()
        shutil.rmtree(LLM_DIR, ignore_errors=True)


def gpu_busy():
    """Blender or Substance Painter is running (the app's own job or one the user opened)."""
    try:
        out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return True                                    # unknown: the safe side is the CPU
    names = {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line.strip()}
    return any(a in names for a in GPU_APPS)


def _free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def stop():
    p = STATE['proc']
    STATE.update(proc=None, port=None, gpu=None)
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()


def _start(gpu):
    port = _free_port()
    log = open(os.path.join(LLM_DIR, 'server.log'), 'w', encoding='utf-8', errors='replace')
    p = subprocess.Popen([SERVER_EXE, '-m', MODEL, '--host', '127.0.0.1', '--port', str(port), '-ngl', '99' if gpu else '0',
                          '-c', '8192', '--parallel', '1', '--no-webui'], cwd=BIN_DIR, stdout=log, stderr=subprocess.STDOUT,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    STATE.update(proc=p, port=port, gpu=gpu, error=None)
    end = time.time() + 180                            # Vulkan compiles its shaders on the very first start (~30 s)
    while time.time() < end:
        if p.poll() is not None:
            STATE['proc'] = None
            raise RuntimeError('the local model stopped while starting (see %s)' % os.path.join(LLM_DIR, 'server.log'))
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/health' % port, timeout=2) as r:
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.5)
    stop()
    raise RuntimeError('the local model did not start in 3 minutes')


def _ensure():
    """A running server on the GPU or the CPU, whichever fits now."""
    gpu = not gpu_busy()
    p = STATE['proc']
    if p and p.poll() is None and STATE['gpu'] == gpu:
        return
    stop()
    _start(gpu)


def ask(system, user, schema, max_tokens=300, timeout=120):
    """One answer as a dict that fits schema, or None (not installed, busy, an error). Never raises."""
    if not installed() or not LOCK.acquire(timeout=timeout):
        return None
    try:
        _ensure()
        body = json.dumps({'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                           'temperature': 0.2, 'max_tokens': max_tokens,
                           'response_format': {'type': 'json_schema', 'json_schema': {'name': 'out', 'schema': schema}},
                           'chat_template_kwargs': {'enable_thinking': False}}).encode('utf-8')
        req = urllib.request.Request('http://127.0.0.1:%d/v1/chat/completions' % STATE['port'], body,
                                     {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode('utf-8'))
        out = json.loads(d['choices'][0]['message']['content'])
        return out if isinstance(out, dict) else None
    except Exception as e:  # noqa: BLE001  the app goes on without the answer
        STATE['error'] = str(e)[:200]
        return None
    finally:
        STATE['last'] = time.time()
        LOCK.release()


def idle_loop():
    """Stop the server after IDLE_S without a job (a thread started by the server)."""
    while True:
        time.sleep(30)
        p = STATE['proc']
        if p and p.poll() is None and time.time() - STATE['last'] > IDLE_S and LOCK.acquire(blocking=False):
            try:
                stop()
            finally:
                LOCK.release()

