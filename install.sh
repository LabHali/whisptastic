#!/usr/bin/bash
# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
# Whisptastic installer: sets up or verifies the local dictation tool on this machine.
# Package hints for Fedora (dnf), Debian/Ubuntu (apt) and Arch (pacman), all checks look at files, not packages.
#
#   ./install.sh --check   only report what is missing or different, change nothing
#   ./install.sh           install / repair (idempotent: safe to run again)
#   ./install.sh --list-models          show the model catalog (models.json) and what is installed
#   ./install.sh --model <id> [...]     additionally download these catalog models (SHA256-checked)
#
# What it does: checks system packages and file ownership conflicts before modifying anything,
# builds whisper.cpp v1.9.5 in Whisptastic's own versioned engine directory (CPU and, if possible, Vulkan)
# and switches to it only after a successful build, downloads the Parakeet model and verifies its size and
# SHA256 before first use, installs program files, launchers, icon, start menu entry and Pi/OMP extensions
# (recording all managed files in a manifest), migrates proven old herdr-voice files, then runs the tests.
# Foreign files and symlinks are never deleted or overwritten. ~/.local/src/whisper.cpp is never modified.
set -euo pipefail
umask 077
case $HOME in
  *[\'\"\`\$\\]* | *$'\n'*)
    printf 'Your home folder path contains quotes, $, ` or \\. The desktop entry cannot hold it safely.\n' >&2
    exit 1 ;;
esac

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
TARGET="$HOME/.local/share/whisptastic"
MANIFEST="$TARGET/.install-manifest.sha256"
OLD_TARGET="$HOME/.local/share/herdr-voice"  # install folder before 1.7.0
ENGINE_ROOT="$TARGET/engine"
WHISPER_TAG=v1.9.5
WHISPER_COMMIT=d1be6fde11ac6e0407606b4e42fe72d34add8037  # tags can be moved, the commit cannot
ENGINE_NAME="whisper.cpp-$WHISPER_TAG-${WHISPER_COMMIT:0:12}"
WHISPER_DIR="$ENGINE_ROOT/$ENGINE_NAME"
ENGINE_CURRENT="$ENGINE_ROOT/current"
MODELS_DIR="$TARGET/models"
LEGACY_WHISPER="$HOME/.local/src/whisper.cpp"  # read-only legacy location, never modified or deleted

CHECK=0
LIST_MODELS=0
WANTED=()     # --model <id>: extra catalog models to download
expect_model=0
for arg in "$@"; do
  if ((expect_model)); then WANTED+=("$arg"); expect_model=0; continue; fi
  case $arg in
    --check) CHECK=1 ;;
    --herdr) printf 'Note: --herdr is no longer needed, Ctrl+Alt+V works in Herdr without a key binding.\n' ;;
    --list-models) LIST_MODELS=1 ;;
    --model) expect_model=1 ;;
    *) printf 'Unknown option: %s (allowed: --check, --list-models, --model <id>)\n' "$arg" >&2; exit 2 ;;
  esac
done
((expect_model)) && { printf -- '--model needs an id, see --list-models\n' >&2; exit 2; }

TMP_PATHS=()
cleanup_tmp() {
  local p
  for p in "${TMP_PATHS[@]+"${TMP_PATHS[@]}"}"; do
    [[ -n $p && -e $p ]] && rm -rf -- "$p"
  done
}
trap cleanup_tmp EXIT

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
    state="not installed"
    if [[ -f "$MODELS_DIR/${MODEL_FILE[$id]}" ]]; then state=installed
    elif [[ -f "$LEGACY_WHISPER/models/${MODEL_FILE[$id]}" ]]; then state="installed (legacy)"
    fi
    [[ $id == "$REQUIRED_MODEL" ]] && state="$state, default"
    printf '  %-18s %5d MB  %s\n' "$id" $((MODEL_BYTES[$id] / 1000000)) "$state"
  done
  printf '\nInstall: ./install.sh --model <id>\n'
  exit 0
fi

ok()        { printf '  ok    %s\n' "$*"; }
todo()      { printf '  TODO  %s\n' "$*"; TODOS=$((TODOS + 1)); }
conflict()  { printf '  CONFLICT  %s\n' "$*" >&2; CONFLICTS=$((CONFLICTS + 1)); }
fail_item() { printf '  FAIL  %s\n' "$*" >&2; FAILURES=$((FAILURES + 1)); }
fail()      { printf '  ERROR %s\n' "$*" >&2; exit 1; }
info()      { printf '  info  %s\n' "$*"; }
step()      { printf '\n== %s\n' "$*"; }
TODOS=0
CONFLICTS=0
FAILURES=0

PROGRAM_FILES=(
  backend.py bridge.py relay.py hotkey.py keytest.py dictionary.py i18n.py voice.py
  settings_window.py sound.py voice.css harness.mjs agent-editor codex-editor draft-editor
  whisptastic.svg whisptastic-mark.svg
  icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg
  sounds/bell-window-system.oga sounds/bell-window-system.oga.license
  sounds/dialog-error.oga sounds/dialog-error.oga.license
  sounds/dialog-error-serious.oga sounds/dialog-error-serious.oga.license
  test_voice.py test_install.py tests/fixtures/herdr-voice-v1.6.2.tar.gz
  tests/fixtures/v1.4.0/whisptastic-pill-symbolic.svg tests/fixtures/v1.4.0/whisptastic-studio-symbolic.svg
  tests/fixtures/v1.13.2/claude-editor
  LICENSE LICENSES/CC-BY-SA-4.0.txt THIRD_PARTY.md SECURITY.md
  install.sh models.json VERSION CHANGELOG.md
)
PROGRAM_BINS=(whisptastic whisptastic-agent codex-voice agent-voice opencode-voice aider-voice agy-voice pi-voice)
LAUNCHERS=(whisptastic whisptastic-agent codex-voice opencode-voice aider-voice agy-voice pi-voice)
ENGINE_CPU_FILES=(
  build/bin/parakeet-cli build/bin/whisper-cli
  build/bin/libparakeet.so.1 build/bin/libwhisper.so.1
  build/bin/libggml.so.0 build/bin/libggml-cpu.so.0 build/bin/libggml-base.so.0
)
ENGINE_VULKAN_FILES=(
  build-vulkan/bin/libggml-vulkan.so.0
  build-vulkan/bin/parakeet-cli build-vulkan/bin/whisper-cli
)

file_sha256() { sha256sum -- "$1" | cut -d' ' -f1; }
same_file() { [[ $(file_sha256 "$1") == "$(file_sha256 "$2")" ]]; }

declare -A MANIFEST_MAP=()
MANIFEST_DIRTY=0
if [[ -f $MANIFEST && ! -L $MANIFEST ]]; then
  while IFS= read -r line; do
    [[ $line =~ ^([0-9a-f]{64})[[:space:]][[:space:]](.+)$ ]] || continue
    MANIFEST_MAP[${BASH_REMATCH[2]}]=${BASH_REMATCH[1]}
  done < "$MANIFEST"
fi

manifest_matches() {
  local path=$1 sha
  [[ -f $path && ! -L $path ]] || return 1
  [[ -n ${MANIFEST_MAP[$path]:-} ]] || return 1
  sha=$(file_sha256 "$path")
  [[ $sha == "${MANIFEST_MAP[$path]}" ]]
}

record_manifest() {
  local path=$1 sha=$2
  if [[ ${MANIFEST_MAP[$path]:-} != "$sha" ]]; then
    MANIFEST_MAP[$path]=$sha
    MANIFEST_DIRTY=1
  fi
}

save_manifest() {
  ((CHECK)) && return 0
  ((MANIFEST_DIRTY)) || [[ ! -f $MANIFEST ]] || return 0
  [[ -d $TARGET && ! -L $TARGET ]] || return 0
  local tmp k
  tmp=$(mktemp "$TARGET/.install-manifest.tmp.XXXXXX")
  TMP_PATHS+=("$tmp")
  {
    for k in "${!MANIFEST_MAP[@]}"; do
      printf '%s  %s\n' "${MANIFEST_MAP[$k]}" "$k"
    done | LC_ALL=C sort -k2
  } > "$tmp"
  chmod 600 -- "$tmp"
  mv -f -- "$tmp" "$MANIFEST"
  MANIFEST_DIRTY=0
}

# Exact historical SHA256 hashes of files shipped by Whisptastic 1.0.0..1.14.2 (for safe pre-manifest upgrades).
is_known_svg_hash() {
  case $1 in
    e947f8676418e9c5a08bc3ef1657d75ae6063530eebf2516fc0c4948400aa2d4) return 0 ;;
    2cf3637e345d96d2811095ce45878d8d6b2c73a8ca00b4fed521d5f8056fd9a3) return 0 ;;
  esac
  return 1
}

