# The Tripo part of a MenaProp job, done by Claude Code running headless (2026-12-05).
# Tripo Studio credits (the Max plan) can only be spent through the Studio web app or its MCP, so the app embeds
# Claude Code for exactly these MCP calls and nothing else: upload, ONE textured HD v3.5 model, read its URL.
# Everything after that is run_prop.py, plain code (the low-poly is made from the HD in Blender, 2026-12-05: two
# separate generations, HD + Smart Mesh, never formed a real high/low pair for baking).
#
# Safety: --permission-mode dontAsk + an allow-list (only these Tripo tools, curl and sleep); Claude runs in its own
# empty folder (no CLAUDE.md is picked up); the stream is logged as tool NAMES only (results hold signed URLs).
# Idempotency keys are fixed per job, so running the step again for the same job returns the tasks that were already
# paid for instead of starting new ones.
import json
import os
import shutil
import subprocess
import threading

ALLOWED = ['mcp__tripo__tripo_create_image_upload_grant', 'mcp__tripo__tripo_image_to_model',
           'mcp__tripo__tripo_get_model_task', 'mcp__tripo__tripo_get_model_task_progress',
           'mcp__tripo__tripo_texture_model', 'mcp__tripo__tripo_get_model_asset',
           'mcp__tripo__tripo_get_model_task_by_idempotency_key', 'Bash(curl:*)', 'Bash(sleep:*)']

SCHEMA = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean'},
        'error': {'type': 'string'},
        'hd_model_id': {'type': 'string'},
        'high_url': {'type': 'string'},
    },
    'required': ['ok'],
}

LABELS = {  # tool name -> what the app shows
    'tripo_create_image_upload_grant': 'Tripo: uploading the image',
    'tripo_image_to_model': 'Tripo: model task started',
    'tripo_get_model_task': 'Tripo: waiting for the task',
    'tripo_get_model_task_progress': 'Tripo: waiting for the task',
    'tripo_texture_model': 'Tripo: texture for the HD model started',
    'tripo_get_model_asset': 'Tripo: reading the model links',
    'tripo_get_model_task_by_idempotency_key': 'Tripo: looking for the earlier task',
    'Bash': 'Tripo: sending the file / waiting',
    'tripo_generate_multiview_images': 'Tripo: making the four views',
    'tripo_get_image_task': 'Tripo: waiting for the views',
    'tripo_get_image_asset': 'Tripo: reading the views',
    'tripo_multiview_to_model': 'Tripo: model from the four views started',
}


RULES = """You are one step inside the MenaProp app. Do exactly the Tripo steps below with the Tripo MCP tools, then
stop. Do not do anything else, do not write files, do not explain. Never retry a paid step (image_to_model,
texture_model) with a new idempotency key: if a paid step fails, stop and report it. If a call says the idempotency
key was already used, that is fine: it returns the task that already exists; use it. Wait for a task by calling
tripo_get_model_task; between checks run Bash `sleep 15`; stop waiting after 25 minutes. When a task succeeds its
model id is task.model_ids[0]. Never echo signed URLs or upload keys in text, except high_url in the final output."""


def upload_step(img, size_bytes, content_type):
    return f"""Input image: {img}  ({size_bytes} bytes, {content_type})
1. tripo_create_image_upload_grant(content_type="{content_type}", size_bytes={size_bytes}). Upload the file with ONE
   Bash call: curl -s --fail -X PUT <each required header as -H "Name: value"> --data-binary @"{img}" "<upload_url>"
   Use the returned object_key as image_key below."""


