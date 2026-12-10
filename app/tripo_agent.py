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
import re
import shutil
import subprocess
import threading

# The model file (2026-12-10): tripo_get_model_asset no longer gives a model_url, only a preview picture. The file comes
# from an export (not a paid generation): tripo_export_model, wait for its task, tripo_get_model_export -> download_url
# (tripo-data.*.tripo3d.com, ..._meshopt.glb or .fbx). One fixed key per model and format, so asking again returns the
# same export and a fresh link.
EXPORT_TOOLS = ['mcp__tripo__tripo_export_model', 'mcp__tripo__tripo_get_model_export']
ALLOWED = ['mcp__tripo__tripo_create_image_upload_grant', 'mcp__tripo__tripo_image_to_model',
           'mcp__tripo__tripo_get_model_task', 'mcp__tripo__tripo_get_model_task_progress',
           'mcp__tripo__tripo_texture_model', 'mcp__tripo__tripo_get_model_asset',
           'mcp__tripo__tripo_get_model_task_by_idempotency_key', 'Bash(curl:*)', 'Bash(sleep:*)'] + EXPORT_TOOLS

SCHEMA = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean'},
        'error': {'type': 'string'},
        'hd_model_id': {'type': 'string'},
        'high_model_id': {'type': 'string'},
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
    'tripo_get_model_asset': 'Tripo: reading the model',
    'tripo_export_model': 'Tripo: preparing the model file',
    'tripo_get_model_export': 'Tripo: reading the model file link',
    'tripo_get_model_task_by_idempotency_key': 'Tripo: looking for the earlier task',
    'Bash': 'Tripo: sending the file / waiting',
    'tripo_generate_multiview_images': 'Tripo: making the four views',
    'tripo_get_image_task': 'Tripo: waiting for the views',
    'tripo_get_image_asset': 'Tripo: reading the views',
    'tripo_multiview_to_model': 'Tripo: model from the four views started',
    'tripo_create_model_upload_grant': 'Tripo: uploading the model',
    'tripo_import_model': 'Tripo: importing the model',
    'tripo_remesh_model': 'Tripo: retopology started',
    'tripo_smart_low_poly_model': 'Tripo: low-poly started',
}


# Only plain `curl ...` and `sleep N` are on the allow-list. A run on 2026-12-06 added `>/dev/null; echo "exit=$?"` to
# the upload command and was blocked before anything started, so the form of a Bash call is spelled out.
PLAIN = """Every Bash call must be ONE plain command, exactly `curl ...` or `sleep N`, with nothing added to it: no `;`,
`&&`, `|`, redirection, `echo` or variables (anything else is blocked). curl prints nothing when it worked; a failure
shows as an error. If a Bash call is blocked, make it again as the plain command only."""

RULES = """You are one step inside the MenaProp app. Do exactly the Tripo steps below with the Tripo MCP tools, then
stop. Do not do anything else, do not write files, do not explain. Never retry a paid step (image_to_model,
texture_model) with a new idempotency key: if a paid step fails, stop and report it. If a call says the idempotency
key was already used, that is fine: it returns the task that already exists; use it. Wait for a task by calling
tripo_get_model_task; between checks run Bash `sleep 15`; stop waiting after 25 minutes. When a task succeeds its
model id is task.model_ids[0]. Never echo signed URLs or upload keys in text, except high_url in the final output.
""" + PLAIN


def export_step(num, model, fmt='glb'):
    """The step that turns a finished Tripo model into a file to download. model: which model, in words."""
    pack = ', texture_packaging="embedded"' if fmt == 'fbx' else ''
    ref = model if re.fullmatch(r'[0-9a-f-]{36}', model) else '<%s>' % model     # a known id goes in as it is
    return f"""{num}. The model file: tripo_export_model(source_model_id={'"%s"' % ref if ref == model else ref}, format="{fmt}"{pack},
   idempotency_key="mp-export-{fmt}-{ref}"). This is not a paid generation; never use another key. Wait for
   its task with tripo_get_model_task (Bash `sleep 10` between checks) until it succeeded, then
   tripo_get_model_export(export_id=<task.export_id, not the task id>): take its download_url."""