is_known_launcher_hash() {
  local name=$1 sha=$2
  case $name:$sha in
    whisptastic:7de07526b31749d8ff9212651c73bafa3aa7942567e217dd0fcb0abb91561ea5) return 0 ;;
    whisptastic:7f2b4b635426e0d9164d7d0f3b033679dbcc16e19328a265f6ab9253d8689275) return 0 ;;
    whisptastic:c62f66a32f53e6b7fd5949e049fefbb0aa4870bab0ec81048a90d1b937e2e1ef) return 0 ;;
    whisptastic:2a270a77bf15ebdaeddb5ea85dd1872e7d7fc638cce5376b4756bd8979aee06a) return 0 ;;
    whisptastic:3b26d776b6d4dfb6983eb801ce81c0f830fe242c119827fa51cda14baa09d44c) return 0 ;;
    herdr-voice:0fa68eaf10418a10308a193d343bacb1aed0ef85e459a855fcf46955d2db4860) return 0 ;;
    claude-voice:3486bae953662933087c9f1bc33fea069dfdf26fe95ada4c0cd2da1ffbca7e05) return 0 ;;
    claude-voice:f5c88e463dc01ca680d4d27d3e79fdc1e79cbd6269bc00e7479ce19d760b42ad) return 0 ;;
    claude-voice:b4cf07c58cdde1d0f6554e40c842135ffa4ef01c4378f2fe4f6c8ece409c65c0) return 0 ;;
    claude-voice:8a1c13d799ee4865974f7a544f829411e9e7378f1e568cf80cbba2ce398f2c60) return 0 ;;
    claude-voice:122a9b3d140e830def3acfb19b344d9838f395088be200eb1fb70d22dbcf381e) return 0 ;;
    claude-voice:e6e75c466a1a4f4d9c805d8c48ab8e751880361dca67794c3ccc271b95fa7da5) return 0 ;;
    claude-voice:5ddc38311068a0b7611c2632ed24ddd1c6c9e5e84612de3adf039844cbe702b9) return 0 ;;
    claude-voice:1b1618db0d7866f5b64d7e4ecef03888d9975aaf1e0290bd8c406fa967dd4e18) return 0 ;;
    codex-voice:5932f927679644b31eb6e49c674df0c39bbbad4ad69efa6a2dcdb3407dfa349b) return 0 ;;
    codex-voice:8b1e75a09cde3eebc24cd540cbd69af05c7ffd98c2100b80a949c607020d5948) return 0 ;;
    codex-voice:506ca5f40c580471eb336874a33af05a4c2228e8ef1d4499b483db1f4314275b) return 0 ;;
    codex-voice:d3c601d18f97008dadd3c1b80f89c4d8dc828ea771ec1ab35eb734175e4b6aba) return 0 ;;
    codex-voice:dfa347fd2331780a92ea4a0a3ee1e9a490fcb496a07cd6992388e824d360c100) return 0 ;;
    agent-voice:8897d55df6819370e7f7cec6591b0d4174e8a3a1a1bfa423b9dad2e241877c75) return 0 ;;
    agent-voice:a34285d4406a17feabc62abd6f901b6ea0bd2343f50b8ad7d5596290c17efab0) return 0 ;;
    opencode-voice:ecb0cca18360f00e2d22ef2c4241856bc1bf9c7590c0ebd0458aa81493a4994d) return 0 ;;
    opencode-voice:d8816fee760a33855102f0398adb9d41660f2363e0911f66e7bc5aa71ee6ca95) return 0 ;;
    aider-voice:a3cf837a9705fb10b00b226b2b6879c5770b61e78513c7dd7320499528180256) return 0 ;;
    aider-voice:7670c407ac6ad5895a05437de845a6549d97eed6f80d1468aad87f4b44f8082f) return 0 ;;
  esac
  return 1
}

is_known_old_symbolic_icon() {
  local path=$1 sha
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  sha=$(file_sha256 "$path")
  case ${path##*/}:$sha in
    whisptastic-pill-symbolic.svg:f2f600597914abb4d5eef9c6124f33fac226bcddc3aa1e900b7945e50f086480) return 0 ;;
    whisptastic-studio-symbolic.svg:73682b17885f4c243e0f8417ff4bbd8c2c704393a1b3ba066d813a817eeb87f4) return 0 ;;
  esac
  return 1
}

DESKTOP_EXEC="$HOME/.local/bin/whisptastic"
DESKTOP_EXEC=${DESKTOP_EXEC//%/%%}  # % starts a field code in Exec
[[ $DESKTOP_EXEC == *[[:space:]]* ]] && DESKTOP_EXEC="\"$DESKTOP_EXEC\""

emit_desktop_entry() {
  cat <<EOF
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
}

emit_pre17_desktop_entry() {
  cat <<EOF
[Desktop Entry]
Type=Application
Name=Whisptastic
GenericName=Lokales Diktat
Comment=Lokales Diktat mit Parakeet, Audio bleibt auf dem Rechner
Exec=$HOME/.local/bin/herdr-voice
Icon=whisptastic
Terminal=false
Categories=Utility;
StartupWMClass=whisptastic
EOF
}

emit_pi_extension() {
  cat <<EOF
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@earendil-works/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (pi: ExtensionAPI) {
  registerVoice(pi, "Pi", matchesKey, truncateToWidth);
}
EOF
}

emit_omp_extension() {
  cat <<EOF
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { matchesKey, truncateToWidth } from "@oh-my-pi/pi-tui";
import { registerVoice } from "$TARGET/harness.mjs";

export default function (omp: ExtensionAPI) {
  registerVoice(omp, "OMP", matchesKey, truncateToWidth, "voice-local");
}
EOF
}

is_known_whisptastic_desktop() {
  local path=$1 line
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  grep -qxF '[Desktop Entry]' "$path" || return 1
  grep -qxF 'Name=Whisptastic' "$path" || return 1
  grep -qxF 'Icon=whisptastic' "$path" || return 1
  grep -qxF 'StartupWMClass=whisptastic' "$path" || return 1
  { grep -qxF "Exec=$DESKTOP_EXEC" "$path" || grep -qxF "Exec=$HOME/.local/bin/whisptastic" "$path"; } || return 1
  while IFS= read -r line; do
    [[ -z $line ]] && continue
    [[ $line =~ ^(\[Desktop\ Entry\]|(Type|Name|GenericName(\[de\])?|Comment(\[de\])?|Exec|Icon|Terminal|Categories|StartupWMClass)=) ]] || return 1
  done < "$path"
  return 0
}

# Exact desktop entry written by v1.0.0..v1.6.2 (before the herdr-voice -> whisptastic rename);
# byte-exact matching keeps any user-edited copy a conflict.
is_known_pre17_whisptastic_desktop() {
  local path=$1
  [[ -f $path && ! -L $path ]] || return 1
  [[ $(file_sha256 "$path") == "$(emit_pre17_desktop_entry | sha256sum | cut -d' ' -f1)" ]]
}

is_known_herdr_desktop() {
  local path=$1 line
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  grep -qxF '[Desktop Entry]' "$path" || return 1
  grep -qxF "Exec=$HOME/.local/bin/herdr-voice" "$path" || return 1
  grep -qxE '(Icon=(vox|whisptastic)|StartupWMClass=(herdr-voice|whisptastic))' "$path" || return 1
  grep -qxE '(Name=(VOX|Whisptastic|herdr-voice)|StartupWMClass=(herdr-voice|whisptastic))' "$path" || return 1
  while IFS= read -r line; do
    [[ -z $line ]] && continue
    [[ $line =~ ^(\[Desktop\ Entry\]|(Type|Name|GenericName(\[de\])?|Comment(\[de\])?|Exec|Icon|Terminal|Categories|StartupWMClass)=) ]] || return 1
  done < "$path"
  return 0
}

is_known_extension() {
  local kind=$1 path=$2 lines
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  lines=$(wc -l < "$path")
  ((lines <= 12)) || return 1
  grep -qF 'registerVoice' "$path" || return 1
  { grep -qF "$TARGET/harness.mjs" "$path" || grep -qF "$OLD_TARGET/harness.mjs" "$path"; } || return 1
  case $kind in
    pi)  grep -qF '@earendil-works/pi-coding-agent' "$path" && grep -qF 'registerVoice(pi,' "$path" ;;
    omp) grep -qF '@oh-my-pi/pi-coding-agent' "$path" && grep -qF 'registerVoice(omp,' "$path" ;;
    old) grep -qF "$OLD_TARGET/harness.mjs" "$path" ;;
    *)   return 1 ;;
  esac
}

emit_editor_forwarder() {
  cat <<EOF
#!/bin/sh
exec "$TARGET/agent-editor" "\$@"
EOF
}

