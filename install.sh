#!/usr/bin/bash
# Whisptastic installer: sets up or verifies the local dictation tool on this machine.
# Package hints for Fedora (dnf), Debian/Ubuntu (apt) and Arch (pacman), all checks look at files, not packages.
#
#   ./install.sh --check   only report what is missing or different, change nothing
#   ./install.sh           install / repair (idempotent: safe to run again)
#   ./install.sh --herdr   additionally bind Ctrl+Alt+V in Herdr, so Claude stays visible while dictating
#   ./install.sh --list-models          show the model catalog (models.json) and what is installed
#   ./install.sh --model <id> [...]     additionally download these catalog models (SHA256-checked)
#
# What it does: checks system packages, builds whisper.cpp v1.9.5 (CPU and, if possible, Vulkan),
# downloads the Parakeet model and verifies its SHA256 before first use, installs launchers, icon,
# start menu entry and the Pi/OMP extensions with this machine's paths, moves settings of the old name
# herdr-voice over, then runs the tests.
# It never edits ~/.claude/keybindings.json, terminal configs or WirePlumber settings. No audio is recorded.
set -euo pipefail
umask 077
case $HOME in
  *[\'\"\`\$\\]* | *$'\n'*)
    printf 'Your home folder path contains quotes, $, ` or \\. The desktop entry and Herdr key cannot hold it safely.\n' >&2
    exit 1 ;;
esac

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET="$HOME/.local/share/whisptastic"
OLD_TARGET="$HOME/.local/share/herdr-voice"  # install folder before 1.7.0
WHISPER="$HOME/.local/src/whisper.cpp"
WHISPER_TAG=v1.9.5
WHISPER_COMMIT=d1be6fde11ac6e0407606b4e42fe72d34add8037  # tags can be moved, the commit cannot
CHECK=0
HERDR_BIND=0  # --herdr: add the Ctrl+Alt+V binding to ~/.config/herdr/config.toml (backup first)
LIST_MODELS=0
WANTED=()     # --model <id>: extra catalog models to download
expect_model=0
for arg in "$@"; do
  if ((expect_model)); then WANTED+=("$arg"); expect_model=0; continue; fi
  case $arg in
    --check) CHECK=1 ;;
    --herdr) HERDR_BIND=1 ;;
    --list-models) LIST_MODELS=1 ;;
    --model) expect_model=1 ;;
    *) printf 'Unknown option: %s (allowed: --check, --herdr, --list-models, --model <id>)\n' "$arg" >&2; exit 2 ;;
  esac
done
((expect_model)) && { printf -- '--model needs an id, see --list-models\n' >&2; exit 2; }

