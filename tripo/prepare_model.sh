#!/bin/sh
# Download a Tripo textured model and prepare it for Substance (asset chat, 2026-12-05).
# sh prepare_model.sh "<signed model_url>" <out_dir> <name>
# Writes <name>.glb, <name>_basecolor.jpg|png, <name>.fbx and shots/<name>_sheet.jpg. Never log the URL.
set -e
url="$1"; out="$2"; name="$3"
here="$(cd "$(dirname "$0")" && pwd -W 2>/dev/null || pwd)"
blender() { sh "$here/blender.sh" "$@"; }     # the Blender installed on this machine
case "$url" in
  https://*.tripo3d.com/*|https://*.tripo3d.ai/*) ;;
  *) echo "prepare_model.sh: refused, the model URL must be an https Tripo link" >&2; exit 2 ;;
esac
case "$name" in *[!A-Za-z0-9_]*|"") echo "prepare_model.sh: name must be letters, digits or _" >&2; exit 2 ;; esac
mkdir -p "$out/shots"
curl -s --fail --proto "=https" --proto-redir "=https" --max-filesize 300000000 -o "$out/$name.glb" -w "download %{http_code} %{size_download} bytes\n" "$url"
python -I - "$out/$name.glb" "$out" "$name" <<'PY'
import json, struct, sys, os
p, out, name = sys.argv[1:4]
f = open(p, 'rb'); f.read(12)
l, _ = struct.unpack('<II', f.read(8)); j = json.loads(f.read(l)); l2, _ = struct.unpack('<II', f.read(8)); b = f.read(l2)
m = j['materials'][0]['pbrMetallicRoughness']
idx = j['textures'][m['baseColorTexture']['index']]['source']
im = j['images'][idx]; bv = j['bufferViews'][im['bufferView']]
data = b[bv.get('byteOffset', 0):bv.get('byteOffset', 0) + bv['byteLength']]
fn = os.path.join(out, name + '_basecolor' + ('.jpg' if im.get('mimeType') == 'image/jpeg' else '.png'))
open(fn, 'wb').write(data); print('basecolor', fn, len(data))
PY
blender --background --factory-startup --python "$here/glb_to_fbx.py" -- "$out/$name.glb" "$out/$name.fbx" 2>&1 | grep -E "^FBX |rror" || true
# The model picture: flat-sheet view, the model's own texture on the left, wireframe on the right (nc 2026-12-05:
# the old front/side/top sheet was plain grey, so a textured model did not look textured).
blender --background --factory-startup --python "$here/candidate_shot.py" -- "$out/$name.glb" "$out/shots/$name.png" texture 2>&1 | grep -E "TRIS|rror" || true
magick "$out/shots/${name}_solid.png" "$out/shots/${name}_wire.png" +append -resize 1800x -quality 88 "$out/shots/${name}_sheet.jpg"
rm -f "$out/shots/${name}_solid.png" "$out/shots/${name}_wire.png"
echo "prepared $out/$name.fbx"
