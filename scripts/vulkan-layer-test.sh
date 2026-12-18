#!/bin/bash
# Test whether ReShade's Vulkan layer loads under Proton on DroidDeck.
# Default game: DOOM (2016), appid 379720. Usage:
#   bash vulkan-layer-test.sh            # set up the test
#   bash vulkan-layer-test.sh --undo     # remove everything it added
set -euo pipefail
APPID="${APPID:-379720}"
EXE="${EXE:-DOOMx64vk.exe}"
MARK="; WarpDeck vulkan-layer-test"

exe_path=$(find /mnt/droiddeck-sd /root /home -name "$EXE" 2>/dev/null | head -1 || true)
[ -n "$exe_path" ] || { echo "Can't find $EXE. Is the game installed?"; exit 1; }
G=$(dirname "$exe_path")
SA=$(dirname "$(dirname "$G")")            # .../steamapps
REG="$SA/compatdata/$APPID/pfx/system.reg"
[ -f "$REG" ] || { echo "No Wine prefix at $REG. Launch the game once first, then rerun."; exit 1; }
echo "Game:   $G"
echo "Prefix: $REG"

if [ "${1:-}" = "--undo" ]; then
  rm -f "$G/ReShade64.dll" "$G/ReShade64.json" "$G/ReShade.ini" "$G/ReShade.log" "$G/ReShadePreset.ini"
  [ -f "$REG.warpdeck.bak" ] && cp "$REG.warpdeck.bak" "$REG" && rm "$REG.warpdeck.bak"
  echo "Undone. Also clear the game's Launch Options in Steam."
  exit 0
fi

# 1. ReShade add-on build
W=/tmp/warpdeck-vk && mkdir -p "$W" && cd "$W"
if [ ! -f ReShade64.dll ]; then
  V=$(curl -s https://reshade.me | grep -o 'ReShade_Setup_[0-9.]*_Addon\.exe' | head -1)
  echo "Downloading $V"
  curl -sLO "https://reshade.me/downloads/$V"
  unzip -o -q "$V" ReShade64.dll ReShade64.json 2>/dev/null || unzip -o -q "$V" ReShade64.dll || true
fi
[ -f ReShade64.dll ] || { echo "Couldn't extract ReShade64.dll"; exit 1; }
cp ReShade64.dll "$G/"
if [ -f ReShade64.json ]; then
  cp ReShade64.json "$G/"
else
  echo "Setup had no ReShade64.json; writing one."
  cat > "$G/ReShade64.json" <<'EOF'
{
  "file_format_version": "1.0.0",
  "layer": {
    "name": "VK_LAYER_reshade",
    "type": "GLOBAL",
    "library_path": ".\\ReShade64.dll",
    "api_version": "1.3.0",
    "implementation_version": "1",
    "description": "crosire's ReShade post-processing injector",
    "functions": {
      "vkGetInstanceProcAddr": "ReShadeGetInstanceProcAddr",
      "vkGetDeviceProcAddr": "ReShadeGetDeviceProcAddr"
    },
    "disable_environment": { "DISABLE_VK_LAYER_reshade_1": "1" }
  }
}
EOF
fi

# 2. Register the layer in the prefix registry (Z: = /)
[ -f "$REG.warpdeck.bak" ] || cp "$REG" "$REG.warpdeck.bak"
python3 - "$REG" "$G/ReShade64.json" "$MARK" <<'PY'
import sys, time
reg, json_path, mark = sys.argv[1:]
win = "Z:" + json_path.replace("/", "\\")
name = win.replace("\\", "\\\\")
text = open(reg, encoding="utf-8", errors="surrogateescape").read()
if mark in text:
    print("Layer already registered.")
    sys.exit(0)
block = (f"\n{mark}\n[Software\\\\Khronos\\\\Vulkan\\\\ImplicitLayers] {int(time.time())}\n"
         f"\"{name}\"=dword:00000000\n")
open(reg, "a", encoding="utf-8", errors="surrogateescape").write(block)
print("Registered layer:", win)
PY

cat <<EOF

Set up. Now:
  1. Steam > DOOM > Properties > Launch Options:
       PROTON_LOG=1 VK_LOADER_DEBUG=layer %command%
  2. In DOOM: Settings > Advanced > Graphics API = Vulkan, then restart the game.
  3. Look for the ReShade banner at the top. Play a minute, quit.
  4. Check:
       ls "$G" | grep -i reshade; grep -i -c reshade ~/steam-$APPID.log
Undo everything:  bash $0 --undo
EOF