def upload_step(img, size_bytes, content_type):
    return f"""Input image: {img}  ({size_bytes} bytes, {content_type})
1. tripo_create_image_upload_grant(content_type="{content_type}", size_bytes={size_bytes}). Upload the file with ONE
   Bash call: curl -s --fail -X PUT <each required header as -H "Name: value"> --data-binary @"{img}" "<upload_url>"
   Use the returned object_key as image_key below."""


def prompt(image, size_bytes, content_type, key_prefix, high_faces, untextured_hd=None, mode='new', attempt=1,
           texture_quality='standard', texture_prompt=None, texture_align='original_image'):
    """mode: new (textured HD from the image), texture (texture an existing HD: untextured_hd), retexture (same
    geometry, new texture; from texture_prompt text if given, else from the image), regenerate (a new HD).
    attempt makes a new idempotency key for each deliberate repeat, so Tripo really runs it again.
    texture_align: original_image when the texture image is the concept the model was made from; geometry when it is
    another image (a reference, another view): then the texture follows the shape, not that image's framing."""
    img = image.replace('\\', '/')
    n = '%02d' % attempt
    q = texture_quality if texture_quality in ('standard', 'detailed') else 'standard'
    upload = upload_step(img, size_bytes, content_type)
    if mode == 'geometry':            # the model only; its texture is a second paid step the user approves after a look
        return f"""{RULES}

{upload}
2. tripo_image_to_model(family="hd", model_version="v3.5-20261108", texture=false, geometry_quality="standard",
   face_limit={high_faces}, image_key=<object_key>, idempotency_key="{key_prefix}-hdgeo-{n}"). Wait for it.
{export_step(3, "the model id from step 2")}
Final structured output: ok=true, high_model_id=<that model id>, high_url=<its download_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
high_model_id if you already have it."""
    if mode in ('texture', 'retexture') and untextured_hd:
        if texture_prompt:
            upload = '1. (no upload needed: the texture comes from a text prompt)'
            src = 'prompt_text=%s' % json.dumps(texture_prompt[:1500], ensure_ascii=False)
        else:
            src = 'image_key=<object_key>'
        key = '%s-%s-%s' % (key_prefix, 'hdtexture' if mode == 'texture' else 'retex', n)
        al = texture_align if texture_align in ('original_image', 'geometry') else 'original_image'
        step2 = f"""2. tripo_texture_model(source_model_id="{untextured_hd}", {src}, texture_quality="{q}",
   delight=true, texture_alignment="{al}", idempotency_key="{key}"). Wait for it."""
    else:
        key = '%s-hdtex-%s' % (key_prefix, n)
        step2 = f"""2. tripo_image_to_model(family="hd", model_version="v3.5-20261108", texture=true, texture_quality="{q}",
   delight=true, geometry_quality="standard", face_limit={high_faces}, image_key=<object_key>,
   idempotency_key="{key}"). Wait for it."""
    return f"""{RULES}

{upload}
{step2}
{export_step(3, "the model id from step 2")}
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its download_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""


def character_prompt(image, size_bytes, content_type, key_prefix, attempt=1):
    """A character (four-legged animal): Smart Mesh P2, quads, 25000 faces, symmetric, textured (2026-12-09). The
    settings that worked for the quadruped-walk skill's lion and fox (references/model.md); fewer faces broke the face
    and the mane into shards."""
    img = image.replace(os.sep, '/')
    n = '%02d' % attempt
    return f"""{RULES}

{upload_step(img, size_bytes, content_type)}
2. tripo_image_to_model(family="smart_mesh", model_version="Nexus-v2.0-20260801", quad=true, face_limit=25000,
   symmetry=true, texture=true, texture_quality="standard", delight=true, image_key=<object_key>,
   idempotency_key="{key_prefix}-char-{n}"). Wait for it.
{export_step(3, "the model id from step 2", 'fbx')}
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its download_url>.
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
{export_step(3, "the model id from step 2")}
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its download_url>.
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
{export_step(5, "the model id from step 4")}
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its download_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""


