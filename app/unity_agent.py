# Import a published Prism product into Unity, done by Claude Code running headless (2026-12-05).
# The Prism Unity package exposes prism_import through the unity-mcp server (a relay to the open Unity editor). The app
# embeds Claude Code for exactly that one call, the same way app/tripo_agent.py does the Tripo calls.
#
# Safety: --permission-mode dontAsk + an allow-list of ONE tool (prism_import); Claude runs in its own empty folder (no
# CLAUDE.md is picked up). prism_import's `confirm` (apply although objects / materials are renamed or removed) is
# never passed: the prompt forbids it and a call that carries it ends the process before anything else runs.
import json
import os
import subprocess
import threading

from tripo_agent import find_claude, subscription_env

TOOL = 'mcp__unity-mcp__prism_import'

SCHEMA = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean'},
        'error': {'type': 'string'},
        'version': {'type': 'string'},
        'prefab': {'type': 'string'},
        'updated': {'type': 'boolean'},
        'textures': {'type': 'integer'},
    },
    'required': ['ok'],
}


def prompt(asset_path, product):
    entity = json.dumps({'type': 'asset', 'asset_path': asset_path})
    return f"""You are one step inside the MenaProp app. Call the tool {TOOL} exactly once with these arguments and nothing else:
entity={entity}, product={json.dumps(product)}, version="latest".
Never pass the confirm argument. Do not call any other tool, do not retry, do not write files, do not explain.
Final structured output, from the tool's answer: ok=true, version = the imported version (e.g. v0001), prefab = the
prefab's asset path if the answer gives one, updated = true if an earlier import was updated in place, textures = the
number of textures imported if the answer gives it.
If the tool is not available, could not reach Unity (for example the Unity editor is not open), failed, or asks for
confirmation because objects or materials would be renamed or removed: ok=false, error = one short English sentence
with the reason."""


def run(asset_path, product, work_dir, on_proc=None, model='haiku', timeout_s=10 * 60):
    """Runs the import. Returns the structured result dict (ok, error, version, prefab, updated, textures)."""
    exe = find_claude()
    if not exe:
        raise RuntimeError('Claude Code not found')
    os.makedirs(work_dir, exist_ok=True)
    cmd = [exe, '-p', prompt(asset_path, product),
           '--output-format', 'stream-json', '--verbose', '--permission-mode', 'dontAsk',
           '--allowedTools', TOOL, '--no-session-persistence', '--json-schema', json.dumps(SCHEMA), '--model', model]
    p = subprocess.Popen(cmd, cwd=work_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=subscription_env(),
                         encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if on_proc:
        on_proc(p)
    timer = threading.Timer(timeout_s, p.kill)
    timer.start()
    result, blocked = None, None
    try:
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get('type') == 'assistant':
                for c in e.get('message', {}).get('content', []):
                    if c.get('type') == 'tool_use' and c.get('name') == TOOL and (c.get('input') or {}).get('confirm'):
                        blocked = 'the import asked to apply renamed or removed objects; import it in Unity by hand'
                        p.kill()
            elif e.get('type') == 'result':
                result = e
        p.wait()
    finally:
        timer.cancel()
    if blocked:
        return {'ok': False, 'error': blocked}
    if result is None:
        err = (p.stderr.read() or '').strip()[-300:]
        raise RuntimeError('Claude Code gave no result (exit %s) %s' % (p.returncode, err))
    out = result.get('structured_output')
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get('result') or '')
        except ValueError:
            raise RuntimeError('Claude Code did not give the expected result: %s' % str(result.get('result'))[:200])
    if not isinstance(out, dict):
        raise RuntimeError('Claude Code did not give the expected result')
    return out