def prompt(image, size_bytes, content_type, key_prefix, high_faces, untextured_hd=None, mode='new', attempt=1,
           texture_quality='standard', texture_prompt=None):
    """mode: new (textured HD from the image), texture (texture an existing HD: untextured_hd), retexture (same
    geometry, new texture; from texture_prompt text if given, else from the image), regenerate (a new HD).
    attempt makes a new idempotency key for each deliberate repeat, so Tripo really runs it again."""
    img = image.replace('\\', '/')
    n = '%02d' % attempt
    q = texture_quality if texture_quality in ('standard', 'detailed') else 'standard'
    upload = upload_step(img, size_bytes, content_type)
    if mode in ('texture', 'retexture') and untextured_hd:
        if texture_prompt:
            upload = '1. (no upload needed: the texture comes from a text prompt)'
            src = 'prompt_text=%s' % json.dumps(texture_prompt[:1500], ensure_ascii=False)
        else:
            src = 'image_key=<object_key>'
        key = '%s-%s-%s' % (key_prefix, 'hdtexture' if mode == 'texture' else 'retex', n)
        step2 = f"""2. tripo_texture_model(source_model_id="{untextured_hd}", {src}, texture_quality="{q}",
   delight=true, texture_alignment="original_image", idempotency_key="{key}"). Wait for it."""
    else:
        key = '%s-hdtex-%s' % (key_prefix, n)
        step2 = f"""2. tripo_image_to_model(family="hd", model_version="v3.5-20261108", texture=true, texture_quality="{q}",
   delight=true, geometry_quality="standard", face_limit={high_faces}, image_key=<object_key>,
   idempotency_key="{key}"). Wait for it."""
    return f"""{RULES}

{upload}
{step2}
3. tripo_get_model_asset(model_id=<the model id from step 2>): take model_url.
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its model_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""


MULTIVIEW_TOOLS = ['mcp__tripo__tripo_generate_multiview_images', 'mcp__tripo__tripo_get_image_task',
                   'mcp__tripo__tripo_get_image_task_by_idempotency_key', 'mcp__tripo__tripo_get_image_asset',
                   'mcp__tripo__tripo_multiview_to_model']


def multiview_prompt(image, size_bytes, content_type, key_prefix, high_faces, views_dir, attempt=1, texture_quality='standard'):
    """Four views first, then the model from the four views (2026-12-05). A single front image leaves the depth to the
    generator's guess (flat pans on the scales test); Tripo's own front / left / back / right views give it the volume.
    Two paid steps: the views (an image job) and the model."""
    img, out = image.replace('\\', '/'), views_dir.replace('\\', '/')
    n = '%02d' % attempt
    q = texture_quality if texture_quality in ('standard', 'detailed') else 'standard'
    have = {v: os.path.getsize(os.path.join(views_dir, v + '.jpeg')) for v in ('front', 'left', 'back', 'right')
            if os.path.isfile(os.path.join(views_dir, v + '.jpeg'))}
    if len(have) == 4:            # the four views exist already (made earlier): only upload them, no new image job
        return f"""{RULES}
The only paid step here is tripo_multiview_to_model: never repeat it with a new key.

The four views of the object already exist as files; do not generate them again.
1. For each of these files: {', '.join('"%s/%s.jpeg" (%d bytes)' % (out, v, s) for v, s in have.items())}
   call tripo_create_image_upload_grant(content_type="image/jpeg", size_bytes=<its size>) and upload it with ONE Bash
   call: curl -s --fail -X PUT <each required header as -H "Name: value"> --data-binary @"<the file>" "<upload_url>"
   Keep each view's object_key.
2. tripo_multiview_to_model(family="hd", model_version="v3.5-20261108", texture=true, texture_quality="{q}", delight=true,
   geometry_quality="standard", face_limit={high_faces}, front=<front object_key>, left=<left object_key>,
   back=<back object_key>, right=<right object_key>, idempotency_key="{key_prefix}-mvhd-{n}"). Wait for it.
3. tripo_get_model_asset(model_id=<the model id from step 2>): take model_url.
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its model_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""
    return f"""{RULES}
The paid steps here are tripo_generate_multiview_images and tripo_multiview_to_model: never repeat either with a new key.

{upload_step(img, size_bytes, content_type)}
2. tripo_generate_multiview_images(image_key=<object_key>, idempotency_key="{key_prefix}-views-{n}"). Wait for it with
   tripo_get_image_task (Bash `sleep 10` between checks) until status is success: task.image_ids has four ids.
3. For each of the four image ids: tripo_get_image_asset(image_id). Its result_key is the view (front, left, back or
   right), byte_size its size. Download it with ONE Bash call: curl -s --fail -o "{out}/<result_key>.jpeg" "<download_url>"
   Then upload that same file again so it can be used for modelling: tripo_create_image_upload_grant(
   content_type="image/jpeg", size_bytes=<byte_size>) and ONE Bash call: curl -s --fail -X PUT <each required header as
   -H "Name: value"> --data-binary @"{out}/<result_key>.jpeg" "<upload_url>". Keep each view's new object_key.
4. tripo_multiview_to_model(family="hd", model_version="v3.5-20261108", texture=true, texture_quality="{q}", delight=true,
   geometry_quality="standard", face_limit={high_faces}, front=<front object_key>, left=<left object_key>,
   back=<back object_key>, right=<right object_key>, idempotency_key="{key_prefix}-mvhd-{n}"). Wait for it.
5. tripo_get_model_asset(model_id=<the model id from step 4>): take model_url.
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its model_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""


ASSETS_ONLY = ['mcp__tripo__tripo_get_model_asset']


def assets_prompt(hd_id):
    return f"""You are one step inside the MenaProp app. The Tripo model already exists; do NOT start any task.
Call tripo_get_model_asset(model_id="{hd_id}") and return its model_url. Final structured output: ok=true,
hd_model_id="{hd_id}", high_url=<model_url>. If the call fails: ok=false and error = one short sentence."""



def subscription_env():
    """Environment for Claude Code processes: the user's claude.ai login only. API keys are removed, so a key that is
    set on the machine one day can never make the app's chats bill the API."""
    env = dict(os.environ)
    for k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX'):
        env.pop(k, None)
    return env