ASSETS_ONLY = ['mcp__tripo__tripo_get_model_task', 'Bash(sleep:*)'] + EXPORT_TOOLS


def assets_prompt(hd_id, fmt='glb'):
    return f"""You are one step inside the MenaProp app. The Tripo model already exists ({hd_id}); do NOT start any
model, texture or image task. {PLAIN}
{export_step(1, hd_id, fmt)}
Final structured output: ok=true, hd_model_id="{hd_id}", high_url=<that download_url>. If a call fails: ok=false and
error = one short sentence."""



def subscription_env(api_key=None):
    """Environment for Claude Code processes: the user's claude.ai login only. API keys are removed, so a key that is
    set on the machine one day can never make the app's chats bill the API. Only a chat the user switched to API
    credits passes api_key (the key saved in Settings): then that process alone spends API credits."""
    env = dict(os.environ)
    for k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX'):
        env.pop(k, None)
    if api_key:
        env['ANTHROPIC_API_KEY'] = api_key
    return env


def find_claude():
    for name in ('claude', 'claude.exe', 'claude.cmd'):
        p = shutil.which(name)
        if p:
            return p
    local = os.path.join(os.environ.get('USERPROFILE', ''), '.local', 'bin', 'claude.exe')
    return local if os.path.isfile(local) else None


# ---- low-poly candidates made by Tripo (2026-12-06; the flow is nc's, branch naci_development). Each candidate is its
# own paid task with its own fixed key, so asking for the same batch again returns the tasks that already exist.
CAND_BASE = ['mcp__tripo__tripo_get_model_task', 'mcp__tripo__tripo_get_model_task_progress',
             'mcp__tripo__tripo_get_model_asset', 'mcp__tripo__tripo_get_model_task_by_idempotency_key', 'Bash(sleep:*)'] + EXPORT_TOOLS
CAND_TOOL = {'p1': 'tripo_image_to_model', 'p2': 'tripo_image_to_model', 'remesh': 'tripo_remesh_model',
             'smart': 'tripo_smart_low_poly_model'}
CAND_SCHEMA = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean'},
        'error': {'type': 'string'},
        'candidates': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'n': {'type': 'integer'}, 'model_id': {'type': 'string'}, 'url': {'type': 'string'},
            'error': {'type': 'string'}}, 'required': ['n']}},
    },
    'required': ['ok'],
}


def candidate_key(key_prefix, kind, batch, n, faces):
    return '%s-cand-%s-b%d-c%d-%d' % (key_prefix, kind, batch, n, faces)


