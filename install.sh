#!/usr/bin/bash
# Whisptastic installer: sets up or verifies the local dictation tool on this machine (Fedora, KDE Wayland).
#
#   ./install.sh --check   only report what is missing or different, change nothing
#   ./install.sh           install / repair (idempotent: safe to run again)
#   ./install.sh --herdr   additionally bind Strg+Alt+V in Herdr, so Claude stays visible while dictating
#   ./install.sh --list-models          show the model catalog (models.json) and what is installed
#   ./install.sh --model <id> [...]     additionally download these catalog models (SHA256-checked)
#
# What it does: checks system packages, builds whisper.cpp v1.9.5 (CPU and, if possible, Vulkan),
# downloads the Parakeet model and verifies its SHA256 before first use, installs launchers, icon,
# start menu entry and the Pi/OMP extensions with this machine's paths, moves settings of the old name
# herdr-voice over, then runs the tests.
# It never overwrites ~/.claude/keybindings.json, the WezTerm config or WirePlumber settings; it
# prints what to merge by hand. No audio is recorded.
set -euo pipefail
umask 077

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET="$HOME/.local/share/whisptastic"
OLD_TARGET="$HOME/.local/share/herdr-voice"  # install folder before 1.7.0
WHISPER="$HOME/.local/src/whisper.cpp"
WHISPER_TAG=v1.9.5
CHECK=0
HERDR_BIND=0  # --herdr: add the Strg+Alt+V binding to ~/.config/herdr/config.toml (backup first)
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
    *) printf 'Unbekannte Option: %s (erlaubt: --check, --herdr, --list-models, --model <id>)\n' "$arg" >&2; exit 2 ;;
  esac
done
((expect_model)) && { printf -- '--model braucht eine ID, siehe --list-models\n' >&2; exit 2; }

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
' "$HERE") || { printf 'models.json ist ungültig, Abbruch.\n' >&2; exit 1; }
while read -r id file sha bytes default url; do
  MODEL_IDS+=("$id"); MODEL_FILE[$id]=$file; MODEL_URL[$id]=$url; MODEL_SHA[$id]=$sha; MODEL_BYTES[$id]=$bytes
  [[ $default == 1 ]] && REQUIRED_MODEL=$id
done <<< "$catalog"
[[ -n $REQUIRED_MODEL ]] || { printf 'models.json: kein Standardmodell\n' >&2; exit 1; }
for id in "${WANTED[@]}"; do
  [[ -n $id && -n ${MODEL_FILE[$id]:-} ]] || { printf 'Unbekanntes Modell: %s (siehe --list-models)\n' "$id" >&2; exit 2; }
done
if ((LIST_MODELS)); then
  for id in "${MODEL_IDS[@]}"; do
    state="nicht installiert"; [[ -f "$WHISPER/models/${MODEL_FILE[$id]}" ]] && state=installiert
    [[ $id == "$REQUIRED_MODEL" ]] && state="$state, Standard"
    printf '  %-18s %5d MB  %s\n' "$id" $((MODEL_BYTES[$id] / 1000000)) "$state"
  done
  printf '\nInstallieren: ./install.sh --model <id>\n'
  exit 0
fi

ok()   { printf '  ok    %s\n' "$*"; }
todo() { printf '  TODO  %s\n' "$*"; TODOS=$((TODOS + 1)); }
fail() { printf '  FEHLER %s\n' "$*" >&2; exit 1; }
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
    todo "$path fehlt oder weicht ab"
    rm -f -- "$tmp"
  else
    mkdir -p -- "$(dirname -- "$path")"
    install -m "$mode" -- "$tmp" "$path"
    rm -f -- "$tmp"
    ok "$path geschrieben"
  fi
}

step "1. Systempakete"
missing=()
for cmd in python3 bwrap pw-record pw-dump prlimit flock findmnt sha256sum curl git cmake g++; do
  command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