# Model catalog: models.json is the single source (file, id, URL, SHA256 from Hugging Face LFS, size).
# One line per model: id file sha256 bytes default url. Only catalog files are ever installed.
declare -A MODEL_FILE=() MODEL_URL=() MODEL_SHA=() MODEL_BYTES=()
MODEL_IDS=()
REQUIRED_MODEL=
# The same validation as the app (backend.load_catalog, strict): one bad entry stops the installer instead
# of installing from half a catalog. Captured first, because a failing process substitution would not stop set -e.
catalog=$(/usr/bin/python3 -I -B -c '
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import backend
try:
    entries = backend.load_catalog(Path(sys.argv[1]) / "models.json", strict=True)
except ValueError as exc:
    sys.exit(str(exc))
for m in entries:
    print(m["id"], m["file"], m["sha256"], m["bytes"], int(m.get("default", False)), m["url"])
' "$HERE") || { printf 'models.json is invalid, stopping.\n' >&2; exit 1; }
while read -r id file sha bytes default url; do
  MODEL_IDS+=("$id"); MODEL_FILE[$id]=$file; MODEL_URL[$id]=$url; MODEL_SHA[$id]=$sha; MODEL_BYTES[$id]=$bytes
  [[ $default == 1 ]] && REQUIRED_MODEL=$id
done <<< "$catalog"
[[ -n $REQUIRED_MODEL ]] || { printf 'models.json: no default model\n' >&2; exit 1; }
for id in "${WANTED[@]}"; do
  [[ -n $id && -n ${MODEL_FILE[$id]:-} ]] || { printf 'Unknown model: %s (see --list-models)\n' "$id" >&2; exit 2; }
done
if ((LIST_MODELS)); then
  for id in "${MODEL_IDS[@]}"; do
    state="not installed"; [[ -f "$WHISPER/models/${MODEL_FILE[$id]}" ]] && state=installed
    [[ $id == "$REQUIRED_MODEL" ]] && state="$state, default"
    printf '  %-18s %5d MB  %s\n' "$id" $((MODEL_BYTES[$id] / 1000000)) "$state"
  done
  printf '\nInstall: ./install.sh --model <id>\n'
  exit 0
fi

ok()   { printf '  ok    %s\n' "$*"; }
todo() { printf '  TODO  %s\n' "$*"; TODOS=$((TODOS + 1)); }
fail() { printf '  ERROR %s\n' "$*" >&2; exit 1; }
info() { printf '  info  %s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
TODOS=0

# Write a file only if its content differs (so --check can report and reruns change nothing).
put() {  # put <mode> <path>  (content on stdin)
  local mode=$1 path=$2 tmp
  tmp=$(mktemp)
  cat > "$tmp"
  if [[ -f "$path" ]] && cmp -s "$tmp" "$path"; then
    ok "$path"
    rm -f -- "$tmp"
  elif ((CHECK)); then
    todo "$path missing or different"
    rm -f -- "$tmp"
  else
    mkdir -p -- "$(dirname -- "$path")"
    install -m "$mode" -- "$tmp" "$path"
    rm -f -- "$tmp"
    ok "$path written"
  fi
}

# Package names differ per distribution, the checks below do not: they look for commands and files.
. /etc/os-release 2>/dev/null || true
case " ${ID:-} ${ID_LIKE:-} " in
  *" fedora "*|*" rhel "*)
    PKG="sudo dnf install"
    BASE_PKGS="python3-gobject gtk4 bubblewrap pipewire-utils util-linux curl git cmake make gcc-c++"
    LAYER_PKGS="gtk4-layer-shell"
    GPU_PKGS="vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers" ;;
  *" debian "*|*" ubuntu "*)
    PKG="sudo apt install"
    BASE_PKGS="python3-gi python3-gi-cairo gir1.2-gtk-4.0 bubblewrap pipewire-bin util-linux curl git cmake make g++"
    LAYER_PKGS="libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0 (Debian 13 and newer, not packaged in Ubuntu 24.04)"
    GPU_PKGS="libvulkan-dev glslc spirv-headers mesa-vulkan-drivers" ;;
  *" arch "*)
    PKG="sudo pacman -S --needed"
    BASE_PKGS="python-gobject python-cairo gtk4 bubblewrap pipewire pipewire-audio util-linux curl git cmake make gcc"
    LAYER_PKGS="gtk4-layer-shell"
    GPU_PKGS="vulkan-headers vulkan-icd-loader shaderc spirv-headers vulkan-radeon" ;;
  *)
    PKG="install with your package manager:"
    BASE_PKGS="PyGObject with cairo support, GTK 4, bubblewrap, PipeWire tools (pw-record, pw-dump), util-linux, curl, git, cmake, make, a C++ compiler"
    LAYER_PKGS="gtk4-layer-shell with its GObject introspection data"
    GPU_PKGS="Vulkan headers and loader, glslc, SPIR-V headers, Mesa RADV" ;;
esac
[[ -e /lib64/ld-linux-x86-64.so.2 ]] || { printf 'Whisptastic supports x86_64 Linux only (no /lib64/ld-linux-x86-64.so.2).\n' >&2; exit 1; }
LIB_DIR=$(dirname -- "$(readlink -f /lib64/ld-linux-x86-64.so.2)")

step "1. System packages"
missing=()
for cmd in python3 bwrap pw-record pw-dump prlimit flock findmnt sha256sum curl git cmake make c++; do
  command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
done
/usr/bin/python3 -c 'import cairo, gi; gi.require_foreign("cairo"); gi.require_version("Gtk", "4.0"); from gi.repository import Gtk' \
  2>/dev/null || missing+=("PyGObject with cairo/GTK 4")