def candidates_prompt(kind, items, key_prefix, batch, image=None, size_bytes=0, content_type='', source_model=None):
    """kind: p1 / p2 (Smart Mesh from the image), remesh (Tripo retopology of an untextured HD: source_model),
    smart (Tripo low-poly of a textured HD: source_model). items = [(n, faces), ...]."""
    tool = CAND_TOOL[kind]
    rules = f"""You are one step inside the MenaProp app. Do exactly the Tripo steps below with the Tripo MCP tools, then
stop. Do not do anything else, do not write files, do not explain. Every {tool} call is PAID: make each call listed
below once, with exactly the idempotency key given; never use another key and never start a task that is not listed.
If a call says the idempotency key was already used, that is fine: it returns the task that already exists; use it.
If a call is refused because too many tasks are running, run Bash `sleep 20` and make the SAME call with the SAME key
again. If a task fails, do not start it again: report that candidate with an error and go on with the next one.
Work on one candidate at a time: start its task, wait for it by calling tripo_get_model_task (Bash `sleep 15`
between checks; give up on a candidate after 20 minutes and report it with an error), then start the next. When a
task succeeds its model id is task.model_ids[0]: get its file as below and keep its download_url as url.
{export_step('*', 'the candidate model id', 'fbx' if kind == 'p2' else 'glb')}
Never echo signed URLs or upload keys in text, except url in the final output.
{PLAIN}"""
    lines = []
    for n, faces in items:
        key = candidate_key(key_prefix, kind, batch, n, faces)
        if kind in ('p1', 'p2'):
            lines.append('   c%d: tripo_image_to_model(family="smart_mesh", model_version="%s", texture=false, %sface_limit=%d, '
                         'image_key=<object_key>, idempotency_key="%s")' % (
                             n, 'Nexus-v2.0-20260801' if kind == 'p2' else 'Nexus-v1.0-20260214',
                             'quad=true, ' if kind == 'p2' else '', faces, key))
        elif kind == 'remesh':
            lines.append('   c%d: tripo_remesh_model(source_model_id="%s", face_limit=%d, quad=false, idempotency_key="%s")' % (
                n, source_model, faces, key))
        else:
            lines.append('   c%d: tripo_smart_low_poly_model(source_model_id="%s", face_limit=%d, quad=false, do_bake=false, '
                         'part_names=<every part name from step 1>, idempotency_key="%s")' % (n, source_model, faces, key))
    if kind in ('p1', 'p2'):
        first = upload_step((image or '').replace('\\', '/'), size_bytes, content_type)
    elif kind == 'smart':
        first = f"""1. tripo_get_model_asset(model_id="{source_model}"). If parts_known is not true or part_names is empty, start
   nothing: final output ok=false, error="Tripo has no part list for this model, so it cannot make a low-poly from it."
"""
    else:
        first = '1. (nothing to upload: the candidates are made from a model that is already on Tripo)'
    return f"""{rules}

{first}
2. The candidates, in this order:
{chr(10).join(lines)}
Final structured output: candidates = one entry for every candidate above: {{n, model_id, url}} when it worked,
{{n, error}} (one short English sentence) when it did not. ok=true when at least one candidate has a url; otherwise
ok=false and error = one short English sentence saying what went wrong."""


def candidates(kind, items, key_prefix, batch, work_dir, on_step, on_proc=None, image=None, source_model=None,
               model='sonnet'):
    """Runs one batch of Tripo candidates. Returns {ok, error, candidates: [{n, model_id, url} | {n, error}]}.
    on_step(label, tool, tool_input): tool_input holds the idempotency key of a paid call."""
    if kind not in CAND_TOOL:
        raise RuntimeError('unknown candidate kind')
    size, ctype = 0, ''
    if kind in ('p1', 'p2'):
        ext = os.path.splitext(image or '')[1].lower()
        ctype = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}.get(ext)
        if not ctype or not os.path.isfile(image):
            raise RuntimeError('the image must be PNG, JPG or WebP')
        size = os.path.getsize(image)
        if size > 20 * 1024 * 1024:
            raise RuntimeError('the image is over the 20 MB limit')
        allowed = CAND_BASE + ['mcp__tripo__tripo_create_image_upload_grant', 'mcp__tripo__tripo_image_to_model', 'Bash(curl:*)']
    elif not source_model:
        raise RuntimeError('this needs a model that is already on Tripo')
    else:
        allowed = CAND_BASE + ['mcp__tripo__' + CAND_TOOL[kind]]
    text = candidates_prompt(kind, items, key_prefix, batch, os.path.abspath(image) if image else None, size, ctype, source_model)
    return _agent(text, allowed, CAND_SCHEMA, work_dir, on_step, on_proc, model, (10 + 22 * len(items)) * 60, tool_input=True)