# $TARGET/claude-editor is Whisptastic's own only by its manifest entry, by the exact SHA-256 of one of the nine
# versions 1.7.0..1.15.0 installed there byte for byte (git log -- claude-editor), or as the forwarder this
# installer writes. A pattern match on its content would also replace a copy the user changed.
is_known_old_claude_editor() {
  local path=$1 sha
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  sha=$(file_sha256 "$path")
  case $sha in
    83291071191c9eb8b9a077673d378d36d60358374554be1636cfe3493a1f6313) return 0 ;;
    3ba939c58bc395f2452ea16c5dfa5d7b599b0a67fd3101bc745732b1aad29dd0) return 0 ;;
    e0da928c52d207a638369656141a3ab97d3b3a5f6a3f26a7e7601871f677d51b) return 0 ;;
    bfb2ea6cb610d342b10bf964a270685e7115e3b97aec57c33b8eb897ac4a29cb) return 0 ;;
    863eb0cd9f3081216285e38fc00e29ce423186e40cf33d516869e406d56f9012) return 0 ;;
    2556b3d3202b1dac01ca723aab74e82ec603c46812a5cdad105b64e110b0b99e) return 0 ;;
    7ce11757f6d383ed0762d96cea40cae800252c784111e4a48e475437673a5967) return 0 ;;
    8c620c60821d50e885f23e32068b53c4bd37b41183a4b5fcc67407e34c49c162) return 0 ;;
    0529113d7da8ef1110c82f071c0d78e046a507b1c4e281f758e19cbe40ba91be) return 0 ;;
  esac
  [[ $sha == "$(emit_editor_forwarder | sha256sum | cut -d' ' -f1)" ]]
}

# Genuine pre-manifest Whisptastic install in $TARGET (1.0.0..1.14.2 before .install-manifest.sha256 existed).
PRE_MANIFEST_TARGET=0
BACKUP_DIR=
if [[ ! -e $MANIFEST && -d $TARGET && ! -L $TARGET \
      && -f "$TARGET/install.sh" && ! -L "$TARGET/install.sh" \
      && -f "$TARGET/VERSION" && ! -L "$TARGET/VERSION" ]] \
   && grep -qF '# Whisptastic installer' "$TARGET/install.sh" \
   && grep -qxE '[0-9]+\.[0-9]+\.[0-9]+' "$TARGET/VERSION"; then
  PRE_MANIFEST_TARGET=1
fi

is_owned_put_target() {
  local role=$1 path=$2
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  case $role in
    target)    ((PRE_MANIFEST_TARGET)) && return 0 ;;
    launcher)  is_known_launcher_hash "${path##*/}" "$(file_sha256 "$path")" && return 0 ;;
    icon)      is_known_svg_hash "$(file_sha256 "$path")" && return 0 ;;
    desktop)   { is_known_whisptastic_desktop "$path" || is_known_pre17_whisptastic_desktop "$path"; } && return 0 ;;
    pi_ext)    is_known_extension pi "$path" && return 0 ;;
    omp_ext)   is_known_extension omp "$path" && return 0 ;;
    old_ed)    is_known_old_claude_editor "$path" && return 0 ;;
    legacy_ed) is_known_pre17_file claude-editor "$path" && return 0 ;;
  esac
  return 1
}

# Read-only preflight check for one put target (content on stdin).
check_put_target() {
  local role=$1 path=$2 tmp
  tmp=$(mktemp)
  TMP_PATHS+=("$tmp")
  cat > "$tmp"
  if [[ -L $path ]]; then
    conflict "$path is a symlink; refusing to overwrite or follow it (inspect or remove it manually)"
    rm -f -- "$tmp"
    return 1
  fi
  if [[ -e $path && ! -f $path ]]; then
    conflict "$path exists and is not a regular file; refusing to overwrite it"
    rm -f -- "$tmp"
    return 1
  fi
  if [[ ! -e $path ]]; then
    rm -f -- "$tmp"
    return 0
  fi
  if same_file "$tmp" "$path"; then
    rm -f -- "$tmp"
    return 0
  fi
  if is_owned_put_target "$role" "$path"; then
    rm -f -- "$tmp"
    return 0
  fi
  conflict "$path already exists and does not match any known Whisptastic file or install manifest; left untouched. Move or back it up manually, then run ./install.sh again"
  rm -f -- "$tmp"
  return 1
}

# Write a file only if its content differs AND ownership is proven (defense in depth after preflight).
put() {  # put <role> <mode> <path>  (content on stdin)
  local role=$1 mode=$2 path=$3 tmp dir stage sha rel backup_dest
  tmp=$(mktemp)
  TMP_PATHS+=("$tmp")
  cat > "$tmp"
  if [[ -L $path ]]; then
    rm -f -- "$tmp"
    fail "$path is a symlink; refusing to overwrite it"
  fi
  if [[ -e $path && ! -f $path ]]; then
    rm -f -- "$tmp"
    fail "$path exists and is not a regular file; refusing to overwrite it"
  fi
  if [[ -f $path ]] && same_file "$tmp" "$path"; then
    sha=$(file_sha256 "$path")
    record_manifest "$path" "$sha"
    ok "$path"
    rm -f -- "$tmp"
    return 0
  fi
  if [[ -f $path ]] && ! is_owned_put_target "$role" "$path"; then
    rm -f -- "$tmp"
    fail "$path does not match any known Whisptastic file or install manifest; left untouched"
  fi
  if ((CHECK)); then
    todo "$path missing or different"
    rm -f -- "$tmp"
    return 0
  fi
  if [[ -f $path && $role == target && $PRE_MANIFEST_TARGET == 1 ]] && ! manifest_matches "$path"; then
    if [[ -z $BACKUP_DIR ]]; then
      BACKUP_DIR="$TARGET/.bak.$(date +%Y%m%d%H%M%S)"
      mkdir -p -- "$BACKUP_DIR"
    fi
    rel=${path#"$TARGET/"}
    backup_dest="$BACKUP_DIR/$rel"
    mkdir -p -- "$(dirname -- "$backup_dest")"
    cp -p -- "$path" "$backup_dest"
    info "Backed up pre-manifest $path to $backup_dest"
  fi
  dir=$(dirname -- "$path")
  mkdir -p -- "$dir"
  stage=$(mktemp "$dir/.whisptastic-put.XXXXXX")
  TMP_PATHS+=("$stage")
  cp -- "$tmp" "$stage"
  chmod "$mode" -- "$stage"
  mv -f -- "$stage" "$path"
  sha=$(file_sha256 "$path")
  record_manifest "$path" "$sha"
  rm -f -- "$tmp"
  ok "$path written"
}

write_engine_stamp() {
  local dir=$1 tmp f
  tmp=$(mktemp "$dir/.whisptastic-build.tmp.XXXXXX")
  TMP_PATHS+=("$tmp")
  {
    printf '# whisptastic-engine commit=%s\n' "$WHISPER_COMMIT"
    (
      cd "$dir"
      for f in "${ENGINE_CPU_FILES[@]}"; do
        sha256sum -- "$f"
      done
      if [[ -f build-vulkan/bin/libggml-vulkan.so.0 ]]; then
        for f in "${ENGINE_VULKAN_FILES[@]}"; do
          sha256sum -- "$f"
        done
      fi
    )
  } > "$tmp"
  chmod 600 -- "$tmp"
  mv -f -- "$tmp" "$dir/.whisptastic-build.sha256"
}

verify_engine_artifact() {
  local dir=$1 rel=$2 full real dir_real
  full="$dir/$rel"
  [[ -f $full ]] || return 1
  dir_real=$(realpath -e -- "$dir") || return 1
  real=$(realpath -e -- "$full") || return 1
  [[ $real == "$dir_real/"* ]] || return 1
  return 0
}

verify_engine_dir() {
  local dir=$1 commit status stamp f
  [[ -d $dir && ! -L $dir && -d "$dir/.git" ]] || return 1
  stamp="$dir/.whisptastic-build.sha256"
  [[ -f $stamp && ! -L $stamp ]] || return 1
  grep -qxF "# whisptastic-engine commit=$WHISPER_COMMIT" "$stamp" || return 1
  commit=$(git -C "$dir" rev-parse 'HEAD^{commit}' 2>/dev/null || echo unknown)
  [[ $commit == "$WHISPER_COMMIT" ]] || return 1
  status=$(git -C "$dir" status --porcelain -- ':!build' ':!build-vulkan' ':!.whisptastic-build.sha256' 2>/dev/null || echo dirty)
  [[ -z $status ]] || return 1
  for f in "${ENGINE_CPU_FILES[@]}"; do
    verify_engine_artifact "$dir" "$f" || return 1
    grep -qE "^[0-9a-f]{64}  $f\$" "$stamp" || return 1
  done
  (cd "$dir" && grep -v '^#' "$stamp" | sha256sum -c --status -) || return 1
  return 0
}

engine_has_verified_vulkan() {
  local dir=$1 stamp="$1/.whisptastic-build.sha256" f
  [[ -f $stamp ]] || return 1
  for f in "${ENGINE_VULKAN_FILES[@]}"; do
    verify_engine_artifact "$dir" "$f" || return 1
    grep -qE "^[0-9a-f]{64}  $f\$" "$stamp" || return 1
  done
  return 0
}

switch_engine_current() {
  local tmp_link
  mkdir -p -- "$ENGINE_ROOT"
  tmp_link="$ENGINE_ROOT/.current.tmp.$$"
  rm -f -- "$tmp_link"
  ln -s -- "$ENGINE_NAME" "$tmp_link"
  mv -Tf -- "$tmp_link" "$ENGINE_CURRENT"
}

# Prerequisites header before any work starts.
printf 'Whisptastic installer\n'
printf '  Requirements: x86_64 Linux (Wayland + PipeWire), git, system Python (/usr/bin/python3),\n'
printf '                C++ build tools, internet for first fetch (whisper.cpp %s compile step\n' "$WHISPER_TAG"
printf '                + ~%d MB default model).\n' $(((MODEL_BYTES[$REQUIRED_MODEL] + 500000) / 1000000))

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

step "1. System packages and environment"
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
# Runtime environment diagnostics before building (informational so headless/container installs still work).
if [[ -n ${WAYLAND_DISPLAY:-} ]]; then ok "Wayland session ($WAYLAND_DISPLAY)"
else info "No Wayland display in this shell (WAYLAND_DISPLAY is unset); Whisptastic and GTK self-tests need a Wayland session"; fi
if [[ -n ${XDG_RUNTIME_DIR:-} && -S ${XDG_RUNTIME_DIR}/pipewire-0 ]]; then ok "PipeWire socket available"
else info "PipeWire socket not detected in XDG_RUNTIME_DIR; recording needs a running PipeWire session"; fi
if bwrap --unshare-user --ro-bind / / /usr/bin/true >/dev/null 2>&1; then
  ok "bubblewrap user namespace sandbox works"
else
  info "bubblewrap unprivileged user namespaces failed here (check AppArmor/kernel.unprivileged_userns_clone before running Whisptastic)"
fi
ON_PATH=0
case ":${PATH:-}:" in
  *":$HOME/.local/bin:"*) ON_PATH=1 ;;
