# Variations of an object (2026-12-06): new objects made from a finished one, each with another material, without a
# paid step. The run folder is copied under the new name: files and folders that start with the old name are renamed
# (tex4k_low.fbx -> tex4k_worn_low.fbx), and the records inside it (pair.json, summary.json, the material's json and
# logs) get the new folder and the new file names. Not copied: the version history, the chats, the viewer shots, what
# was sent to Prism, the low-poly candidates and scratch work; the variation starts its own.
import json
import os
import re
import shutil

SKIP_DIRS = {'versions', 'chat', 'shots', 'prism', 'candidates', 'work'}
TEXT_EXT = {'.json', '.txt', '.log', '.md', '.csv'}


def renamed(fn, old, new):
    """A file or folder name that starts with the object's name gets the new name."""
    return new + fn[len(old):] if fn == old or fn.startswith(old + '_') or fn.startswith(old + '.') else fn


def rewrite(text, src, dst, old, new):
    """The old folder and file names in a record (plain, JSON-escaped, with / or \\) become the new ones."""
    # the folder first, held by placeholders: the new folder name may start with the old object name (obj_worn_tripo),
    # and the name pass below must not rename it a second time
    held = []
    for a, b in ((src, dst), (src.replace('\\', '/'), dst.replace('\\', '/')), (src.replace('/', '\\'), dst.replace('/', '\\'))):
        for x, y in ((json.dumps(a)[1:-1], json.dumps(b)[1:-1]), (a, b)):
            if x in text:
                key = '\x00%d\x00' % len(held)
                held.append((key, y))
                text = text.replace(x, key)
    # a file name after a separator, a quote or a placeholder: .../tex4k_low.fbx, "tex4k_maps.jpg"; the name as a value
    text = re.sub(r'(?<=[\\/"\'\s\x00])%s(?=[_.])' % re.escape(old), new, text)
    text = re.sub(r'(?<=")%s(?=")' % re.escape(old), new, text)
    for key, y in held:
        text = text.replace(key, y)
    return text


def size(src):
    """Bytes a copy takes (what copy_run copies)."""
    total = 0
    for root, dirs, files in os.walk(src):
        if os.path.normpath(root) == os.path.normpath(src):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        total += sum(os.path.getsize(os.path.join(root, f)) for f in files)
    return total


def copy_run(src, old, dst, new):
    """Copy the run folder src of object old into dst (must not exist) as object new."""
    if os.path.exists(dst):
        raise ValueError('The folder for %s exists already.' % new)
    try:
        for root, dirs, files in os.walk(src):
            rel = os.path.relpath(root, src)
            if rel == '.':
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                tgt = dst
            else:
                tgt = os.path.join(dst, *[renamed(p, old, new) for p in rel.split(os.sep)])
            os.makedirs(tgt, exist_ok=True)
            for fn in files:
                s, t = os.path.join(root, fn), os.path.join(tgt, renamed(fn, old, new))
                if os.path.splitext(fn)[1].lower() in TEXT_EXT:
                    with open(s, encoding='utf-8', errors='surrogateescape') as f:
                        text = f.read()
                    with open(t, 'w', encoding='utf-8', errors='surrogateescape') as f:
                        f.write(rewrite(text, src, dst, old, new))
                else:
                    shutil.copyfile(s, t)
    except Exception:
        shutil.rmtree(dst, ignore_errors=True)
        raise


def rename_dir(src, old, new):
    """Target run folder for an in-place rename: keep the suffix pattern, replacing old at the start of the base name."""
    norm = os.path.normpath(src)
    base = os.path.basename(norm)
    nbase = renamed(base, old, new)
    if nbase == base and old != new:
        if base.lower() == old.lower() or base.lower().startswith(old.lower() + '_'):
            nbase = new + base[len(old):]
        else:
            nbase = new + '_tripo'
    return os.path.join(os.path.dirname(norm), nbase)


def rename_run(src, old, dst, new):
    """Rename the run folder src of object old to dst in place, renaming files/folders and rewriting text records.
    Moves the folder first so a locked file on Windows fails before anything is modified."""
    if os.path.normcase(os.path.normpath(dst)) != os.path.normcase(os.path.normpath(src)) and os.path.exists(dst):
        raise ValueError('The folder for %s exists already.' % new)
    try:
        os.rename(src, dst)
    except OSError as e:
        raise ValueError('Could not rename the folder (a file may be open in another program): %s' % e)
    for root, dirs, files in os.walk(dst, topdown=False):
        rel = os.path.relpath(root, dst).replace('\\', '/')
        if rel == 'versions/store' or rel.startswith('versions/store/'):
            continue                                       # version store blobs are named by hash and stay
        for fn in files:
            p = os.path.join(root, fn)
            if os.path.splitext(fn)[1].lower() in TEXT_EXT:
                with open(p, encoding='utf-8', errors='surrogateescape') as f:
                    text = f.read()
                out = rewrite(text, src, dst, old, new)
                if out != text:
                    with open(p, 'w', encoding='utf-8', errors='surrogateescape') as f:
                        f.write(out)
            nfn = renamed(fn, old, new)
            if nfn != fn:
                os.rename(p, os.path.join(root, nfn))
        for dn in dirs:
            if rel == 'versions' and dn == 'store':
                continue
            ndn = renamed(dn, old, new)
            if ndn != dn:
                os.rename(os.path.join(root, dn), os.path.join(root, ndn))


def record(j, new, dst, rewrite_value):
    """The job record of the variation: what describes how the object was made (not its chats, history or Prism)."""
    keep = ('mode', 'settings', 'tripo', 'provider', 'higgsfield', 'clean_image', 'high_file', 'low_file', 'hunyuan',
            'material', 'material_plan', 'summary')
    v = {k: json.loads(json.dumps(j[k])) for k in keep if k in j}
    if 'summary' in v:
        v['summary'] = json.loads(rewrite_value(json.dumps(v['summary'])))
    if j.get('image'):
        v['image'] = '/'.join(renamed(p, j['name'], new) for p in j['image'].replace('\\', '/').split('/'))
    return v