def run(image, key_prefix, high_faces, work_dir, on_step, on_proc=None, model='sonnet', timeout_s=40 * 60,
        existing=None, paid=None, multiview=False, views_dir=None, geometry_only=False, texture_align='original_image',
        character=False):
    """Runs the Tripo step. Returns the structured result dict (ok, hd_model_id, high_url) or raises RuntimeError.
    existing = the job's stored ids. With 'hd_model_id' (a textured HD) no task is started at all, only the short-lived
    download link is read again (free). With only an old untextured 'high_model_id', that model is textured (one paid
    task) instead of generating a new one.
    paid = an explicit paid request from the job's chat (after the user confirmed it in the app):
      {'action': 'regenerate' | 'retexture', 'attempt': n, 'texture_quality': ..., 'texture_prompt': ..., 'high_faces': ...}"""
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
                          paid.get('texture_prompt'), texture_align)
        elif paid.get('multiview') and views_dir:
            os.makedirs(views_dir, exist_ok=True)
            text = multiview_prompt(os.path.abspath(image), size, ctype, key_prefix, int(paid.get('high_faces') or paid.get('highFaces') or high_faces),
                                    os.path.abspath(views_dir), paid.get('attempt', 2), paid.get('texture_quality', 'standard'))
        else:
            text = prompt(os.path.abspath(image), size, ctype, key_prefix, int(paid.get('high_faces') or paid.get('highFaces') or high_faces),
                          None, 'regenerate', paid.get('attempt', 2), paid.get('texture_quality', 'standard'))
        allowed = ALLOWED + MULTIVIEW_TOOLS
    elif geometry_only and existing.get('high_model_id'):
        # the untextured model exists: only its link is read. Never the texture step from here: that one is paid and
        # starts only after the user approved the model.
        text, allowed = assets_prompt(existing['high_model_id']), ASSETS_ONLY
    elif existing.get('hd_model_id'):
        text, allowed = assets_prompt(existing['hd_model_id'], 'fbx' if character else 'glb'), ASSETS_ONLY
    else:
        ext = os.path.splitext(image)[1].lower()
        ctype = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}.get(ext)
        if not ctype:
            raise RuntimeError('the image must be PNG, JPG or WebP')
        size = os.path.getsize(image)
        if size > 20 * 1024 * 1024:
            raise RuntimeError('the image is over the 20 MB limit')
        old = existing.get('high_model_id')
        if character:
            text, allowed = character_prompt(os.path.abspath(image), size, ctype, key_prefix), ALLOWED
        elif geometry_only and not old:
            text, allowed = prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces, mode='geometry'), ALLOWED
        elif multiview and views_dir and not old:
            os.makedirs(views_dir, exist_ok=True)
            text, allowed = multiview_prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces,
                                             os.path.abspath(views_dir)), ALLOWED + MULTIVIEW_TOOLS
        else:
            text, allowed = prompt(os.path.abspath(image), size, ctype, key_prefix, high_faces,
                                   untextured_hd=old, mode='texture' if old else 'new', texture_align=texture_align), ALLOWED
    return _agent(text, allowed, SCHEMA, work_dir, on_step, on_proc, model, timeout_s)


def _agent(text, allowed, schema, work_dir, on_step, on_proc, model, timeout_s, tool_input=False):
    """One headless Claude Code run with an allow-list; returns its structured output."""
    exe = find_claude()
    if not exe:
        raise RuntimeError('Claude Code not found (open the setup screen from the menu)')
    os.makedirs(work_dir, exist_ok=True)
    cmd = [exe, '-p', text,
           '--output-format', 'stream-json', '--verbose', '--permission-mode', 'dontAsk',
           '--allowedTools', *allowed, '--no-session-persistence', '--json-schema', json.dumps(schema)]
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
                            on_step(LABELS[short], short, c.get('input') or {}) if tool_input else on_step(LABELS[short], short)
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
        # which tool and, for a shell command, only its first word: the rest can hold signed links
        what = sorted({'%s %s' % (d.get('tool_name', '?'), str((d.get('tool_input') or {}).get('command') or '').split(' ')[0][:20])
                       for d in result['permission_denials'] if isinstance(d, dict)})
        label = 'Tripo: a step that is not allowed was blocked (%s)' % ', '.join(w.strip() for w in what)[:120]
        on_step(label, 'denied', {}) if tool_input else on_step(label, 'denied')
    return out