esac
if ((ON_PATH)); then ok "$HOME/.local/bin is on PATH"
else info "$HOME/.local/bin is not on PATH; add it or start directly with: $HOME/.local/bin/whisptastic"; fi

is_recognized_old_target() {
  [[ ! -L $HOME/.local && ! -L $HOME/.local/share && -d $OLD_TARGET && ! -L $OLD_TARGET \
     && $(realpath -- "$OLD_TARGET") != "$HERE" && ! -e $OLD_TARGET/.git && ! -L $OLD_TARGET/.git ]] || return 1
  { [[ -f $OLD_TARGET/install.sh && ! -L $OLD_TARGET/install.sh ]] && grep -qF 'Whisptastic' "$OLD_TARGET/install.sh"; } \
    || manifest_matches "$OLD_TARGET/claude-editor"
}

# Fresh first install detection (before modifying anything).
FRESH_INSTALL=0
if [[ ! -e $TARGET && ! -L $TARGET && ! -e $ENGINE_CURRENT && ! -L $ENGINE_CURRENT \
      && ! -e $MODELS_DIR && ! -L $MODELS_DIR \
      && ! -e "$HOME/.local/bin/whisptastic" && ! -L "$HOME/.local/bin/whisptastic" ]] \
   && ! is_recognized_old_target; then
  FRESH_INSTALL=1
fi

step "2. Preflight target and conflict check"
if [[ -L $TARGET || ( -e $TARGET && ! -d $TARGET ) ]]; then
  conflict "$TARGET is a symlink or not a directory; refusing to install into it"
fi
if [[ -L $ENGINE_ROOT || ( -e $ENGINE_ROOT && ! -d $ENGINE_ROOT ) ]]; then
  conflict "$ENGINE_ROOT is a symlink or not a directory; refusing to build into it"
fi
if [[ -L $MODELS_DIR || ( -e $MODELS_DIR && ! -d $MODELS_DIR ) ]]; then
  conflict "$MODELS_DIR is a symlink or not a directory; refusing to store models there"
fi
if [[ -e $WHISPER_DIR || -L $WHISPER_DIR ]]; then
  if ! verify_engine_dir "$WHISPER_DIR"; then
    conflict "$WHISPER_DIR exists with unexpected or modified contents and was left untouched. Inspect or move it aside before rerunning ./install.sh"
  fi
fi
if [[ "$HERE" != "$TARGET" ]]; then
  for f in "${PROGRAM_FILES[@]}"; do
    [[ -f "$HERE/$f" ]] || fail "Missing source file in $HERE: $f"
    check_put_target target "$TARGET/$f" < "$HERE/$f" || true
  done
  for f in "${PROGRAM_BINS[@]}"; do
    [[ -f "$HERE/bin/$f" ]] || fail "Missing source file in $HERE: bin/$f"
    check_put_target target "$TARGET/bin/$f" < "$HERE/bin/$f" || true
  done
fi
for f in "${LAUNCHERS[@]}"; do
  check_put_target launcher "$HOME/.local/bin/$f" < "$HERE/bin/$f" || true
done
check_put_target icon "$HOME/.local/share/icons/hicolor/scalable/apps/whisptastic.svg" < "$HERE/whisptastic.svg" || true
check_put_target desktop "$HOME/.local/share/applications/whisptastic.desktop" < <(emit_desktop_entry) || true
if [[ -d "$HOME/.pi/agent" ]]; then
  check_put_target pi_ext "$HOME/.pi/agent/extensions/whisptastic.ts" < <(emit_pi_extension) || true
fi
if [[ -d "$HOME/.omp/agent" ]]; then
  check_put_target omp_ext "$HOME/.omp/agent/extensions/whisptastic.ts" < <(emit_omp_extension) || true
fi
if ((CONFLICTS)); then
  if ! ((CHECK)); then
    fail "$CONFLICTS conflict(s) found (see CONFLICT above). Nothing was modified."
  fi
else
  ok "no target conflicts"
fi
if [[ -e $LEGACY_WHISPER ]]; then
  info "Existing $LEGACY_WHISPER will not be modified (Whisptastic uses $ENGINE_ROOT and $MODELS_DIR)"
fi

# In --check mode on a completely fresh account, summarize cleanly instead of listing dozens of uninstalled files.
if ((CHECK && FRESH_INSTALL)); then
  info "Whisptastic is not installed yet (fresh first install)."
  info "Running ./install.sh will install program files ($TARGET), build whisper.cpp $WHISPER_TAG ($ENGINE_ROOT), download $REQUIRED_MODEL (~$(((MODEL_BYTES[$REQUIRED_MODEL] + 500000) / 1000000)) MB), and add launchers in $HOME/.local/bin."
  if [[ -d "$HOME/.pi/agent" ]]; then info "Pi detected: ./install.sh will install its extension"; else
    info "Pi not found (~/.pi/agent missing); after starting Pi for the first time, run ./install.sh again, then /reload in Pi"; fi
  if [[ -d "$HOME/.omp/agent" ]]; then info "OMP detected: ./install.sh will install its extension"; else
    info "OMP not found (~/.omp/agent missing); after starting OMP for the first time, run ./install.sh again, then restart OMP"; fi
  printf '\n'
  if ((CONFLICTS)); then
    printf 'Fresh install blocked by %d conflict(s) (see CONFLICT above). Resolve them, then run ./install.sh.\n' "$CONFLICTS"
  else
    printf 'Not installed yet (fresh first install). System packages are ready; run ./install.sh to install.\n'
  fi
  exit 1
fi

