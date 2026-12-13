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
  test_voice.py test_install.py LICENSE LICENSES/CC-BY-SA-4.0.txt THIRD_PARTY.md SECURITY.md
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

is_known_old_claude_editor() {
  local path=$1
  [[ -f $path && ! -L $path ]] || return 1
  manifest_matches "$path" && return 0
  grep -qE '(WHISPTASTIC_CLAUDE_TMP|HERDR_VOICE_CLAUDE_TMP|exec "'"$TARGET"'/(claude|agent)-editor")' "$path"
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
    desktop)   is_known_whisptastic_desktop "$path" && return 0 ;;
    pi_ext)    is_known_extension pi "$path" && return 0 ;;
    omp_ext)   is_known_extension omp "$path" && return 0 ;;
    old_ed)    is_known_old_claude_editor "$path" && return 0 ;;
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

# Fresh first install detection (before modifying anything).
FRESH_INSTALL=0
if [[ ! -e $TARGET && ! -L $TARGET && ! -e $ENGINE_CURRENT && ! -L $ENGINE_CURRENT \
      && ! -e $MODELS_DIR && ! -L $MODELS_DIR \
      && ! -e "$HOME/.local/bin/whisptastic" && ! -L "$HOME/.local/bin/whisptastic" ]]; then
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
# PATH. A claude-editor in the program folder becomes a two-line forwarder: Claude sessions started before the
# rename still call it as their $VISUAL until they are restarted.
for old in "$HOME/.local/bin/claude-voice" "$TARGET/bin/claude-voice"; do
  [[ -e $old || -L $old ]] || continue
  if [[ -f $old && ! -L $old ]] && { manifest_matches "$old" || is_known_launcher_hash claude-voice "$(file_sha256 "$old")"; }; then
    retire "$old" "old launcher, now whisptastic-agent claude"
  else
    info "kept $old (not recognized as a Whisptastic launcher; start Claude with whisptastic-agent claude)"
  fi
done
old="$TARGET/claude-editor"
if [[ -f $old && ! -L $old && $HERE != "$TARGET" ]] && is_known_old_claude_editor "$old"; then
  put old_ed 755 "$old" <<EOF
#!/bin/sh
exec "$TARGET/agent-editor" "\$@"
EOF
fi
for old in "$HOME/.pi/agent/extensions/herdr-voice.ts" "$HOME/.omp/agent/extensions/herdr-voice.ts"; do
  [[ -e $old || -L $old ]] || continue
  if is_known_extension old "$old"; then
    retire "$old" "old extension, /voice would exist twice"
  else
    info "kept $old (not recognized as a Whisptastic extension)"
  fi
done
if [[ -d $OLD_TARGET && ! -L $OLD_TARGET && $(realpath -- "$OLD_TARGET") != "$HERE" && ! -e $OLD_TARGET/.git ]]; then
  # Only migrate if OLD_TARGET itself is proven to be an old Whisptastic/herdr-voice install.
  if [[ -f "$OLD_TARGET/install.sh" && ! -L "$OLD_TARGET/install.sh" ]] && grep -qF 'Whisptastic' "$OLD_TARGET/install.sh"; then
    for f in backend.py i18n.py voice.py settings_window.py voice.css harness.mjs whisptastic.svg \
             whisptastic-mark.svg icons/whisptastic-mini-symbolic.svg icons/whisptastic-expand-symbolic.svg test_voice.py \
             README.md README.de.md MODELLE.md MODELS.md LICENSE THIRD_PARTY.md SECURITY.md install.sh models.json \
             VERSION CHANGELOG.md bin/herdr-voice bin/claude-voice; do
      [[ -f $OLD_TARGET/$f && ! -L $OLD_TARGET/$f ]] && retire "$OLD_TARGET/$f" "old program folder"
    done
    # Claude sessions started before 1.7.0 still call this editor (their $VISUAL). It stays as a two-line forwarder
    # to the new one, so Ctrl+G in those sessions still opens an editor until they are restarted.
    old="$OLD_TARGET/claude-editor"
    if [[ -f $old && ! -L $old ]] && is_known_old_claude_editor "$old"; then
      put old_ed 755 "$old" <<EOF
#!/bin/sh
exec "$TARGET/agent-editor" "\$@"
EOF
    fi
    if ! ((CHECK)); then
      rm -rf -- "$OLD_TARGET/__pycache__"
      rmdir -- "$OLD_TARGET/icons" "$OLD_TARGET/bin" 2>/dev/null || true
      left=$(find "$OLD_TARGET" -mindepth 1 -maxdepth 1 ! -name claude-editor -printf . 2>/dev/null)
      [[ -n $left ]] && todo "$OLD_TARGET still holds other files, please check it yourself"
    fi
  else
    info "kept $OLD_TARGET (not recognized as an old Whisptastic folder)"
  fi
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