done
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk' 2>/dev/null \
  || missing+=("python3-gobject/gtk4")
if ((${#missing[@]})); then
  fail "Fehlt: ${missing[*]}
        Installieren: sudo dnf install python3-gobject gtk4 bubblewrap pipewire-utils util-linux curl git cmake gcc-c++"
fi
ok "Python/GTK 4, bubblewrap, PipeWire-Werkzeuge, Build-Werkzeuge"
if [[ -f /usr/lib64/libgtk4-layer-shell.so.0 ]]; then ok "gtk4-layer-shell (schwebende Ebene über dem Chat)"
else todo "Für die schwebende Ebene: sudo dnf install gtk4-layer-shell (ohne: normales Fenster)"; fi
VULKAN_DEPS=1
for pkg in vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers; do
  rpm -q "$pkg" >/dev/null 2>&1 || VULKAN_DEPS=0
done
if ((VULKAN_DEPS)); then ok "Vulkan-Build-Pakete"; else
  todo "Für Grafikkarte (optional): sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers"
fi

step "2. Programmdateien in $TARGET"
if [[ "$HERE" != "$TARGET" ]]; then
  for f in backend.py bridge.py i18n.py voice.py settings_window.py voice.css harness.mjs claude-editor codex-editor whisptastic.svg whisptastic-mark.svg icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json VERSION CHANGELOG.md; do
    mode=600; [[ $f == *-editor || $f == install.sh ]] && mode=700
    put "$mode" "$TARGET/$f" < "$HERE/$f"
  done
  for f in whisptastic claude-voice codex-voice; do put 700 "$TARGET/bin/$f" < "$HERE/bin/$f"; done
else
  ok "läuft bereits aus $TARGET"
fi
[[ -d "$TARGET" ]] && ! ((CHECK)) && chmod 700 "$TARGET"

step "3. whisper.cpp $WHISPER_TAG"
if [[ ! -d "$WHISPER/.git" ]]; then
  if ((CHECK)); then todo "whisper.cpp fehlt in $WHISPER"; else
    git clone --depth 1 --branch "$WHISPER_TAG" https://github.com/ggml-org/whisper.cpp.git "$WHISPER"
  fi
fi
if [[ -d "$WHISPER/.git" ]]; then
  tag=$(git -C "$WHISPER" describe --tags 2>/dev/null || echo unbekannt)
  [[ $tag == "$WHISPER_TAG" ]] && ok "Quelltext $tag" || todo "whisper.cpp steht auf $tag statt $WHISPER_TAG"
  if [[ -x "$WHISPER/build/bin/parakeet-cli" && -x "$WHISPER/build/bin/whisper-cli" ]]; then ok "CPU-Build"
  elif ((CHECK)); then todo "CPU-Build fehlt"
  else
    cmake -S "$WHISPER" -B "$WHISPER/build" -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$WHISPER/build" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    ok "CPU-Build erstellt"
  fi
  if [[ -f "$WHISPER/build-vulkan/bin/libggml-vulkan.so.0" ]]; then ok "Vulkan-Build (Grafikkarte)"
  elif ((CHECK || ! VULKAN_DEPS)); then todo "Vulkan-Build fehlt (ohne ihn rechnet Whisptastic auf dem Prozessor)"
  else
    cmake -S "$WHISPER" -B "$WHISPER/build-vulkan" -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$WHISPER/build-vulkan" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    ok "Vulkan-Build erstellt"
  fi
fi

step "4. Modelle (Download nur mit Prüfsumme)"
for id in "${MODEL_IDS[@]}"; do
  model=${MODEL_FILE[$id]}
  path="$WHISPER/models/$model"
  wanted=0
  [[ $id == "$REQUIRED_MODEL" ]] && wanted=1
  for w in "${WANTED[@]}"; do [[ $w == "$id" ]] && wanted=1; done
  if [[ -f "$path" ]]; then
    if [[ $(sha256sum -- "$path" | cut -d' ' -f1) == "${MODEL_SHA[$id]}" ]]; then ok "$id (SHA256 geprüft)"
    else fail "$id: Prüfsumme falsch. Datei nicht verwenden, löschen und neu laden: rm -f '$path'"; fi
  elif ((!wanted)); then
    ok "$id optional, nicht installiert (./install.sh --model $id)"
  elif ((CHECK)); then todo "$id fehlt"
  else
    # Untrusted download: own empty directory on the same file system (so the final mv is atomic), size and
    # SHA256 verified before the file appears under its real name.
    mkdir -p "$WHISPER/models"
    dir=$(mktemp -d "$WHISPER/models/.download.XXXXXX")
    if ! curl -sSL --fail --proto '=https' --proto-redir '=https' --max-filesize "${MODEL_BYTES[$id]}" \
         -o "$dir/$model" "${MODEL_URL[$id]}"; then
      rm -rf -- "$dir"; fail "$id: Download fehlgeschlagen."
    fi
    if [[ $(stat -c %s -- "$dir/$model") != "${MODEL_BYTES[$id]}" ]] \
       || [[ $(sha256sum -- "$dir/$model" | cut -d' ' -f1) != "${MODEL_SHA[$id]}" ]]; then
      rm -rf -- "$dir"; fail "$id: Größe oder Prüfsumme stimmt nicht, Download verworfen."
    fi
    chmod 444 -- "$dir/$model"; mv -- "$dir/$model" "$path"; rmdir -- "$dir"
    ok "$id geladen und geprüft"
  fi
done

step "5. Starter, Icon, Startmenü"
put 755 "$HOME/.local/bin/whisptastic" < "$HERE/bin/whisptastic"
put 755 "$HOME/.local/bin/claude-voice" < "$HERE/bin/claude-voice"
put 755 "$HOME/.local/bin/codex-voice" < "$HERE/bin/codex-voice"
put 644 "$HOME/.local/share/icons/hicolor/scalable/apps/whisptastic.svg" < "$HERE/whisptastic.svg"
put 644 "$HOME/.local/share/applications/whisptastic.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Whisptastic
GenericName=Lokales Diktat
Comment=Lokales Diktat mit Parakeet, Audio bleibt auf dem Rechner
Exec=$HOME/.local/bin/whisptastic
Icon=whisptastic
Terminal=false
Categories=Utility;
StartupWMClass=whisptastic
EOF
# Icons of 1.4.0 that moved to icons/ under new names.
for old in "$TARGET/whisptastic-pill-symbolic.svg" "$TARGET/whisptastic-studio-symbolic.svg"; do
  [[ -f $old && ! -L $old ]] || continue
  if ((CHECK)); then todo "Altes Symbol $old (wird beim Installieren entfernt)"; else rm -f -- "$old"; ok "$old entfernt"; fi
done
# Entries of the earlier name VOX: removed only if they are exactly ours.
for old in "$HOME/.local/share/applications/herdr-voice.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/vox.svg"; do
  [[ -f $old && ! -L $old ]] || continue
  if [[ $old == *.desktop ]] && ! grep -qx "Exec=$HOME/.local/bin/herdr-voice" "$old"; then continue; fi
  if ((CHECK)); then todo "Alter VOX-Eintrag $old (wird beim Installieren entfernt)"; else rm -f -- "$old"; ok "$old entfernt"; fi
done
# Before 1.7.0 Whisptastic lived under the name herdr-voice. Settings move over once; old files are removed
# only if they are exactly ours (content check), the old folder only file by file and never if it is a git
# checkout, so nothing foreign is ever deleted.
retire() {  # retire <path> <reason>
  if ((CHECK)); then todo "$1 ($2, wird beim Installieren entfernt)"; else rm -f -- "$1"; ok "$1 entfernt ($2)"; fi
}
OLD_CONFIG="$HOME/.config/herdr-voice"
NEW_CONFIG="$HOME/.config/whisptastic"
if [[ -d $OLD_CONFIG && ! -L $OLD_CONFIG ]]; then
  if [[ -e $NEW_CONFIG || -L $NEW_CONFIG ]]; then todo "Alte Einstellungen $OLD_CONFIG neben $NEW_CONFIG: alten Ordner prüfen und löschen"
  elif ((CHECK)); then todo "Einstellungen $OLD_CONFIG werden nach $NEW_CONFIG verschoben"
  else mv -- "$OLD_CONFIG" "$NEW_CONFIG"; ok "Einstellungen nach $NEW_CONFIG übernommen"; fi
fi
old="$HOME/.local/bin/herdr-voice"
[[ -f $old && ! -L $old ]] && grep -qs '.local/share/herdr-voice/voice.py' "$old" && retire "$old" "alter Starter"
for old in "$HOME/.pi/agent/extensions/herdr-voice.ts" "$HOME/.omp/agent/extensions/herdr-voice.ts"; do
  [[ -f $old && ! -L $old ]] && grep -qs 'registerVoice' "$old" && grep -qs "$OLD_TARGET/harness.mjs" "$old" \
    && retire "$old" "alte Erweiterung, sonst gäbe es /voice doppelt"
done
if [[ -d $OLD_TARGET && ! -L $OLD_TARGET && $(realpath -- "$OLD_TARGET") != "$HERE" && ! -e $OLD_TARGET/.git ]]; then
  for f in backend.py i18n.py voice.py settings_window.py voice.css harness.mjs claude-editor whisptastic.svg \
           whisptastic-mark.svg icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py \
           README.md README.de.md MODELLE.md MODELS.md LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json \
           VERSION CHANGELOG.md bin/herdr-voice bin/claude-voice; do
    [[ -f $OLD_TARGET/$f && ! -L $OLD_TARGET/$f ]] && retire "$OLD_TARGET/$f" "alter Programmordner"
  done
  if ! ((CHECK)); then
    rm -rf -- "$OLD_TARGET/__pycache__"
    rmdir -- "$OLD_TARGET/icons" "$OLD_TARGET/bin" "$OLD_TARGET" 2>/dev/null || true
    [[ -d $OLD_TARGET ]] && todo "$OLD_TARGET enthält noch fremde Dateien, bitte selbst prüfen"
  fi
fi
if ! ((CHECK)); then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
fi

step "6. Harness-Anbindungen"
if [[ -d "$HOME/.pi/agent" ]]; then
  put 644 "$HOME/.pi/agent/extensions/whisptastic.ts" <<EOF
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@earendil-works/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (pi: ExtensionAPI) {
  registerVoice(pi, "Pi", matchesKey, truncateToWidth);
}
EOF
else ok "Pi nicht installiert, übersprungen"; fi
if [[ -d "$HOME/.omp/agent" ]]; then
  put 644 "$HOME/.omp/agent/extensions/whisptastic.ts" <<EOF
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@oh-my-pi/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (omp: ExtensionAPI) {
  registerVoice(omp, "OMP", matchesKey, truncateToWidth, "voice-local");
}
EOF
else ok "OMP nicht installiert, übersprungen"; fi
HERDR_CONFIG="$HOME/.config/herdr/config.toml"
HERDR_BIN=$(command -v herdr 2>/dev/null || true)
[[ -z $HERDR_BIN && -x "$HOME/.local/bin/herdr" ]] && HERDR_BIN="$HOME/.local/bin/herdr"
if [[ -z $HERDR_BIN ]]; then
  ok "Herdr nicht installiert: Claude nutzt den klassischen Weg (Strg+G bzw. Strg+Alt+V über Claude)"
elif grep -qsxF "command = \"$TARGET/claude-editor --overlay\"" "$HERDR_CONFIG"; then
  ok "Herdr-Taste Strg+Alt+V (Claude bleibt sichtbar)"
elif grep -qsxF "command = \"$OLD_TARGET/claude-editor --overlay\"" "$HERDR_CONFIG"; then
  if ((CHECK)); then todo "Herdr-Taste zeigt noch auf $OLD_TARGET (wird beim Installieren umgestellt)"; else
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
' "$HERDR_CONFIG" "command = \"$OLD_TARGET/claude-editor --overlay\"" "command = \"$TARGET/claude-editor --overlay\""
    if grep -qsxF "command = \"$TARGET/claude-editor --overlay\"" "$HERDR_CONFIG" && "$HERDR_BIN" config check >/dev/null 2>&1; then
      "$HERDR_BIN" server reload-config >/dev/null 2>&1 || true
      ok "Herdr-Taste auf $TARGET umgestellt (Sicherung: $backup)"
    else
      cp -p -- "$backup" "$HERDR_CONFIG"
      todo "Herdr lehnt die umgestellte Konfiguration ab, alter Stand wiederhergestellt. Prüfen: $HERDR_BIN config check"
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

# Whisptastic: Strg+Alt+V opens dictation while Claude stays visible; other panes get the key unchanged.
[[keys.command]]
key = "ctrl+alt+v"
type = "shell"
command = "$TARGET/claude-editor --overlay"
description = "Whisptastic"
EOF
  if "$HERDR_BIN" config check >/dev/null 2>&1; then
    "$HERDR_BIN" server reload-config >/dev/null 2>&1 || true
    ok "Herdr-Taste eingetragen und Konfiguration neu geladen (Sicherung: ${backup:-keine, Datei war neu})"
  else
    # Never leave a config behind that Herdr refuses to load: restore the previous state.
    if [[ -n $backup ]]; then cp -p -- "$backup" "$HERDR_CONFIG"; else rm -f -- "$HERDR_CONFIG"; fi
    todo "Herdr lehnt die Konfiguration mit der Whisptastic-Taste ab, alter Stand wiederhergestellt. Prüfen: $HERDR_BIN config check"
  fi
else
  todo "Herdr: ./install.sh --herdr ausführen, damit Claude beim Diktat sichtbar bleibt (trägt Strg+Alt+V ein, mit Sicherung)"
fi
if grep -qs '"ctrl+alt+v": "chat:externalEditor"' "$HOME/.claude/keybindings.json"; then ok "Claude-Tastenbelegung"
else todo "Claude: in ~/.claude/keybindings.json im Kontext \"Chat\" ergänzen: \"ctrl+alt+v\": \"chat:externalEditor\" (README, Abschnitt Installation)"; fi
if grep -qs "118;7u" "$HOME/.config/wezterm/wezterm.lua" "$HOME/.wezterm.lua"; then ok "WezTerm-Tastenkombination"
else todo "WezTerm: Zeile aus README (Abschnitt Installation) in die keys-Liste übernehmen"; fi
if command -v codex >/dev/null 2>&1; then ok "Codex gefunden: mit codex-voice starten, Diktat mit Strg+G"
else ok "Codex nicht installiert, übersprungen"; fi

step "7. Selbsttest"
if [[ -f "$TARGET/test_voice.py" ]]; then
  if (cd "$TARGET" && /usr/bin/python3 -B -m unittest 2>&1 | tail -1 | grep -q '^OK'); then ok "Unit-Tests grün"
  else todo "Unit-Tests rot: cd $TARGET && /usr/bin/python3 -B -m unittest -v"; fi
fi

printf '\n'
if ((TODOS)); then printf '%d offene Punkte (siehe TODO oben).\n' "$TODOS"; else printf 'Whisptastic ist vollständig eingerichtet.\n'; fi
if ! ((CHECK)); then printf 'Danach: Pi einmal /reload, OMP neu starten, Claude mit claude-voice und Codex mit codex-voice starten.\n'; fi