step "3. whisper.cpp $WHISPER_TAG in $ENGINE_ROOT"
if verify_engine_dir "$WHISPER_DIR"; then
  ok "verified engine $WHISPER_TAG ($WHISPER_COMMIT) in $WHISPER_DIR"
  if [[ ! -L $ENGINE_CURRENT || $(readlink -- "$ENGINE_CURRENT") != "$ENGINE_NAME" ]]; then
    if ((CHECK)); then todo "engine current link does not point to $ENGINE_NAME"
    else switch_engine_current; ok "switched $ENGINE_CURRENT -> $ENGINE_NAME"; fi
  else
    ok "CPU build active ($ENGINE_CURRENT)"
  fi
  if engine_has_verified_vulkan "$WHISPER_DIR"; then
    ok "Vulkan build (GPU)"
  elif ((! VULKAN_DEPS)); then
    info "No Vulkan build, Whisptastic runs on the CPU"
  elif ((CHECK)); then
    todo "Vulkan build missing (dependencies are there)"
  else
    vstage="$WHISPER_DIR/.build-vulkan.tmp.$$"
    TMP_PATHS+=("$vstage")
    rm -rf -- "$vstage"
    cmake -S "$WHISPER_DIR" -B "$vstage" -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$vstage" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    for f in "${ENGINE_VULKAN_FILES[@]}"; do
      rel=${f#build-vulkan/}
      [[ -f "$vstage/$rel" ]] || fail "Vulkan build incomplete: missing $rel"
    done
    rm -rf -- "$WHISPER_DIR/build-vulkan"
    mv -- "$vstage" "$WHISPER_DIR/build-vulkan"
    write_engine_stamp "$WHISPER_DIR"
    ok "Vulkan build done"
  fi
elif ((CHECK)); then
  if ((! CONFLICTS)); then todo "whisper.cpp $WHISPER_TAG build missing in $WHISPER_DIR"; fi
else
  mkdir -p -- "$ENGINE_ROOT"
  rm -rf -- "$ENGINE_ROOT"/.staging-"$WHISPER_TAG".*  # interrupted earlier build attempts
  stage=$(mktemp -d "$ENGINE_ROOT/.staging-$WHISPER_TAG.XXXXXX")
  TMP_PATHS+=("$stage")
  git clone --depth 1 --branch "$WHISPER_TAG" https://github.com/ggml-org/whisper.cpp.git "$stage"
  tag=$(git -C "$stage" describe --tags 2>/dev/null || echo unknown)
  commit=$(git -C "$stage" rev-parse 'HEAD^{commit}' 2>/dev/null || echo unknown)
  if [[ $commit != "$WHISPER_COMMIT" ]]; then
    fail "whisper.cpp tag $WHISPER_TAG resolved to $tag ($commit), expected $WHISPER_COMMIT. Stopping before building."
  fi
  status=$(git -C "$stage" status --porcelain 2>/dev/null || echo dirty)
  [[ -z $status ]] || fail "Fresh whisper.cpp checkout is not clean. Stopping before building."
  ok "source $tag ($WHISPER_COMMIT)"
  cmake -S "$stage" -B "$stage/build" -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
  cmake --build "$stage/build" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
  for f in "${ENGINE_CPU_FILES[@]}"; do
    [[ -f "$stage/$f" ]] || fail "CPU build incomplete: missing $f"
  done
  ok "CPU build done"
  if ((VULKAN_DEPS)); then
    cmake -S "$stage" -B "$stage/build-vulkan" -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release -DWHISPER_BUILD_TESTS=OFF >/dev/null
    cmake --build "$stage/build-vulkan" --target whisper-cli parakeet-cli -j "$(nproc)" >/dev/null
    for f in "${ENGINE_VULKAN_FILES[@]}"; do
      [[ -f "$stage/$f" ]] || fail "Vulkan build incomplete: missing $f"
    done
    ok "Vulkan build done"
  else
    info "No Vulkan build, Whisptastic runs on the CPU"
  fi
  write_engine_stamp "$stage"
  verify_engine_dir "$stage" || fail "Engine build verification failed; previous installation left untouched."
  mv -- "$stage" "$WHISPER_DIR"
  switch_engine_current
  ok "switched $ENGINE_CURRENT -> $ENGINE_NAME"
fi

step "4. Models in $MODELS_DIR (download only with size and SHA256)"
for id in "${MODEL_IDS[@]}"; do
  model=${MODEL_FILE[$id]}
  path="$MODELS_DIR/$model"
  legacy_path="$LEGACY_WHISPER/models/$model"
  wanted=0
  [[ $id == "$REQUIRED_MODEL" ]] && wanted=1
  for w in "${WANTED[@]}"; do [[ $w == "$id" ]] && wanted=1; done
  if [[ -f "$path" && ! -L "$path" ]]; then
    if [[ $(stat -c %s -- "$path") == "${MODEL_BYTES[$id]}" ]] \
       && [[ $(sha256sum -- "$path" | cut -d' ' -f1) == "${MODEL_SHA[$id]}" ]]; then
      ok "$id (SHA256 verified)"
    else
      fail "$id: checksum or size wrong in $path. Do not use the file; inspect or remove it and rerun ./install.sh"
    fi
  elif [[ -L "$path" ]]; then
    fail "$path is a symlink; refusing to overwrite or use it"
  elif [[ -f "$legacy_path" && ! -L "$legacy_path" ]] \
       && [[ $(stat -c %s -- "$legacy_path") == "${MODEL_BYTES[$id]}" ]] \
       && [[ $(sha256sum -- "$legacy_path" | cut -d' ' -f1) == "${MODEL_SHA[$id]}" ]]; then
    if ((CHECK)); then
      if ((wanted)); then todo "$id missing in $MODELS_DIR (verified legacy copy in $LEGACY_WHISPER/models will be copied on install)"; else
        ok "$id optional (verified legacy copy available in $LEGACY_WHISPER/models)"; fi
    else
      mkdir -p -- "$MODELS_DIR"
      dir=$(mktemp -d "$MODELS_DIR/.download.XXXXXX")
      TMP_PATHS+=("$dir")
      cp -- "$legacy_path" "$dir/$model"
      if [[ $(stat -c %s -- "$dir/$model") != "${MODEL_BYTES[$id]}" ]] \
         || [[ $(sha256sum -- "$dir/$model" | cut -d' ' -f1) != "${MODEL_SHA[$id]}" ]]; then
        fail "$id: verification failed while copying from $legacy_path"
      fi
      chmod 444 -- "$dir/$model"
      mv -- "$dir/$model" "$path"
      rmdir -- "$dir"
      ok "$id imported from existing $LEGACY_WHISPER/models (SHA256 verified, original kept)"
    fi
  elif ((!wanted)); then
    ok "$id optional, not installed (./install.sh --model $id)"
  elif ((CHECK)); then
    todo "$id missing"
  else
    # Untrusted download: own empty directory on the same file system (so the final mv is atomic), size and
    # SHA256 verified before the file appears under its real name.
    mkdir -p -- "$MODELS_DIR"
    rm -rf -- "$MODELS_DIR"/.download.*  # partial downloads of an interrupted earlier run
    dir=$(mktemp -d "$MODELS_DIR/.download.XXXXXX")
    TMP_PATHS+=("$dir")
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

step "5. Program files in $TARGET"
if [[ "$HERE" != "$TARGET" ]]; then
  for f in "${PROGRAM_FILES[@]}"; do
    mode=600; [[ $f == *-editor || $f == install.sh ]] && mode=700
    put target "$mode" "$TARGET/$f" < "$HERE/$f"
  done
  for f in "${PROGRAM_BINS[@]}"; do put target 700 "$TARGET/bin/$f" < "$HERE/bin/$f"; done
else
  ok "already running from $TARGET"
fi
if ! ((CHECK)); then  # sounds/ and LICENSES/ are created by put with the umask
  for d in "$TARGET" "$TARGET/sounds" "$TARGET/LICENSES" "$TARGET/icons" "$TARGET/bin"; do
    [[ -d $d && ! -L $d ]] && chmod 700 -- "$d"
  done
fi

step "6. Launchers, icon, menu entry"
for f in "${LAUNCHERS[@]}"; do
  put launcher 755 "$HOME/.local/bin/$f" < "$HERE/bin/$f"
done
put icon 644 "$HOME/.local/share/icons/hicolor/scalable/apps/whisptastic.svg" < "$HERE/whisptastic.svg"
put desktop 644 "$HOME/.local/share/applications/whisptastic.desktop" < <(emit_desktop_entry)

# Icons of 1.4.0 that moved to icons/ under new names: removed only if proven Whisptastic's own.
for old in "$TARGET/whisptastic-pill-symbolic.svg" "$TARGET/whisptastic-studio-symbolic.svg"; do
  [[ -e $old || -L $old ]] || continue
  if ! is_known_old_symbolic_icon "$old"; then
    info "kept $old (not recognized as an old Whisptastic icon)"
    continue
  fi
  if ((CHECK)); then todo "Old icon $old (removed on install)"; else rm -f -- "$old"; ok "$old removed"; fi
done

# Entries of the earlier name VOX: removed only if proven to be Whisptastic's own.
old="$HOME/.local/share/applications/herdr-voice.desktop"
if [[ -e $old || -L $old ]]; then
  if is_known_herdr_desktop "$old"; then
    if ((CHECK)); then todo "Old VOX entry $old (removed on install)"; else rm -f -- "$old"; ok "$old removed"; fi
  else
    info "kept $old (not recognized as a Whisptastic desktop entry)"
  fi
fi
old="$HOME/.local/share/icons/hicolor/scalable/apps/vox.svg"
if [[ -e $old || -L $old ]]; then
  if [[ -f $old && ! -L $old ]] && { manifest_matches "$old" || is_known_svg_hash "$(file_sha256 "$old")"; }; then
    if ((CHECK)); then todo "Old VOX icon $old (removed on install)"; else rm -f -- "$old"; ok "$old removed"; fi
  else
    info "kept $old (not recognized as a Whisptastic icon)"
  fi
fi

# Hashes are tied to both path and bytes from tagged releases before 1.7.0.
is_known_pre17_file() {
  local rel=$1 path=$2
  [[ -f $path && ! -L $path ]] || return 1
  case "$rel:$(file_sha256 "$path")" in
    CHANGELOG.md:0d78ffd5e3b7866d86d0f91b5e84fd08f2634bc8be3a48d0e1b9b9993db5d0a9) return 0 ;;
    CHANGELOG.md:486fca899358640e51dce09ae7a27a85572d4e4a2068379cc08aec471770458c) return 0 ;;
    CHANGELOG.md:7db2db416175a0c9fe89353c695e3ad56402fb5c8e5de05b0e9f1c786d02f6af) return 0 ;;
    CHANGELOG.md:a1801b1cac1cac386647f1280f9923f25e003757af26fa698a157e16bf690a3b) return 0 ;;
    CHANGELOG.md:bb6bb9480a0cd7568e80c5762f580a56766a1d195738dbb1f8526bf144161a5b) return 0 ;;
    LICENSE:508e9dfff8c9ae173151add5be33d8aee1ba5d1742e4b2f4a5461c4bbc8fb3d7) return 0 ;;
    MODELLE.md:46695127e68f588a57987c963eb9fd6e3ce61126aae6db16860e383d3866c11b) return 0 ;;
    MODELLE.md:7c3d2cd9a827e4720e8c04dd658326e783c8bede844a80a2e22d63e3c40ec6dc) return 0 ;;
    MODELS.md:17b76e8134f51302c64bce561171037b866acad007fe8204c1bed58932634bd2) return 0 ;;
    README.de.md:ace073b13c19446f21ef872b4a9868a0a5723169483f749ccd44a1b60774ca38) return 0 ;;
    README.md:114d78268e79356be80301404d992023c0abca08fe0021eb6684da8ec2134a5a) return 0 ;;
    README.md:39d0ae5eb2cab10974643e8f576fe78cd401e60462e224e14324f064ecb45a22) return 0 ;;
    README.md:3fa6ef182825222261c359a74824684815dac504da81852ba8e3b1e27a63081a) return 0 ;;
    README.md:5ed4d78fd92457708f9763c15f5936d4f101fccd3504a2d0461ae3ca12d88f56) return 0 ;;
    README.md:725f832a1888962eade149e8283ec7846d867cbdc571a500ea9579ab25caa2cc) return 0 ;;
    README.md:9460230723f16a555d29b47be288cfbd9293452748851973f40fa58e2a23f5e3) return 0 ;;
    README.md:c77499c4822ad2327453786008b357265297302ef9d50253cd69fc94c2797827) return 0 ;;
    README.md:cec0f92f86674b131e3e7836b38e81d4a1dd4342b4d575f390022d85323350dc) return 0 ;;
    README.md:d2cf9ec39964b4e7368bf676b897bbb68af4664ebd617384ffe9e2376c4e0e4b) return 0 ;;
    SECURITY.md:3619a4e51e297649ddd0e26d7f11d7131d64293638da2e0285c3aaa198483043) return 0 ;;
    THIRD_PARTY.md:63e9f1eff084743a7687f9237e2118c17bd1f7f5aeaa91f02813e57293b1d0a7) return 0 ;;
    VERSION:10e2e117b01523891ca271a615ae36e9d5e52348fd7d642f66727602c1b8dcbe) return 0 ;;
    VERSION:1575e1af4a95f12f70b4ee6a6adce8160953d93ea17dc2611b90883ccc3ad3b8) return 0 ;;
    VERSION:1e5b51cde515396a9fa762909cf8ca6584ccc564b325d2eebeea76175fe95c4d) return 0 ;;
    VERSION:44e161e4495cac2cf7858043e9e6418e9579f0ddcfae826f9a372622968ce066) return 0 ;;
    VERSION:59854984853104df5c353e2f681a15fc7924742f9a2e468c29af248dce45ce03) return 0 ;;
    VERSION:6430a242e9486093ef6f71d9086d48f61ba102f0d2fb0f5b95334c6007a46db3) return 0 ;;
    VERSION:64d23f858ef51b0f996e4966d4e27c0371b437e2d2787890b1f7ad22d4ec5663) return 0 ;;
    VERSION:78b591400c56b7b67b8cb3b2b8a8e65e9093897f02ce0878e6b5405c68620fa7) return 0 ;;
    VERSION:a2d5e268fe70979caccd895156b3d33bd61a3cc7e660ab7a5b07066849b3e248) return 0 ;;
    VERSION:acb57a7135b2d7d6e665f67f056e21353023b93835f54def1ae523bf76f1bfb3) return 0 ;;
    VERSION:cb1d9a30bc4ab8a397f39b7d786bb82aca0b816077eefc35d7c822017d75f6a5) return 0 ;;
    VERSION:cc52f678848b814373757b460383bf61960e4943c203735adde0a350b3e50989) return 0 ;;
    backend.py:4068b8a9710117e8b093070e6aea613e3dddc80d242561a8da6c4c1184e76d10) return 0 ;;
    backend.py:6bc3e7ad1a8e047e5c54255ff9c91643f8b4d1c094b8bc4b114ae00261776812) return 0 ;;
    backend.py:9b4e0dcf559e37003047cf74e64e94806bb9b8439764c3fe14a0b8c3ad4b6a2d) return 0 ;;
    backend.py:f2c966e71a999bed8368c22f22ac5029fd9e8f05d3b7ee39f6ac4c7d2d217460) return 0 ;;
    bin/claude-voice:1b1618db0d7866f5b64d7e4ecef03888d9975aaf1e0290bd8c406fa967dd4e18) return 0 ;;
    bin/herdr-voice:0fa68eaf10418a10308a193d343bacb1aed0ef85e459a855fcf46955d2db4860) return 0 ;;
    claude-editor:30cc589256b56b998f54e1c9dbd20a6f94590973f5d82395c3516ed7d738395f) return 0 ;;
    claude-editor:e324d17a80ce39543befb2e2d0e1a494e277792009d4adab7ace529c41980e77) return 0 ;;
    harness.mjs:0cec36a6597bdb55fa2b781e66859f252cb3ab6854cb83e3c0bf692932b17c44) return 0 ;;
    i18n.py:0fd744ec9a3ef9027f2d94d4e04498ad01324e9156d64f22fa2fbe27b18cccf4) return 0 ;;
    i18n.py:455eb6454a9d1e8a77a9aaa2b811360bf4f66ff20f6621e5b723705cd76bce5f) return 0 ;;
    i18n.py:45703d44648450ba6b1430c20420f2bfdfb9eb777c1079675f2dbbb6004e0869) return 0 ;;
    i18n.py:5533977ace11c8e9197d10aaf8e556e45c3dfa5c3cd890702940e3375dace0f3) return 0 ;;
    i18n.py:91ee39c9a38760652d8c9b2f7db643046357700dc1c056733072f931783dc516) return 0 ;;
    i18n.py:ab0a4b3f38f5e9ad74b71fd4c053136d7cf22fb8a1fced6e9d4fa74c3e26412c) return 0 ;;
    i18n.py:dbd8c719ca52a286ed78749f1aef5305026edd50b567c6a3d48affe91ecd4d2e) return 0 ;;
    i18n.py:df145a8776fbee4230730ee9e0882c94f4d42f2f2cf9845362eb16fbf0832de6) return 0 ;;
    icons/whisptastic-expand-symbolic.svg:893bd80333b20653ad7de1caeee39490ed95160f33136287fa31b8e6e74b58df) return 0 ;;
    icons/whisptastic-mini-symbolic.svg:e9568724f1d4df04de91881379c1b4a79e9256805722284ca236cd4b423e4739) return 0 ;;
    install.sh:8009f3c7f56256605d66e519122390b1b3aebd694c320ff005a4ddf996661668) return 0 ;;
    install.sh:8959c8cb7d4ac8fa0922349d5039e91a9e71f9a8c823e940a6de812298a15d57) return 0 ;;
    install.sh:9e78803223a9995bcf9653a7827bac0801ba8fe1b5de92ae04d1d501da47eb6d) return 0 ;;
    install.sh:adae9eb1193740a08ec4ffdb169d2840b50cff5cc42c1b7bf86b062507ca3476) return 0 ;;
    install.sh:bcfed3ada1370920f1200eb86e95e4f69f26f25bbb90bb7238c6b61cba1e7a03) return 0 ;;
    install.sh:cb5ec2e50f3dd4b8ada2bc0ef7c25393a759d5327eb73c9f908bf4e90b183e9c) return 0 ;;
    install.sh:d5ce5db7467d60822818bcc2e40b5a46d6ad28d14c922c9401514c748d2ddb50) return 0 ;;
    models.json:3ee09066c36cba107442bc767b50d744bd101f04e0ac247077dc4bedb75993f2) return 0 ;;
    models.json:8462e6131871bbfd06674991f042d7d431d34ef725258c5190c0e3404c8c1fb7) return 0 ;;
    settings_window.py:022f4114ada9b132528944df80f5d1bb812f334d6d81bf6f375886b5e950c898) return 0 ;;
    settings_window.py:2ae849d7f8a86a7070b696cdab17941443957afe78f3c4538eca224c36f31fd3) return 0 ;;
    settings_window.py:59c27a36b08637a2269890ed6150bf53169ea500d9787cb706df8c639f809e59) return 0 ;;
    settings_window.py:d7cd7841ee052fb10dee9e690ac21c76395a579d36a6128a0ea76834826a1680) return 0 ;;
    voice.css:25a66726575a58488f1cebd913964e6cc44678f566d1eeb12fdf9af144fe62d2) return 0 ;;
    voice.css:43a816cc308c77920d62fb9520ca5d2ab85f682c18054a3dc0fa4ea87b1b71e6) return 0 ;;
    voice.css:552b21bd36fd1a0754242b35378d6759728f248d1f8ca2768de70dba98b443d9) return 0 ;;
    voice.css:645559d2bd1a14e497f5808ca8b5acb722f11fc4bde0d87a3bee28d3944715ae) return 0 ;;
    voice.css:e40304eb3f7ecb7b6a10074311760089c0b67eaebc5b02cb5dab4ac08e026f22) return 0 ;;
    voice.css:ef13f004500d65fea81e342e4a5ad66f8ffc64782c88482f48a74749dbe2ae0b) return 0 ;;
    voice.py:235cff0bf07b39f4b01e9893b56b67df6df9407e587cb95780de3891c4cacd57) return 0 ;;
    voice.py:2787c069f5cc9a21cf4c15b2fb79c71da52595a76914863ac0d9f22367658fcb) return 0 ;;
    voice.py:68182a7c557c6fa06dd39c53dee82d11a9d61c456c6255c83cf3b0c7d0d39426) return 0 ;;
    voice.py:790c6bde86cf0654280d0b40c584b36aec178a2f427aa9b7fdab78410fcfd1dd) return 0 ;;
    voice.py:8169cf8941987e520b520bcfb6e5cbae75a93f8def74e5765b21c2f0f43f5106) return 0 ;;
    voice.py:a90d6026711a8636e4207478eec6cc39c8a555a8a4ecd47502d0e97aa1b9d3bf) return 0 ;;
    voice.py:bc0c20bbf6cdffda34b5be73cdeac67ae8827be0c3c299ecae0982415d904f97) return 0 ;;
    voice.py:d20794c630cd908d2dab86ec1507005ff0aec3bb3442ec2449c0818a0f2666c3) return 0 ;;
    voice.py:f66b3e18aad77a36924522cc88a960d9452445d2d40f52981cc24ebe90327fa9) return 0 ;;
    whisptastic-pill-symbolic.svg:f2f600597914abb4d5eef9c6124f33fac226bcddc3aa1e900b7945e50f086480) return 0 ;;
    whisptastic-studio-symbolic.svg:73682b17885f4c243e0f8417ff4bbd8c2c704393a1b3ba066d813a817eeb87f4) return 0 ;;
    whisptastic-mark.svg:b59f1cfa2cc998dbd62f2a558b9b385a2bac39712c44df659dd67f591ca4a8b8) return 0 ;;
    whisptastic.svg:e947f8676418e9c5a08bc3ef1657d75ae6063530eebf2516fc0c4948400aa2d4) return 0 ;;
  esac
  return 1
}