if ((${#missing[@]})); then
  fail "Missing: ${missing[*]}
        $PKG $BASE_PKGS"
fi
ok "Python/GTK 4, bubblewrap, PipeWire tools, build tools"
if [[ -f $LIB_DIR/libgtk4-layer-shell.so.0 ]] \
   && /usr/bin/python3 -c 'import gi; gi.require_version("Gtk4LayerShell", "1.0")' 2>/dev/null; then
  ok "gtk4-layer-shell (floating layer above the chat)"
else
  info "Optional, for the floating layer: $PKG $LAYER_PKGS. Without it Whisptastic opens a normal window"
fi
VULKAN_DEPS=1
command -v glslc >/dev/null 2>&1 || VULKAN_DEPS=0
for f in /usr/include/vulkan/vulkan.h /usr/include/spirv/unified1/spirv.hpp "$LIB_DIR/libvulkan.so" \
         /usr/share/vulkan/icd.d/radeon_icd.x86_64.json; do
  [[ -e $f ]] || VULKAN_DEPS=0
done
if ((VULKAN_DEPS)); then ok "Vulkan build dependencies"; else
  info "Optional, for AMD GPUs: $PKG $GPU_PKGS"
fi

step "2. Program files in $TARGET"
if [[ "$HERE" != "$TARGET" ]]; then
  for f in backend.py bridge.py i18n.py voice.py settings_window.py voice.css harness.mjs claude-editor codex-editor whisptastic.svg whisptastic-mark.svg icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json VERSION CHANGELOG.md; do
    mode=600; [[ $f == *-editor || $f == install.sh ]] && mode=700
    put "$mode" "$TARGET/$f" < "$HERE/$f"
  done
  for f in whisptastic claude-voice codex-voice; do put 700 "$TARGET/bin/$f" < "$HERE/bin/$f"; done
else
  ok "already running from $TARGET"
fi
[[ -d "$TARGET" ]] && ! ((CHECK)) && chmod 700 "$TARGET"

step "3. whisper.cpp $WHISPER_TAG"
if [[ ! -d "$WHISPER/.git" ]]; then
  if ((CHECK)); then todo "whisper.cpp missing in $WHISPER"; else
    git clone --depth 1 --branch "$WHISPER_TAG" https://github.com/ggml-org/whisper.cpp.git "$WHISPER"
  fi
fi
if [[ -d "$WHISPER/.git" ]]; then
  tag=$(git -C "$WHISPER" describe --tags 2>/dev/null || echo unknown)
  commit=$(git -C "$WHISPER" rev-parse 'HEAD^{commit}' 2>/dev/null || echo unknown)
  if [[ $commit != "$WHISPER_COMMIT" ]]; then
    msg="whisper.cpp in $WHISPER is at $tag ($commit), expected $WHISPER_TAG ($WHISPER_COMMIT). Delete that folder and run ./install.sh again"
    if ((CHECK)); then todo "$msg"; else printf '%s. Stopping before building it.\n' "$msg" >&2; exit 1; fi
  fi
  [[ $commit == "$WHISPER_COMMIT" ]] && ok "source $tag ($WHISPER_COMMIT)"
  if [[ -x "$WHISPER/build/bin/parakeet-cli" && -x "$WHISPER/build/bin/whisper-cli" ]]; then ok "CPU build"
  elif ((CHECK)); then todo "CPU build missing"
  else
    cmake -S "$WHISPER" -B "$WHISPER/build" -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$WHISPER/build" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    ok "CPU build done"
  fi
  if [[ -f "$WHISPER/build-vulkan/bin/libggml-vulkan.so.0" ]]; then ok "Vulkan build (GPU)"
  elif ((! VULKAN_DEPS)); then info "No Vulkan build, Whisptastic runs on the CPU"
  elif ((CHECK)); then todo "Vulkan build missing (dependencies are there)"
  else
    cmake -S "$WHISPER" -B "$WHISPER/build-vulkan" -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$WHISPER/build-vulkan" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    ok "Vulkan build done"
  fi
fi

step "4. Models (download only with checksum)"
for id in "${MODEL_IDS[@]}"; do
  model=${MODEL_FILE[$id]}
  path="$WHISPER/models/$model"
  wanted=0
  [[ $id == "$REQUIRED_MODEL" ]] && wanted=1
  for w in "${WANTED[@]}"; do [[ $w == "$id" ]] && wanted=1; done
  if [[ -f "$path" ]]; then
    if [[ $(sha256sum -- "$path" | cut -d' ' -f1) == "${MODEL_SHA[$id]}" ]]; then ok "$id (SHA256 verified)"
    else fail "$id: checksum wrong. Do not use the file, delete it and download again: rm -f '$path'"; fi
  elif ((!wanted)); then
    ok "$id optional, not installed (./install.sh --model $id)"
  elif ((CHECK)); then todo "$id missing"
  else
    # Untrusted download: own empty directory on the same file system (so the final mv is atomic), size and
    # SHA256 verified before the file appears under its real name.
    mkdir -p "$WHISPER/models"
    rm -rf -- "$WHISPER/models"/.download.*  # partial downloads of an interrupted earlier run
    dir=$(mktemp -d "$WHISPER/models/.download.XXXXXX")
    if ! curl -sSL --fail --proto '=https' --proto-redir '=https' --max-filesize "${MODEL_BYTES[$id]}" \
         -o "$dir/$model" "${MODEL_URL[$id]}"; then
      rm -rf -- "$dir"; fail "$id: download failed."
    fi
    if [[ $(stat -c %s -- "$dir/$model") != "${MODEL_BYTES[$id]}" ]] \
       || [[ $(sha256sum -- "$dir/$model" | cut -d' ' -f1) != "${MODEL_SHA[$id]}" ]]; then
      rm -rf -- "$dir"; fail "$id: size or checksum wrong, download discarded."
    fi
    chmod 444 -- "$dir/$model"; mv -- "$dir/$model" "$path"; rmdir -- "$dir"
    ok "$id downloaded and verified"
  fi
done

step "5. Launchers, icon, menu entry"
put 755 "$HOME/.local/bin/whisptastic" < "$HERE/bin/whisptastic"
put 755 "$HOME/.local/bin/claude-voice" < "$HERE/bin/claude-voice"
put 755 "$HOME/.local/bin/codex-voice" < "$HERE/bin/codex-voice"
put 644 "$HOME/.local/share/icons/hicolor/scalable/apps/whisptastic.svg" < "$HERE/whisptastic.svg"
# Desktop Entry spec: quote the path when $HOME holds spaces. Quotes, backslashes, $ and ` are not supported there.
DESKTOP_EXEC="$HOME/.local/bin/whisptastic"
DESKTOP_EXEC=${DESKTOP_EXEC//%/%%}  # % starts a field code in Exec
[[ $DESKTOP_EXEC == *[[:space:]]* ]] && DESKTOP_EXEC="\"$DESKTOP_EXEC\""
put 644 "$HOME/.local/share/applications/whisptastic.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Whisptastic
GenericName=Local dictation
GenericName[de]=Lokales Diktat
Comment=Local voice dictation, audio stays on this computer
Comment[de]=Lokales Diktat, Audio bleibt auf dem Rechner
Exec=$DESKTOP_EXEC
Icon=whisptastic
Terminal=false
Categories=Utility;
StartupWMClass=whisptastic
EOF
# Icons of 1.4.0 that moved to icons/ under new names.
for old in "$TARGET/whisptastic-pill-symbolic.svg" "$TARGET/whisptastic-studio-symbolic.svg"; do
  [[ -f $old && ! -L $old ]] || continue
  if ((CHECK)); then todo "Old icon $old (removed on install)"; else rm -f -- "$old"; ok "$old removed"; fi
done
# Entries of the earlier name VOX: removed only if they are exactly ours.
for old in "$HOME/.local/share/applications/herdr-voice.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/vox.svg"; do
  [[ -f $old && ! -L $old ]] || continue
  if [[ $old == *.desktop ]] && ! grep -qx "Exec=$HOME/.local/bin/herdr-voice" "$old"; then continue; fi
  if ((CHECK)); then todo "Old VOX entry $old (removed on install)"; else rm -f -- "$old"; ok "$old removed"; fi
done
# Before 1.7.0 Whisptastic lived under the name herdr-voice. Settings move over once; old files are removed
# only if they are exactly ours (content check), the old folder only file by file and never if it is a git
# checkout, so nothing foreign is ever deleted.
retire() {  # retire <path> <reason>
  if ((CHECK)); then todo "$1 ($2, removed on install)"; else rm -f -- "$1"; ok "$1 removed ($2)"; fi
}
OLD_CONFIG="$HOME/.config/herdr-voice"
NEW_CONFIG="$HOME/.config/whisptastic"
if [[ -d $OLD_CONFIG && ! -L $OLD_CONFIG ]]; then
  if [[ -e $NEW_CONFIG || -L $NEW_CONFIG ]]; then todo "Old settings $OLD_CONFIG next to $NEW_CONFIG: check the old folder and delete it"
  elif ((CHECK)); then todo "Settings $OLD_CONFIG will move to $NEW_CONFIG"
  else mv -- "$OLD_CONFIG" "$NEW_CONFIG"; ok "Settings moved to $NEW_CONFIG"; fi
fi
old="$HOME/.local/bin/herdr-voice"
[[ -f $old && ! -L $old ]] && grep -qs '.local/share/herdr-voice/voice.py' "$old" && retire "$old" "old launcher"
for old in "$HOME/.pi/agent/extensions/herdr-voice.ts" "$HOME/.omp/agent/extensions/herdr-voice.ts"; do
  [[ -f $old && ! -L $old ]] && grep -qs 'registerVoice' "$old" && grep -qs "$OLD_TARGET/harness.mjs" "$old" \
    && retire "$old" "old extension, /voice would exist twice"
done
if [[ -d $OLD_TARGET && ! -L $OLD_TARGET && $(realpath -- "$OLD_TARGET") != "$HERE" && ! -e $OLD_TARGET/.git ]]; then
  for f in backend.py i18n.py voice.py settings_window.py voice.css harness.mjs whisptastic.svg \
           whisptastic-mark.svg icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py \
           README.md README.de.md MODELLE.md MODELS.md LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json \
           VERSION CHANGELOG.md bin/herdr-voice bin/claude-voice; do
    [[ -f $OLD_TARGET/$f && ! -L $OLD_TARGET/$f ]] && retire "$OLD_TARGET/$f" "old program folder"
  done
  # Claude sessions started before 1.7.0 still call this editor (their $VISUAL). It stays as a two-line forwarder
  # to the new one, so dictation keeps working there until they are restarted.
  old="$OLD_TARGET/claude-editor"
  if [[ -f $old && ! -L $old ]]; then
    put 755 "$old" <<EOF
#!/bin/sh
exec "$TARGET/claude-editor" "\$@"
EOF
  fi
  if ! ((CHECK)); then
    rm -rf -- "$OLD_TARGET/__pycache__"
    rmdir -- "$OLD_TARGET/icons" "$OLD_TARGET/bin" 2>/dev/null || true
    left=$(find "$OLD_TARGET" -mindepth 1 -maxdepth 1 ! -name claude-editor -printf . 2>/dev/null)
    [[ -n $left ]] && todo "$OLD_TARGET still holds other files, please check it yourself"
  fi
fi
if ! ((CHECK)); then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
fi

step "6. Agent integrations"
if [[ -d "$HOME/.pi/agent" ]]; then
  put 644 "$HOME/.pi/agent/extensions/whisptastic.ts" <<EOF
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@earendil-works/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (pi: ExtensionAPI) {
  registerVoice(pi, "Pi", matchesKey, truncateToWidth);
}
EOF
else ok "Pi not installed, skipped"; fi
if [[ -d "$HOME/.omp/agent" ]]; then
  put 644 "$HOME/.omp/agent/extensions/whisptastic.ts" <<EOF
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@oh-my-pi/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (omp: ExtensionAPI) {
  registerVoice(omp, "OMP", matchesKey, truncateToWidth, "voice-local");
}
EOF
else ok "OMP not installed, skipped"; fi
HERDR_CONFIG="$HOME/.config/herdr/config.toml"
# Herdr runs the binding through a shell. Paths without blanks or shell characters (umlauts included) stay
# as they are, so bindings written by earlier versions still match. Others get single quotes, which need no
# escaping inside the TOML string (the HOME guard above rules out quotes, $, ` and \).
shell_path() {
  if [[ $1 == *[[:space:]\;\&\|\<\>\(\)\*\?\[\]\#\~\!\{\}]* ]]; then printf "'%s'" "$1"; else printf '%s' "$1"; fi
}
HERDR_CMD="$(shell_path "$TARGET/claude-editor") --overlay"
OLD_HERDR_CMD="$(shell_path "$OLD_TARGET/claude-editor") --overlay"
HERDR_BIN=$(command -v herdr 2>/dev/null || true)
[[ -z $HERDR_BIN && -x "$HOME/.local/bin/herdr" ]] && HERDR_BIN="$HOME/.local/bin/herdr"
if [[ -z $HERDR_BIN ]]; then
  ok "Herdr not installed, skipped (optional)"
elif grep -qsxF "command = \"$HERDR_CMD\"" "$HERDR_CONFIG"; then
  ok "Herdr key Ctrl+Alt+V (Claude stays visible)"
elif grep -qsxF "command = \"$OLD_HERDR_CMD\"" "$HERDR_CONFIG"; then
  if ((CHECK)); then todo "Herdr key still points to $OLD_TARGET (switched on install)"; else
    backup="$HERDR_CONFIG.vor-whisptastic.$(date +%Y%m%d%H%M%S)"
    cp -p -- "$HERDR_CONFIG" "$backup"
    # Literal whole-line replacement (no sed: paths may contain characters sed would interpret).
    /usr/bin/python3 -I -B -c '
import sys
path, old, new = sys.argv[1:4]
with open(path, encoding="utf-8") as f:
    lines = f.read().split("\n")
with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(new if line == old else line for line in lines))
' "$HERDR_CONFIG" "command = \"$OLD_HERDR_CMD\"" "command = \"$HERDR_CMD\""
    if grep -qsxF "command = \"$HERDR_CMD\"" "$HERDR_CONFIG" && "$HERDR_BIN" config check >/dev/null 2>&1; then
      "$HERDR_BIN" server reload-config >/dev/null 2>&1 || true
      ok "Herdr key switched to $TARGET (backup: $backup)"
    else
      cp -p -- "$backup" "$HERDR_CONFIG"
      todo "Herdr rejects the updated config, previous state restored. Check: $HERDR_BIN config check"
    fi
  fi
elif ((HERDR_BIND && ! CHECK)); then
  mkdir -p -- "$(dirname -- "$HERDR_CONFIG")"
  backup=
  if [[ -f $HERDR_CONFIG ]]; then
    backup="$HERDR_CONFIG.vor-whisptastic.$(date +%Y%m%d%H%M%S)"
    cp -p -- "$HERDR_CONFIG" "$backup"
  fi
  cat >> "$HERDR_CONFIG" <<EOF

# Whisptastic: Ctrl+Alt+V opens dictation while Claude stays visible; other panes get the key unchanged.
[[keys.command]]
key = "ctrl+alt+v"
type = "shell"
command = "$HERDR_CMD"
description = "Whisptastic"
EOF
  if "$HERDR_BIN" config check >/dev/null 2>&1; then
    "$HERDR_BIN" server reload-config >/dev/null 2>&1 || true
    ok "Herdr key added and config reloaded (backup: ${backup:-none, file was new})"
  else
    # Never leave a config behind that Herdr refuses to load: restore the previous state.
    if [[ -n $backup ]]; then cp -p -- "$backup" "$HERDR_CONFIG"; else rm -f -- "$HERDR_CONFIG"; fi
    todo "Herdr rejects the config with the Whisptastic key, previous state restored. Check: $HERDR_BIN config check"
  fi
else
  info "Herdr found. Optional: ./install.sh --herdr keeps Claude visible while dictating (adds Ctrl+Alt+V, with backup)"
fi
if command -v claude >/dev/null 2>&1 || [[ -x $HOME/.local/bin/claude ]]; then
  ok "Claude Code found: start it with claude-voice, dictate with Ctrl+G"
else ok "Claude Code not installed, skipped"; fi
if command -v codex >/dev/null 2>&1; then ok "Codex found: start it with codex-voice, dictate with Ctrl+G"
else ok "Codex not installed, skipped"; fi

step "7. Self test"
if [[ -f "$TARGET/test_voice.py" ]]; then
  if (cd "$TARGET" && /usr/bin/python3 -B -m unittest 2>&1 | tail -1 | grep -q '^OK'); then ok "unit tests pass"
  else todo "unit tests fail: cd $TARGET && /usr/bin/python3 -B -m unittest -v"; fi
fi

printf '\n'
if ((TODOS)); then printf '%d open items (see TODO above).\n' "$TODOS"; else printf 'Whisptastic is fully set up.\n'; fi
if ! ((CHECK)); then printf 'Next: /reload in Pi, restart OMP, start Claude with claude-voice and Codex with codex-voice.\n'; fi
if ((CHECK && TODOS)); then exit 1; fi  # --check: exit status 1 while items are open, for scripts