def character_views_prompt(views_dir, key_prefix, attempt=1):
    """A character's furless body from its four furless views (fur step, 2026-12-09): Smart Mesh P2, no texture (a grey
    body under the fur cards). One paid step: tripo_multiview_to_model."""
    out = views_dir.replace(os.sep, '/')
    have = {v: os.path.getsize(os.path.join(views_dir, v + '.png')) for v in ('front', 'left', 'back', 'right')}
    n = '%02d' % attempt
    return f"""{RULES}
The only paid step here is tripo_multiview_to_model: never repeat it with a new key.

The four views already exist as files; do not generate any image.
1. For each of these files: {', '.join('"%s/%s.png" (%d bytes)' % (out, v, s) for v, s in have.items())}
   call tripo_create_image_upload_grant(content_type="image/png", size_bytes=<its size>) and upload it with ONE Bash
   call: curl -s --fail -X PUT <each required header as -H "Name: value"> --data-binary @"<the file>" "<upload_url>"
   Keep each view's object_key.
2. tripo_multiview_to_model(family="smart_mesh", model_version="Nexus-v2.0-20260801", quad=true, face_limit=25000,
   symmetry=true, texture=false, front=<front object_key>, left=<left object_key>, back=<back object_key>,
   right=<right object_key>, idempotency_key="{key_prefix}-barebody-{n}"). Wait for it.
{export_step(3, "the model id from step 2", 'fbx')}
Final structured output: ok=true, hd_model_id=<that model id>, high_url=<its download_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why, plus the
hd_model_id if you already have it."""


def run_views_model(views_dir, key_prefix, work_dir, on_step, on_proc=None, model='sonnet', timeout_s=40 * 60):
    """The furless body of a character from its four views (one paid Tripo task). Returns the structured result."""
    return _agent(character_views_prompt(os.path.abspath(views_dir), key_prefix), ALLOWED + MULTIVIEW_TOOLS, SCHEMA, work_dir,
                  on_step, on_proc, model, timeout_s)


TEXTURE_BODY_TOOLS = ['mcp__tripo__tripo_create_model_upload_grant', 'mcp__tripo__tripo_import_model',
                      'mcp__tripo__tripo_texture_model', 'mcp__tripo__tripo_get_model_task', 'mcp__tripo__tripo_get_model_task_progress',
                      'mcp__tripo__tripo_get_model_asset', 'mcp__tripo__tripo_get_model_task_by_idempotency_key', 'Bash(curl:*)', 'Bash(sleep:*)'] + EXPORT_TOOLS


def texture_body_prompt(model_file, key_prefix, animal, attempt=1):
    """A character's body coloured by Tripo (fur step, 2026-12-09): import our GLB as it is, texture it from a text prompt,
    unlit (delight, flat albedo). The fur takes its colours from it. Paid: the texture; the import as Tripo charges it."""
    f = model_file.replace(os.sep, '/'); size = os.path.getsize(model_file); n = '%02d' % attempt
    text = ('Realistic %s coat colours as a flat unlit albedo texture: the natural colour pattern of this animal on every part of the '
            'body, head, ears, legs, paws, belly, chest and tail; no lighting, no shading, no shadows, no highlights, no ambient '
            'occlusion; even, matte, painted colour only.') % (animal or 'animal')
    return f"""{RULES}
The paid steps here are tripo_import_model and tripo_texture_model: never repeat either with a new key.

1. tripo_create_model_upload_grant(format="glb", size_bytes={size}). Upload "{f}" with ONE Bash call:
   curl -s --fail -X PUT -H "Content-Type: application/octet-stream" <each other required header as -H "Name: value">
   --data-binary @"{f}" "<upload_url>"
2. tripo_import_model(resource_key=<object_key>, skip_normalization=true, idempotency_key="{key_prefix}-bodyimport-{n}"). Wait for it;
   its model id is task.model_ids[0].
3. tripo_texture_model(source_model_id=<that model id>, prompt_text={json.dumps(text)}, texture_quality="standard", delight=true,
   texture_alignment="geometry", idempotency_key="{key_prefix}-bodytex-{n}"). Wait for it.
{export_step(4, "the textured model id from step 3")}
Final structured output: ok=true, hd_model_id=<the textured model id>, high_url=<its download_url>.
If anything failed: ok=false, error = one short English sentence saying which step failed and why."""


def run_texture_body(model_file, key_prefix, animal, work_dir, on_step, on_proc=None, model='sonnet', timeout_s=40 * 60):
    return _agent(texture_body_prompt(os.path.abspath(model_file), key_prefix, animal), TEXTURE_BODY_TOOLS, SCHEMA, work_dir,
                  on_step, on_proc, model, timeout_s)