# Before 1.7.0 Whisptastic lived under the name herdr-voice. Settings move over once; old files are removed
# only if their content is proven to be Whisptastic's own, the old folder only file by file and never if it
# is a git checkout, so nothing foreign is ever deleted.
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
if [[ -e $old || -L $old ]]; then
  if [[ -f $old && ! -L $old ]] && { manifest_matches "$old" || is_known_launcher_hash herdr-voice "$(file_sha256 "$old")"; }; then
    retire "$old" "old launcher"
  else
    info "kept $old (not recognized as a Whisptastic launcher)"
  fi
fi
# Before the rename the Claude launcher was called claude-voice and its editor adapter claude-editor. Both names
# contain Anthropic's product name and were replaced by whisptastic-agent claude and agent-editor. The old
# launchers are removed only if proven Whisptastic's own (install manifest or known hash), so nothing stale stays on
# PATH. A claude-editor in the program folder that is Whisptastic's own becomes a two-line forwarder: Claude
# sessions started before the rename still call it as their $VISUAL until they are restarted. A changed one stays.
for old in "$HOME/.local/bin/claude-voice" "$TARGET/bin/claude-voice"; do
  [[ -e $old || -L $old ]] || continue
  if [[ -f $old && ! -L $old ]] && { manifest_matches "$old" || is_known_launcher_hash claude-voice "$(file_sha256 "$old")"; }; then
    retire "$old" "old launcher, now whisptastic-agent claude"
  else
    info "kept $old (not recognized as a Whisptastic launcher; start Claude with whisptastic-agent claude)"
  fi
