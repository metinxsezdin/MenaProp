# usage: sh run.sh <groom folder, D:/... form> <version, e.g. v05>
# Runs the folder's own scripts/02_groom.py, then builds renders/<version>_sheet.png
G="$1"; V="$2"
[ -e "$G/monkey_groom_$V.blend" ] && { echo "$V exists, pick a new version"; exit 1; }
"/c/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b --factory-startup -P "$G/scripts/02_groom.py" -- "$G" $V 2>&1 | grep -E "^(SYM|AREA|EYE|ROOTS|CLUMPS|CARDS|GUIDES|FBX|Trace|  File|[A-Za-z]*Error)"
cd "$G/renders" && magick montage ${V}_q.png ${V}_side.png ${V}_front.png ${V}_back.png ${V}_head.png ${V}_rim.png ${V}_guides.png ${V}_guides_side.png -tile 2x4 -geometry 900x675+4+4 ${V}_sheet.png
