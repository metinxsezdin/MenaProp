#!/bin/sh
# Run the Blender of THIS machine.   sh blender.sh <blender args...>   |   sh blender.sh --where
# The path comes from the per-machine config written once by ../install.ps1
# (%LOCALAPPDATA%/PropPipeline/config.json). If the config is missing or its exe is gone, setup runs by itself once.
here="$(cd "$(dirname "$0")" && pwd -W 2>/dev/null || pwd)"
cfg="$(cygpath -u "$LOCALAPPDATA" 2>/dev/null || echo "$LOCALAPPDATA")/PropPipeline/config.json"
read_cfg() { [ -f "$cfg" ] && sed -n 's/.*"blender": *"\(.*\)".*/\1/p' "$cfg" | head -1; }
BLENDER="${PROP_BLENDER:-$(read_cfg)}"
if [ -z "$BLENDER" ] || [ ! -f "$BLENDER" ]; then
  powershell -NoProfile -ExecutionPolicy Bypass -File "$here/../install.ps1" >&2      # first run on this machine
  BLENDER="$(read_cfg)"
fi
if [ -z "$BLENDER" ] || [ ! -f "$BLENDER" ]; then echo "blender.sh: no Blender on this machine (install it or set PROP_BLENDER, then run install.ps1)" >&2; exit 3; fi
if [ "$1" = "--where" ]; then echo "$BLENDER"; exit 0; fi
exec "$BLENDER" "$@"