done
old="$TARGET/claude-editor"
if [[ $HERE != "$TARGET" && ( -e $old || -L $old ) ]]; then
  if is_known_old_claude_editor "$old"; then
    put old_ed 755 "$old" < <(emit_editor_forwarder)
  else
    info "kept $old (not recognized as a Whisptastic editor; whisptastic-agent claude uses agent-editor)"
  fi
fi
for old in "$HOME/.pi/agent/extensions/herdr-voice.ts" "$HOME/.omp/agent/extensions/herdr-voice.ts"; do
  [[ -e $old || -L $old ]] || continue
  if is_known_extension old "$old"; then
    retire "$old" "old extension, /voice would exist twice"
  else
    info "kept $old (not recognized as a Whisptastic extension)"
  fi
done
if [[ ! -L $HOME/.local && ! -L $HOME/.local/share && -d $OLD_TARGET && ! -L $OLD_TARGET \
      && $(realpath -- "$OLD_TARGET") != "$HERE" && ! -e $OLD_TARGET/.git && ! -L $OLD_TARGET/.git ]]; then
  # Only migrate if OLD_TARGET itself is proven to be an old Whisptastic/herdr-voice install.
  if is_recognized_old_target; then
    for f in backend.py i18n.py voice.py settings_window.py voice.css harness.mjs whisptastic.svg \
             whisptastic-mark.svg whisptastic-pill-symbolic.svg whisptastic-studio-symbolic.svg \
             icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py \
             README.md README.de.md MODELLE.md MODELS.md LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json \
             VERSION CHANGELOG.md bin/herdr-voice bin/claude-voice; do
      old="$OLD_TARGET/$f"
      if [[ $f == */* && -L $OLD_TARGET/${f%%/*} ]]; then
        info "kept $old (parent directory is a symlink)"
      elif [[ -e $old || -L $old ]]; then
        if is_known_pre17_file "$f" "$old"; then
          retire "$old" "old program folder"
        else
          info "kept $old (not a recognized original)"
        fi
      fi
    done
    # Claude sessions started before 1.7.0 still call this editor (their $VISUAL). It stays as a two-line forwarder
    # to the new one, so Ctrl+G in those sessions still opens an editor until they are restarted.
    old="$OLD_TARGET/claude-editor"
    if is_known_pre17_file claude-editor "$old"; then
      put legacy_ed 755 "$old" < <(emit_editor_forwarder)
    elif manifest_matches "$old"; then
      ok "$old (legacy editor forwarder)"
    elif [[ -e $old || -L $old ]]; then
      info "kept $old (not a recognized original editor)"
    fi
    if ! ((CHECK)); then
      [[ -L $OLD_TARGET/icons ]] || rmdir -- "$OLD_TARGET/icons" 2>/dev/null || true
      [[ -L $OLD_TARGET/bin ]] || rmdir -- "$OLD_TARGET/bin" 2>/dev/null || true
    fi
    left=0
    while IFS= read -r -d '' entry; do
      rel=${entry#"$OLD_TARGET/"}
      if [[ -d $entry && ! -L $entry ]]; then
        [[ $rel == bin || $rel == icons ]] || left=1
      elif [[ $rel == claude-editor ]] && manifest_matches "$entry"; then
        :
      elif ((CHECK)) && is_known_pre17_file "$rel" "$entry"; then
        :
      else
        left=1
      fi
    done < <(find -P "$OLD_TARGET" -mindepth 1 -print0 2>/dev/null)
    ((left)) && todo "$OLD_TARGET still holds other files, please check it yourself"
  else
    info "kept $OLD_TARGET (not recognized as an old Whisptastic folder)"
  fi
elif [[ -e $OLD_TARGET || -L $OLD_TARGET ]]; then
  info "kept $OLD_TARGET (linked, a checkout, or the current source folder)"
fi
if ! ((CHECK)); then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
fi

step "7. Agent integrations"
if [[ -d "$HOME/.pi/agent" ]]; then
  put pi_ext 644 "$HOME/.pi/agent/extensions/whisptastic.ts" < <(emit_pi_extension)
else
  info "Pi not installed (~/.pi/agent not found), skipped. If you install or start Pi later, run ./install.sh again, then /reload in Pi"
fi
if [[ -d "$HOME/.omp/agent" ]]; then
  put omp_ext 644 "$HOME/.omp/agent/extensions/whisptastic.ts" < <(emit_omp_extension)
else
  info "OMP not installed (~/.omp/agent not found), skipped. If you install or start OMP later, run ./install.sh again, then restart OMP"
fi
HERDR_CONFIG="$HOME/.config/herdr/config.toml"
# Before 1.10.0 Whisptastic added a Herdr key binding for Ctrl+Alt+V. The relay in whisptastic-agent and codex-voice now
# handles the key in every terminal, Herdr included, so the binding is removed (backup first, restored if Herdr
# rejects the result). Herdr ran it through a shell: paths with blanks or shell characters were single-quoted.
shell_path() {
  if [[ $1 == *[[:space:]\;\&\|\<\>\(\)\*\?\[\]\#\~\!\{\}]* ]]; then printf "'%s'" "$1"; else printf '%s' "$1"; fi
}
HERDR_CMDS=("command = \"$(shell_path "$TARGET/claude-editor") --overlay\""
            "command = \"$(shell_path "$OLD_TARGET/claude-editor") --overlay\"")
HERDR_BIN=$(command -v herdr 2>/dev/null || true)
[[ -z $HERDR_BIN && -x "$HOME/.local/bin/herdr" ]] && HERDR_BIN="$HOME/.local/bin/herdr"
if [[ -f $HERDR_CONFIG ]] && grep -qsxF -e "${HERDR_CMDS[0]}" -e "${HERDR_CMDS[1]}" "$HERDR_CONFIG"; then
  if ((CHECK)); then info "old Whisptastic key binding in Herdr is no longer needed (removed on install)"; else
    backup="$HERDR_CONFIG.before-whisptastic.$(date +%Y%m%d%H%M%S)"
    cp -p -- "$HERDR_CONFIG" "$backup"
    # Removes exactly the [[keys.command]] table holding one of these command lines, plus the comment line
    # Whisptastic wrote above it. Everything else stays byte for byte.
    /usr/bin/python3 -I -B -c '
import os, sys
path, *commands = sys.argv[1:]
path = os.path.realpath(path)  # a config.toml kept as a symlink (dotfile manager) stays a symlink
with open(path, encoding="utf-8") as f:
    lines = f.read().split("\n")
out, i = [], 0
while i < len(lines):
    if lines[i].strip() == "[[keys.command]]":
        j = i + 1
        while j < len(lines) and lines[j].strip() and not lines[j].lstrip().startswith("["):
            j += 1
        if any(line in commands for line in lines[i + 1:j]):
            while out and out[-1].startswith("# Whisptastic:"):
                out.pop()
            while out and not out[-1].strip() and (j >= len(lines) or not lines[j].strip()):
                out.pop()
            i = j
            continue
    out.append(lines[i])
    i += 1
tmp = f"{path}.whisptastic-tmp"
try:
    os.unlink(tmp)  # a leftover of a crashed run, or something planted: never written through
except FileNotFoundError:
    pass
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write("\n".join(out))
os.chmod(tmp, os.stat(path).st_mode & 0o7777)
os.replace(tmp, path)  # atomic: Herdr never sees a half-written config
' "$HERDR_CONFIG" "${HERDR_CMDS[@]}" || true
    if ! grep -qsxF -e "${HERDR_CMDS[0]}" -e "${HERDR_CMDS[1]}" "$HERDR_CONFIG" \
        && { [[ -z $HERDR_BIN ]] || "$HERDR_BIN" config check >/dev/null 2>&1; }; then
      # The running Herdr server is never touched: reloading it is the user's call.
      ok "old Whisptastic key binding removed from Herdr (backup: $backup)"
      info "Herdr uses it after 'herdr server reload-config' or its next start, then Ctrl+Alt+V goes to the relay"
    else
      cp -p -- "$backup" "$HERDR_CONFIG"
      todo "could not remove the old Whisptastic key binding from $HERDR_CONFIG, previous state restored"
    fi
  fi
fi
if [[ -x /usr/bin/notify-send ]]; then ok "notify-send (message when an agent did not take a text)"
else info "optional: notify-send (package libnotify, on Debian/Ubuntu libnotify-bin) shows a message when an agent did not take a text"; fi
if command -v claude >/dev/null 2>&1 || [[ -x $HOME/.local/bin/claude ]]; then
  ok "Claude Code found: start it with whisptastic-agent claude, dictate with Ctrl+Alt+V"
else info "Claude Code not installed, skipped"; fi
if command -v codex >/dev/null 2>&1; then ok "Codex found: start it with codex-voice, dictate with Ctrl+Alt+V"
else info "Codex not installed, skipped"; fi
if command -v opencode >/dev/null 2>&1; then ok "OpenCode found: start it with opencode-voice, dictate with Ctrl+Alt+V"
else info "OpenCode not installed, skipped"; fi
if command -v aider >/dev/null 2>&1; then ok "Aider found: start it with aider-voice, dictate with Ctrl+Alt+V"
else info "Aider not installed, skipped"; fi
if command -v agy >/dev/null 2>&1 || [[ -x $HOME/.local/bin/agy ]]; then
  ok "Antigravity CLI found: start it with agy-voice, dictate with Meta+Space or Ctrl+Alt+V"
else info "Antigravity CLI not installed, skipped"; fi
if command -v pi >/dev/null 2>&1 || [[ -x $HOME/bin/pi ]]; then
  ok "Pi found: use the extension or start it with pi-voice, dictate with Meta+Space or Ctrl+Alt+V"
else info "Pi not installed, skipped"; fi

save_manifest

step "8. Self test"
if [[ -f "$TARGET/test_voice.py" ]]; then
  # without the relay id of a whisptastic-agent session the installer may run in: no test can reach that session
  test_log=$(mktemp)
  TMP_PATHS+=("$test_log")
  set +e
  (cd "$TARGET" && env -u WHISPTASTIC_RELAY /usr/bin/python3 -B -m unittest) >"$test_log" 2>&1
  test_rc=$?
  set -e
  test_summary=$(tail -n 1 "$test_log" 2>/dev/null || true)
  if ((test_rc == 0)) && [[ $test_summary == OK* ]]; then
    ok "unit tests pass ($test_summary)"
  else
    fail_item "unit tests failed (exit $test_rc: ${test_summary:-no output})"
    tail -n 15 "$test_log" | sed 's/^/        /' >&2
    if [[ -z ${WAYLAND_DISPLAY:-} ]]; then
      info "WAYLAND_DISPLAY is unset; GTK UI tests require a Wayland session (or headless weston)"
    fi
    info "Retry after fixing: cd $TARGET && env -u WHISPTASTIC_RELAY /usr/bin/python3 -B -m unittest -v"
  fi
elif ((CHECK)); then
  todo "unit tests cannot run yet ($TARGET/test_voice.py missing)"
else
  fail_item "self test missing ($TARGET/test_voice.py not found)"
fi

printf '\n'
if ((FAILURES || CONFLICTS)); then
  printf 'Setup failed: %d failure(s), %d conflict(s)' "$FAILURES" "$CONFLICTS" >&2
  ((TODOS)) && printf ', %d open item(s)' "$TODOS" >&2
  printf '. See diagnosis above.\n' >&2
  exit 1
fi
if ((CHECK && TODOS)); then
  printf 'Incomplete or outdated installation: %d open items (see TODO above). Run ./install.sh to update or repair.\n' "$TODOS"
  exit 1
fi
if ((TODOS)); then
  printf '%d open items (see TODO above).\n' "$TODOS"
else
  printf 'Whisptastic is fully set up.\n'
fi
if ! ((CHECK)); then
  if ((ON_PATH)); then
    LAUNCHER_CMD="whisptastic"
    AGENT_CMDS="whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice or pi-voice"
  else
    LAUNCHER_CMD="$HOME/.local/bin/whisptastic"
    AGENT_CMDS="$HOME/.local/bin/whisptastic-agent claude (and codex-voice, opencode-voice, aider-voice, agy-voice, pi-voice in $HOME/.local/bin)"
  fi
  printf 'Next:\n'
  printf '  Standalone: start %s (or from the app menu), record, then click Copy.\n' "$LAUNCHER_CMD"
  printf '  Coding tools: /reload in Pi (or pi-voice), restart OMP, or start with %s.\n' "$AGENT_CMDS"
fi