def find_claude():
    for name in ('claude', 'claude.exe', 'claude.cmd'):
        p = shutil.which(name)
        if p:
            return p
    local = os.path.join(os.environ.get('USERPROFILE', ''), '.local', 'bin', 'claude.exe')
    return local if os.path.isfile(local) else None


def run(image, key_prefix, high_faces, work_dir, on_step, on_proc=None, model='sonnet', timeout_s=40 * 60,
        existing=None, paid=None, multiview=False, views_dir=None):
    """Runs the Tripo step. Returns the structured result dict (ok, hd_model_id, high_url) or raises RuntimeError.
    existing = the job's stored ids. With 'hd_model_id' (a textured HD) no task is started at all, only the short-lived
    download link is read again (free). With only an old untextured 'high_model_id', that model is textured (one paid
    task) instead of generating a new one.
    paid = an explicit paid request from the job's chat (after the user confirmed it in the app):
      {'action': 'regenerate' | 'retexture', 'attempt': n, 'texture_quality': ..., 'texture_prompt': ..., 'high_faces': ...}"""
    exe = find_claude()
    if not exe:
        raise RuntimeError('Claude Code not found (setup: MenaProp-Kur.cmd)')
    os.makedirs(work_dir, exist_ok=True)
    existing = existing or {}
    if paid:
        ext = os.path.splitext(image)[1].lower()
        ctype = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}.get(ext)
        size = os.path.getsize(image)
        if paid['action'] == 'retexture':
            if not existing.get('hd_model_id'):
                raise RuntimeError('retexturing needs an HD model first')
            text = prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces, existing['hd_model_id'],
                          'retexture', paid.get('attempt', 1), paid.get('texture_quality', 'standard'),
                          paid.get('texture_prompt'))
        elif paid.get('multiview') and views_dir:
            os.makedirs(views_dir, exist_ok=True)
            text = multiview_prompt(os.path.abspath(image), size, ctype, key_prefix, int(paid.get('high_faces') or paid.get('highFaces') or high_faces),
                                    os.path.abspath(views_dir), paid.get('attempt', 2), paid.get('texture_quality', 'standard'))
        else:
            text = prompt(os.path.abspath(image), size, ctype, key_prefix, int(paid.get('high_faces') or paid.get('highFaces') or high_faces),
                          None, 'regenerate', paid.get('attempt', 2), paid.get('texture_quality', 'standard'))
        allowed = ALLOWED + MULTIVIEW_TOOLS
    elif existing.get('hd_model_id'):
        text, allowed = assets_prompt(existing['hd_model_id']), ASSETS_ONLY
    else:
        ext = os.path.splitext(image)[1].lower()
        ctype = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}.get(ext)
        if not ctype:
            raise RuntimeError('the image must be PNG, JPG or WebP')
        size = os.path.getsize(image)
        if size > 20 * 1024 * 1024:
            raise RuntimeError('the image is over the 20 MB limit')
        old = existing.get('high_model_id')
        if multiview and views_dir and not old:
            os.makedirs(views_dir, exist_ok=True)
            text, allowed = multiview_prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces,
                                             os.path.abspath(views_dir)), ALLOWED + MULTIVIEW_TOOLS
        else:
            text, allowed = prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces,
                                   untextured_hd=old, mode='texture' if old else 'new'), ALLOWED
    cmd = [exe, '-p', text,
           '--output-format', 'stream-json', '--verbose', '--permission-mode', 'dontAsk',
           '--allowedTools', *allowed, '--no-session-persistence', '--json-schema', json.dumps(SCHEMA)]
    if model:
        cmd += ['--model', model]
    p = subprocess.Popen(cmd, cwd=work_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=subscription_env(),
                         encoding='utf-8', errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if on_proc:
        on_proc(p)
    timer = threading.Timer(timeout_s, p.kill)
    timer.start()
    result = None
    try:
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get('type') == 'assistant':
                for c in e.get('message', {}).get('content', []):
                    if c.get('type') == 'tool_use':
                        name = c.get('name', '')
                        short = name.replace('mcp__tripo__', '')
                        if short in LABELS:
                            on_step(LABELS[short], short)
            elif e.get('type') == 'result':
                result = e
        p.wait()
    finally:
        timer.cancel()
    if result is None:
        err = (p.stderr.read() or '').strip()[-300:]
        raise RuntimeError('Claude Code gave no result (exit %s) %s' % (p.returncode, err))
    out = result.get('structured_output')
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get('result') or '')
        except ValueError:
            raise RuntimeError('Claude Code did not give the expected result: %s' % str(result.get('result'))[:200])
    if result.get('permission_denials'):
        on_step('Tripo: a step that is not allowed was blocked', 'denied')
    return out
