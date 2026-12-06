#!/bin/sh
# Put the candidates' pick pictures side by side, 2 per row (asset chat, 2026-12-05).
# sh compare.sh <out.jpg> <pick1.jpg> <pick2.jpg> ...
set -e
out="$1"; shift
magick montage "$@" -tile 2x -geometry 1400x+10+10 -background white "$out"
magick "$out" -resize 2000x -quality 85 "$out"
echo "compare $out"
