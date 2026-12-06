#!/bin/sh
# Download one untextured Tripo Smart Mesh candidate and make its pick picture (asset chat, 2026-12-05).
# sh candidate.sh "<signed model_url>" <out_dir> <name> <label>
#   writes <out_dir>/<name>.glb (.fbx for quad models) and <out_dir>/<name>_pick.jpg (solid | wireframe, label + triangle count on top)
#   prints "TRIS <n>". Never log the URL. No texture, no Substance: those run only after nc picks a candidate.
set -e
url="$1"; out="$2"; name="$3"; label="$4"
here="$(cd "$(dirname "$0")" && pwd -W 2>/dev/null || pwd)"
case "$url" in
  https://*.tripo3d.com/*|https://*.tripo3d.ai/*) ;;
  *) echo "candidate.sh: refused, the model URL must be an https Tripo link" >&2; exit 2 ;;
esac
case "$name" in *[!A-Za-z0-9_]*|"") echo "candidate.sh: name must be letters, digits or _" >&2; exit 2 ;; esac
mkdir -p "$out"
# Quad models (Smart Mesh P2, quad HD) come as .fbx, triangle models as .glb: keep the real extension.
ext=glb; case "${url%%\?*}" in *.fbx|*.FBX) ext=fbx ;; esac
curl -s --fail --proto "=https" --proto-redir "=https" --max-filesize 300000000 -o "$out/$name.$ext" -w "download %{http_code} %{size_download} bytes\n" "$url"
tris=$(sh "$here/blender.sh" --background --factory-startup --python "$here/candidate_shot.py" -- "$out/$name.$ext" "$out/$name.png" 2>&1 | sed -n 's/^TRIS \([0-9]*\).*/\1/p' | tail -1)
[ -n "$tris" ] || { echo "candidate.sh: Blender did not render $name" >&2; exit 3; }
magick "$out/${name}_solid.png" "$out/${name}_wire.png" +append \
  -gravity north -background white -splice 0x70 -font Arial -pointsize 40 -fill "#16181b" \
  -annotate +0+14 "$label   $tris tris" -resize 1400x -quality 88 "$out/${name}_pick.jpg"
rm -f "$out/${name}_solid.png" "$out/${name}_wire.png"
echo "TRIS $tris"
