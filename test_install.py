# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automated data-safety and lifecycle tests for install.sh and backend path resolution.

Runs the real unmodified install.sh in isolated temporary HOME directories with
deterministic stub build/network tools in PATH so every safety check, manifest
check, legacy cleanup, atomic switch, and exit code runs through the real script.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest

import backend


REPO = Path(__file__).resolve().parent
WHISPER_COMMIT = 'd1be6fde11ac6e0407606b4e42fe72d34add8037'
OLD_CLAUDE_EDITOR = REPO / 'tests/fixtures/v1.13.2/claude-editor'

# Exact historical SVG shipped in Whisptastic 1.0.0..1.10.0 (git show v1.0.0:whisptastic.svg).
OLD_WHISPTASTIC_SVG = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!-- Whisptastic app icon: a sound wave that flows into a soft W (a whisper), droplet accent. -->\n'
    '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">\n'
    '  <defs>\n'
    '    <linearGradient id="band" gradientUnits="userSpaceOnUse" x1="34" y1="0" x2="214" y2="0">\n'
    '      <stop offset="0" stop-color="#bd93f9"/><stop offset="0.55" stop-color="#6f8dff"/><stop offset="1" stop-color="#00b4ff"/>\n'
    '    </linearGradient>\n'
    '    <linearGradient id="tile" x1="0" y1="0" x2="1" y2="1">\n'
    '      <stop offset="0" stop-color="#1f2430"/><stop offset="1" stop-color="#0c0f14"/>\n'
    '    </linearGradient>\n'
    '    <linearGradient id="edge" x1="0" y1="0" x2="1" y2="1">\n'
    '      <stop offset="0" stop-color="#bd93f9" stop-opacity="0.55"/><stop offset="1" stop-color="#00b4ff" stop-opacity="0.7"/>\n'
    '    </linearGradient>\n'
    '    <radialGradient id="glow" cx="0.5" cy="0.55" r="0.55">\n'
    '      <stop offset="0" stop-color="#00b4ff" stop-opacity="0.28"/><stop offset="1" stop-color="#00b4ff" stop-opacity="0"/>\n'
    '    </radialGradient>\n'
    '  </defs>\n'
    '  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#tile)"/>\n'
    '  <rect x="9" y="9" width="238" height="238" rx="55" fill="none" stroke="url(#edge)" stroke-width="2"/>\n'
    '  <circle cx="128" cy="140" r="104" fill="url(#glow)"/>\n'
    '  <path d="M30 130 l10 -12 l10 24 l11 -40 l11 52 l10 -24 C94 112 96 86 106 86 C116 86 118 176 131 176 C143 176 141 112 151 112 C161 112 159 176 173 176 C187 176 191 86 205 86"\n'
    '        fill="none" stroke="url(#band)" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>\n'
    '  <circle cx="215" cy="74" r="10" fill="#00d1c1"/>\n'
    '</svg>\n'
)


def _write_exec(path: Path, text: str):
    path.write_text(text, encoding='utf-8')
    path.chmod(0o755)


class InstallerSandbox:
    """Isolated HOME + copy of repo with small valid catalog + stubbed external build/download tools."""

    def __init__(self, test_passes=True):
        self.root = Path(tempfile.mkdtemp(prefix='whisptastic-insttest-'))
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.src = self.root / 'src'
        self.src.mkdir()
        self.fakebin = self.root / 'fakebin'
        self.fakebin.mkdir()
        self.runtime = self.root / 'runtime'
        self.runtime.mkdir(mode=0o700)

        self.default_model_bytes = b'WHISPTASTIC-TEST-PARAKEET-MODEL-PAYLOAD-0123456789abcdef\n'
        self.opt_model_bytes = b'WHISPTASTIC-TEST-WHISPER-MODEL-PAYLOAD-0123456789\n'
        self.default_model_sha = hashlib.sha256(self.default_model_bytes).hexdigest()
        self.opt_model_sha = hashlib.sha256(self.opt_model_bytes).hexdigest()

        self._populate_src(test_passes=test_passes)
        self._populate_fakebin()

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _populate_src(self, test_passes=True):
        # Copy all files install.sh installs from the real worktree.
        copy_files = [
            'backend.py', 'bridge.py', 'relay.py', 'hotkey.py', 'keytest.py',
            'dictionary.py', 'i18n.py', 'voice.py', 'settings_window.py', 'sound.py',
            'voice.css', 'harness.mjs', 'agent-editor', 'codex-editor', 'draft-editor',
            'whisptastic.svg', 'whisptastic-mark.svg',
            'icons/whisptastic-mini-symbolic.svg', 'icons/whisptastic-expand-symbolic.svg',
            'sounds/bell-window-system.oga', 'sounds/bell-window-system.oga.license',
            'sounds/dialog-error.oga', 'sounds/dialog-error.oga.license',
            'sounds/dialog-error-serious.oga', 'sounds/dialog-error-serious.oga.license',
            'LICENSE', 'LICENSES/CC-BY-SA-4.0.txt', 'THIRD_PARTY.md', 'SECURITY.md',
            'install.sh', 'VERSION', 'CHANGELOG.md',
            'tests/fixtures/herdr-voice-v1.6.2.tar.gz',
            'tests/fixtures/v1.4.0/whisptastic-pill-symbolic.svg',
            'tests/fixtures/v1.4.0/whisptastic-studio-symbolic.svg',
            'tests/fixtures/v1.13.2/claude-editor',
            'bin/whisptastic', 'bin/whisptastic-agent', 'bin/codex-voice',
            'bin/agent-voice', 'bin/opencode-voice', 'bin/aider-voice',
            'bin/agy-voice', 'bin/pi-voice',
        ]
        for rel in copy_files:
            dst = self.src / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / rel, dst)

        # Tiny valid catalog (passes backend.load_catalog(strict=True)).
        catalog = {
            'models': [
                {
                    'file': 'ggml-parakeet-tdt-0.6b-v3-q4_k.bin',
                    'id': 'parakeet-compact',
                    'engine': 'parakeet',
                    'name': 'Parakeet TDT 0.6B v3',
                    'variant': 'model.variant.compact',
                    'languages': 'model.lang.parakeet',
                    'wer': 9.6,
                    'speed': 'model.speed.compact',
                    'note': 'model.note.compact',
                    'bytes': len(self.default_model_bytes),
                    'sha256': self.default_model_sha,
                    'url': 'https://huggingface.co/ggml-org/parakeet-GGUF/resolve/main/ggml-parakeet-tdt-0.6b-v3-q4_k.bin',
                    'default': True,
                },
                {
                    'file': 'ggml-small.bin',
                    'id': 'whisper-small',
                    'engine': 'whisper',
                    'name': 'Whisper small',
                    'variant': 'model.variant.small',
                    'languages': 'model.lang.whisper',
                    'wer': 19.2,
                    'speed': 'model.speed.small',
                    'note': 'model.note.small',
                    'bytes': len(self.opt_model_bytes),
                    'sha256': self.opt_model_sha,
                    'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin',
                },
            ]
        }
        (self.src / 'models.json').write_text(json.dumps(catalog, indent=2), encoding='utf-8')

        # Lightweight self-test module so install.sh self-test runs fast and deterministically.
        test_body = (
            'import unittest\n'
            'class SmokeTests(unittest.TestCase):\n'
            f'    def test_smoke(self): self.assertTrue({bool(test_passes)})\n'
        )
        (self.src / 'test_voice.py').write_text(test_body, encoding='utf-8')
        if (REPO / 'test_install.py').is_file():
            # Keep a tiny placeholder if install.sh copies test_install.py too.
            (self.src / 'test_install.py').write_text(
                'import unittest\nclass PlaceholderTests(unittest.TestCase):\n    def test_ok(self): pass\n',
                encoding='utf-8',
            )

    def _populate_fakebin(self):
        # Fake git: simulates clone/describe/rev-parse/status cleanly without network.
        _write_exec(self.fakebin / 'git', f'''#!/usr/bin/bash
set -eu
if [[ ${{FAKE_GIT_FAIL:-0}} == 1 ]]; then
  echo "fatal: simulated git failure" >&2
  exit 128
fi
if [[ ${{1:-}} == clone ]]; then
  dest="${{@: -1}}"
  mkdir -p "$dest/.git"
  printf '%s\\n' "${{FAKE_GIT_COMMIT:-{WHISPER_COMMIT}}}" > "$dest/.git/FAKE_COMMIT"
  printf 'v1.9.5\\n' > "$dest/.git/FAKE_TAG"
  exit 0
fi
if [[ ${{1:-}} == -C ]]; then
  dir=$2
  shift 2
  case ${{1:-}} in
    describe)
      cat "$dir/.git/FAKE_TAG" 2>/dev/null || echo v1.9.5
      ;;
    rev-parse)
      cat "$dir/.git/FAKE_COMMIT" 2>/dev/null || echo "{WHISPER_COMMIT}"
      ;;
    status)
      if [[ ${{FAKE_GIT_DIRTY:-0}} == 1 ]]; then
        echo " M CMakeLists.txt"
      fi
      ;;
    *)
      exit 0 ;;
  esac
  exit 0
fi
exit 0
''')

        # Fake cmake: creates expected binaries & shared libs in -B <dir>/bin/.
        _write_exec(self.fakebin / 'cmake', '''#!/usr/bin/bash
set -eu
build_dir=
vulkan=0
is_build=0
args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
  case ${args[i]} in
    -B) build_dir=${args[i+1]} ;;
    --build) is_build=1; build_dir=${args[i+1]} ;;
    -DGGML_VULKAN=ON) vulkan=1 ;;
  esac
done
if ((vulkan)) && [[ ${FAKE_CMAKE_VULKAN_FAIL:-0} == 1 ]]; then
  echo "cmake: simulated vulkan configure failure" >&2
  exit 1
fi
if [[ ${FAKE_CMAKE_FAIL:-0} == 1 ]]; then
  echo "cmake: simulated build failure" >&2
  exit 1
fi
if ((! is_build)); then
  mkdir -p "$build_dir/bin"
  if ((vulkan)); then touch "$build_dir/.is-vulkan"; fi
  exit 0
fi
if [[ -f "$build_dir/.is-vulkan" && ${FAKE_CMAKE_VULKAN_FAIL:-0} == 1 ]]; then
  echo "cmake: simulated vulkan build failure" >&2
  exit 1
fi
mkdir -p "$build_dir/bin"
for bin in parakeet-cli whisper-cli; do
  printf '#!/bin/sh\\necho %s\\n' "$bin" > "$build_dir/bin/$bin"
  chmod 755 "$build_dir/bin/$bin"
done
for lib in libwhisper.so.1 libggml.so.0 libggml-cpu.so.0 libggml-base.so.0 libparakeet.so.1; do
  printf 'fake-elf-%s\\n' "$lib" > "$build_dir/bin/$lib.9.5"
  ln -sf "$lib.9.5" "$build_dir/bin/$lib"
done
if [[ -f "$build_dir/.is-vulkan" ]]; then
  printf 'fake-elf-vulkan\\n' > "$build_dir/bin/libggml-vulkan.so.0.26.0"
  ln -sf libggml-vulkan.so.0.26.0 "$build_dir/bin/libggml-vulkan.so.0"
fi
''')

        # Fake curl: writes deterministic payload matching our tiny test models.json.
        (self.fakebin / 'default.bin').write_bytes(self.default_model_bytes)
        (self.fakebin / 'opt.bin').write_bytes(self.opt_model_bytes)
        _write_exec(self.fakebin / 'curl', f'''#!/usr/bin/bash
set -eu
out=
url=
args=("$@")
for ((i=0; i<${{#args[@]}}; i++)); do
  if [[ ${{args[i]}} == -o ]]; then out=${{args[i+1]}}; fi
done
url="${{args[-1]}}"
mode=${{FAKE_CURL_MODE:-ok}}
if [[ $mode == fail ]]; then
  printf 'partial-data' > "$out"
  exit 22
fi
src="{self.fakebin}/default.bin"
[[ $url == *ggml-small.bin ]] && src="{self.fakebin}/opt.bin"
if [[ $mode == corrupt ]]; then
  cp -- "$src" "$out"
  printf 'X' | dd of="$out" bs=1 count=1 conv=notrunc 2>/dev/null
  exit 0
fi
if [[ $mode == truncate ]]; then
  head -c 5 "$src" > "$out"
  exit 0
fi
cp -- "$src" "$out"
''')

        # Fake bwrap: succeeds unless FAKE_BWRAP_FAIL=1.
        _write_exec(self.fakebin / 'bwrap', '''#!/usr/bin/bash
if [[ ${FAKE_BWRAP_FAIL:-0} == 1 ]]; then
  echo "bwrap: setting up uid map: Permission denied" >&2
  exit 1
fi
exit 0
''')

        # No-op tools needed for command -v checks.
        for tool in ('pw-record', 'pw-dump', 'prlimit', 'flock', 'findmnt', 'make', 'c++',
                     'gtk-update-icon-cache', 'kbuildsycoca6'):
            _write_exec(self.fakebin / tool, '#!/usr/bin/bash\nexit 0\n')

    def run_install(self, *args, extra_env=None, include_local_bin_in_path=True):
        path_parts = [str(self.fakebin), '/usr/bin', '/bin']
        if include_local_bin_in_path:
            path_parts.insert(1, str(self.home / '.local/bin'))
        env = {
            'HOME': str(self.home),
            'PATH': ':'.join(path_parts),
            'LANG': 'C.UTF-8',
            'XDG_RUNTIME_DIR': str(self.runtime),
            'WAYLAND_DISPLAY': 'wayland-test',
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ['/usr/bin/bash', str(self.src / 'install.sh'), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )


class InstallerLegacyDataSafetyTests(unittest.TestCase):
    """Legacy cleanup must never remove foreign files or symlinks."""

    def setUp(self):
        self.sb = InstallerSandbox()
        self.addCleanup(self.sb.cleanup)

    def _old_release(self):
        old = self.sb.home / '.local/share/herdr-voice'
        old.mkdir(parents=True)
        with tarfile.open(REPO / 'tests/fixtures/herdr-voice-v1.6.2.tar.gz', 'r:gz') as archive:
            archive.extractall(old, filter='data')
        return old

    def test_pre_17_release_preserves_custom_data_and_repeats_safely(self):
        old = self._old_release()
        voice = old / 'voice.py'
        voice.write_bytes(voice.read_bytes() + b'\n# local customization\n')
        foreign = old / 'private-notes.txt'
        foreign.write_bytes(b'Private notes\n')
        cache = old / '__pycache__'
        cache.mkdir()
        (cache / 'private.dat').write_bytes(b'Private cache\n')
        outside = self.sb.home / 'outside'
        outside.write_bytes(b'Outside data\n')
        link = old / 'icons/whisptastic-mini-symbolic.svg'
        link.unlink()
        link.symlink_to(outside)
        before = {p: p.read_bytes() for p in (voice, foreign, cache / 'private.dat', outside)}
        release_files = {p.relative_to(old): p.read_bytes() for p in old.rglob('*')
                         if p.is_file() and not p.is_symlink()}
        check = self.sb.run_install('--check')
        self.assertNotEqual(check.returncode, 0)
        self.assertIn('6. Launchers, icon, menu entry', check.stdout)
        self.assertIn(f'kept {voice}', check.stdout)
        self.assertIn(f'{old} still holds other files', check.stdout)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(release_files, {p.relative_to(old): p.read_bytes() for p in old.rglob('*')
                                         if p.is_file() and not p.is_symlink()})
        self.assertTrue(link.is_symlink())
        self.assertTrue((old / 'harness.mjs').is_file())
        for _ in range(2):
            res = self.sb.run_install()
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.assertTrue(link.is_symlink())
            self.assertIn(f'kept {voice}', res.stdout)
            self.assertIn(f'{old} still holds other files', res.stdout)
        for rel in release_files.keys() - {Path('voice.py'), Path('private-notes.txt'),
                                           Path('__pycache__/private.dat'), Path('claude-editor')}:
            self.assertFalse((old / rel).exists(), str(rel))
        editor = old / 'claude-editor'
        target_editor = self.sb.home / '.local/share/whisptastic/agent-editor'
        _write_exec(target_editor, '#!/bin/sh\nprintf "%s\\n" "$@"\n')
        forwarded = subprocess.run([str(editor), 'example argument'], capture_output=True, text=True, check=True)
        self.assertEqual(forwarded.stdout, 'example argument\n')

    def test_pre_17_modified_editor_is_preserved(self):
        old = self._old_release()
        editor = old / 'claude-editor'
        editor.write_bytes(editor.read_bytes() + b'\n# local editor customization\n')
        expected = editor.read_bytes()
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(editor.read_bytes(), expected)
        self.assertIn('kept ' + str(editor), res.stdout)

    def test_pre_17_check_does_not_report_recognized_files_as_leftovers(self):
        old = self._old_release()
        check = self.sb.run_install('--check')
        self.assertIn('6. Launchers, icon, menu entry', check.stdout)
        self.assertNotIn(f'{old} still holds other files', check.stdout)
        self.assertIn(f'{old / "voice.py"} (old program folder, removed on install)', check.stdout)

    def test_pre_17_modified_editor_alone_is_reported_on_repeat(self):
        old = self._old_release()
        editor = old / 'claude-editor'
        editor.write_bytes(editor.read_bytes() + b'\n# local edit\n')
        first = self.sb.run_install()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn(f'{old} still holds other files', first.stdout)
        second = self.sb.run_install()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn(f'kept {old} (not recognized', second.stdout)
        self.assertNotIn(f'{old} still holds other files', second.stdout)
        self.assertTrue(editor.read_bytes().endswith(b'\n# local edit\n'))

    def test_unrecognized_old_folder_keeps_check_clean(self):
        installed = self.sb.run_install()
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        old = self.sb.home / '.local/share/herdr-voice'
        old.mkdir(parents=True)
        for content in (None, b'#!/bin/sh\nexec "$HOME/.local/share/whisptastic/claude-editor" "$@"\n'):
            with self.subTest(forwarder=content is not None):
                if content is not None:
                    (old / 'claude-editor').write_bytes(content)
                check = self.sb.run_install('--check')
                self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
                self.assertIn(f'kept {old} (not recognized', check.stdout)
                self.assertNotIn(f'{old} still holds other files', check.stdout)
                if content is not None:
                    self.assertEqual((old / 'claude-editor').read_bytes(), content)

    def test_unrecognized_old_path_keeps_fresh_install_summary(self):
        old = self.sb.home / '.local/share/herdr-voice'
        old.parent.mkdir(parents=True)
        for kind in ('directory', 'file', 'symlink'):
            with self.subTest(kind=kind):
                if kind == 'directory':
                    old.mkdir()
                elif kind == 'file':
                    old.write_bytes(b'foreign data\n')
                else:
                    old.symlink_to(self.sb.home / 'outside')
                try:
                    check = self.sb.run_install('--check')
                    self.assertNotEqual(check.returncode, 0)
                    self.assertIn('fresh first install', check.stdout)
                finally:
                    if old.is_dir() and not old.is_symlink():
                        old.rmdir()
                    else:
                        old.unlink()

    def test_pre_17_original_symbolic_icons_retired(self):
        old = self._old_release()
        for name in ('whisptastic-pill-symbolic.svg', 'whisptastic-studio-symbolic.svg'):
            shutil.copyfile(REPO / 'tests/fixtures/v1.4.0' / name, old / name)
        result = self.sb.run_install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ('whisptastic-pill-symbolic.svg', 'whisptastic-studio-symbolic.svg'):
            self.assertFalse((old / name).exists())

    def test_fixtures_are_available_to_installed_self_tests(self):
        result = self.sb.run_install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        installed = self.sb.home / '.local/share/whisptastic/tests/fixtures'
        for rel in ('herdr-voice-v1.6.2.tar.gz', 'v1.4.0/whisptastic-pill-symbolic.svg',
                    'v1.4.0/whisptastic-studio-symbolic.svg', 'v1.13.2/claude-editor'):
            self.assertEqual((installed / rel).read_bytes(), (REPO / 'tests/fixtures' / rel).read_bytes())
        target = self.sb.home / '.local/share/whisptastic'
        shutil.copyfile(REPO / 'test_install.py', target / 'test_install.py')
        env = os.environ.copy()
        env.update(HOME=str(self.sb.home), XDG_RUNTIME_DIR=str(self.sb.runtime))
        nested = subprocess.run(['/usr/bin/python3', '-B', '-m', 'unittest',
                                 'test_install.InstallerLegacyDataSafetyTests.test_pre_17_modified_editor_is_preserved',
                                 'test_install.InstallerClaudeVoiceRenameTests.test_changed_old_editor_is_kept_with_a_note'],
                                cwd=target, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(nested.returncode, 0, nested.stdout + nested.stderr)

    def test_pre_17_release_does_not_follow_linked_subdirectories(self):
        old = self._old_release()
        external = self.sb.home / 'external-bin'
        (old / 'bin').rename(external)
        (old / 'bin').symlink_to(external, target_is_directory=True)
        files = {p.name: p.read_bytes() for p in external.iterdir()}
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((old / 'bin').is_symlink())
        self.assertEqual(files, {p.name: p.read_bytes() for p in external.iterdir()})
        self.assertIn('kept', res.stdout)

    def test_foreign_vox_svg_preserved(self):
        vox = self.sb.home / '.local/share/icons/hicolor/scalable/apps/vox.svg'
        vox.parent.mkdir(parents=True, exist_ok=True)
        vox.write_text('Fremddatei', encoding='utf-8')

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(vox.is_file(), 'foreign vox.svg was deleted!')
        self.assertEqual(vox.read_text(encoding='utf-8'), 'Fremddatei')

    def test_own_old_vox_svg_removed(self):
        vox = self.sb.home / '.local/share/icons/hicolor/scalable/apps/vox.svg'
        vox.parent.mkdir(parents=True, exist_ok=True)
        vox.write_text(OLD_WHISPTASTIC_SVG, encoding='utf-8')

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(vox.exists(), 'own old shipped vox.svg should be removed')

    def test_symlink_vox_svg_preserved_even_when_pointing_to_own_svg(self):
        real_file = self.sb.home / 'my-real-icon.svg'
        real_file.write_text(OLD_WHISPTASTIC_SVG, encoding='utf-8')
        vox = self.sb.home / '.local/share/icons/hicolor/scalable/apps/vox.svg'
        vox.parent.mkdir(parents=True, exist_ok=True)
        vox.symlink_to(real_file)

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(vox.is_symlink(), 'symlink vox.svg must never be deleted')
        self.assertTrue(real_file.is_file())
        self.assertEqual(real_file.read_text(encoding='utf-8'), OLD_WHISPTASTIC_SVG)

    def test_foreign_and_symlink_herdr_voice_desktop_preserved_own_removed(self):
        apps = self.sb.home / '.local/share/applications'
        apps.mkdir(parents=True, exist_ok=True)
        desk = apps / 'herdr-voice.desktop'
        foreign = f'[Desktop Entry]\nName=Other Tool\nExec={self.sb.home}/.local/bin/herdr-voice\nIcon=other\n'
        desk.write_text(foreign, encoding='utf-8')

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(desk.is_file(), 'foreign herdr-voice.desktop was deleted!')
        self.assertEqual(desk.read_text(encoding='utf-8'), foreign)

        # Now replace with genuine old VOX/herdr-voice desktop entry -> removed.
        own = (
            '[Desktop Entry]\nType=Application\nName=VOX\n'
            f'Exec={self.sb.home}/.local/bin/herdr-voice\nIcon=vox\nStartupWMClass=herdr-voice\n'
        )
        desk.write_text(own, encoding='utf-8')
        res2 = self.sb.run_install()
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        self.assertFalse(desk.exists(), 'own old herdr-voice.desktop should be removed')


OLD_CLAUDE_VOICE = (
    '#!/usr/bin/bash\n'
    '# Opt-in Claude launcher: uses Claude\'s own draft editor, not PTY key injection.\n'
    'set -eu\n'
    'umask 077\n'
    'runtime=${XDG_RUNTIME_DIR:?Lokales KDE-Runtime-Verzeichnis fehlt}\n'
    'if [[ ! -d "$runtime" || -L "$runtime" || ! -O "$runtime" || $(stat -c %a -- "$runtime") != 700 || $(findmnt -n -o FSTYPE --target "$runtime") != tmpfs ]]; then\n'
    '  printf \'Kein privates tmpfs-Runtime-Verzeichnis verfügbar.\\n\' >&2\n'
    '  exit 1\n'
    'fi\n'
    '# Remove draft folders left behind by a crashed session. Each folder holds a lock that Claude and all\n'
    '# its child processes inherit (fd 9); while any of them lives the lock is held and the folder stays.\n'
    '# Folders without a lock file (older versions) are never touched.\n'
    'for old in "$runtime"/whisptastic-claude.* "$runtime"/herdr-voice-claude.*; do  # herdr-voice: name before 1.7.0\n'
    '  [[ -d "$old" && ! -L "$old" && -O "$old" && -f "$old/.lock" && ! -L "$old/.lock" ]] || continue\n'
    '  flock -n "$old/.lock" rm -r -- "$old" || true  # only succeeds when no process holds the lock\n'
    'done\n'
    'work=$(mktemp -d -- "$runtime/whisptastic-claude.XXXXXXXX")\n'
    'trap \'rm -r -- "$work"\' EXIT\n'
    'exec 9>"$work/.lock"\n'
    'flock -n 9\n'
    'export TMPDIR="$work" WHISPTASTIC_CLAUDE_TMP="$work"\n'
    'export VISUAL="$HOME/.local/share/whisptastic/claude-editor" EDITOR="$HOME/.local/share/whisptastic/claude-editor"\n'
    '"$HOME/.local/bin/claude" "$@"\n'
)

OLD_PILL_SYMBOLIC_SVG = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!-- Whisptastic: switch to the compact pill. A solid capsule, recoloured by GTK (symbolic). -->\n'
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">\n'
    '  <rect fill="#000" x="1" y="4.5" width="14" height="7" rx="3.5"/>\n'
    '</svg>\n'
)


class InstallerPutDataSafetyTests(unittest.TestCase):
    """Every put target must protect foreign files and symlinks, upgrade own old files, and support repeat runs."""

    def setUp(self):
        self.sb = InstallerSandbox()
        self.addCleanup(self.sb.cleanup)

    def test_foreign_launcher_aborts_before_copying_anything(self):
        for name in ('whisptastic', 'whisptastic-agent', 'codex-voice', 'opencode-voice', 'aider-voice', 'agy-voice', 'pi-voice'):
            with self.subTest(launcher=name):
                sb = InstallerSandbox()
                self.addCleanup(sb.cleanup)
                launcher = sb.home / '.local/bin' / name
                launcher.parent.mkdir(parents=True, exist_ok=True)
                launcher.write_text('#!/bin/sh\necho my-foreign-tool\n', encoding='utf-8')

                res = sb.run_install()
                self.assertNotEqual(res.returncode, 0, f'foreign {name} must abort install')
                self.assertEqual(launcher.read_text(encoding='utf-8'), '#!/bin/sh\necho my-foreign-tool\n')
                self.assertFalse((sb.home / '.local/share/whisptastic/voice.py').exists(),
                                 'must not copy program files when preflight finds a conflict')

    def test_foreign_desktop_entry_and_icon_abort_without_overwriting(self):
        desk = self.sb.home / '.local/share/applications/whisptastic.desktop'
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text('[Desktop Entry]\nName=Foreign App\nExec=/usr/bin/true\n', encoding='utf-8')
        res = self.sb.run_install()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('Foreign App', desk.read_text(encoding='utf-8'))
        self.assertFalse((self.sb.home / '.local/share/whisptastic/voice.py').exists())

        desk.unlink()
        icon = self.sb.home / '.local/share/icons/hicolor/scalable/apps/whisptastic.svg'
        icon.parent.mkdir(parents=True, exist_ok=True)
        icon.write_text('<svg>foreign</svg>', encoding='utf-8')
        res2 = self.sb.run_install()
        self.assertNotEqual(res2.returncode, 0)
        self.assertEqual(icon.read_text(encoding='utf-8'), '<svg>foreign</svg>')

    def test_pre_17_whisptastic_desktop_upgrades_and_modified_copy_aborts(self):
        # v1.0.0..v1.6.2 wrote whisptastic.desktop with Exec=$HOME/.local/bin/herdr-voice;
        # the exact old entry must upgrade cleanly, while any modified copy stays a conflict.
        exact_old = (
            '[Desktop Entry]\n'
            'Type=Application\n'
            'Name=Whisptastic\n'
            'GenericName=Lokales Diktat\n'
            'Comment=Lokales Diktat mit Parakeet, Audio bleibt auf dem Rechner\n'
            f'Exec={self.sb.home}/.local/bin/herdr-voice\n'
            'Icon=whisptastic\n'
            'Terminal=false\n'
            'Categories=Utility;\n'
            'StartupWMClass=whisptastic\n'
        )
        desk = self.sb.home / '.local/share/applications/whisptastic.desktop'
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text(exact_old, encoding='utf-8')

        check = self.sb.run_install('--check')
        self.assertNotIn('CONFLICT', check.stdout + check.stderr, check.stdout + check.stderr)

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        updated = desk.read_text(encoding='utf-8')
        self.assertIn(f'Exec={self.sb.home}/.local/bin/whisptastic\n', updated)
        self.assertNotIn('herdr-voice', updated)

        # A modified copy that keeps the same Exec/Name/Icon/StartupWMClass must still conflict.
        sb2 = InstallerSandbox()
        self.addCleanup(sb2.cleanup)
        modified_old = (
            '[Desktop Entry]\n'
            'Type=Application\n'
            'Name=Whisptastic\n'
            'GenericName=Lokales Diktat\n'
            'Comment=My custom dictation launcher\n'
            f'Exec={sb2.home}/.local/bin/herdr-voice\n'
            'Icon=whisptastic\n'
            'Terminal=false\n'
            'Categories=Utility;\n'
            'StartupWMClass=whisptastic\n'
        )
        desk2 = sb2.home / '.local/share/applications/whisptastic.desktop'
        desk2.parent.mkdir(parents=True, exist_ok=True)
        desk2.write_text(modified_old, encoding='utf-8')

        res2 = sb2.run_install()
        self.assertNotEqual(res2.returncode, 0, 'modified pre-1.7 desktop entry must abort as a conflict')
        self.assertIn('CONFLICT', res2.stdout + res2.stderr)
        self.assertEqual(desk2.read_text(encoding='utf-8'), modified_old)
        self.assertFalse((sb2.home / '.local/share/whisptastic/voice.py').exists())

    def test_foreign_pi_and_omp_extensions_abort_without_overwriting(self):
        for folder in ('.pi/agent', '.omp/agent'):
            with self.subTest(folder=folder):
                sb = InstallerSandbox()
                self.addCleanup(sb.cleanup)
                ext = sb.home / folder / 'extensions/whisptastic.ts'
                ext.parent.mkdir(parents=True, exist_ok=True)
                ext.write_text('// my custom extension\nexport default function() {}\n', encoding='utf-8')
                res = sb.run_install()
                self.assertNotEqual(res.returncode, 0)
                self.assertIn('my custom extension', ext.read_text(encoding='utf-8'))
                self.assertFalse((sb.home / '.local/share/whisptastic/voice.py').exists())

    def test_symlinks_at_put_targets_abort_without_following(self):
        real_target = self.sb.home / 'my-dotfile'
        real_target.write_text('original-dotfile-content\n', encoding='utf-8')
        link = self.sb.home / '.local/bin/whisptastic-agent'
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(real_target)

        res = self.sb.run_install()
        self.assertNotEqual(res.returncode, 0)
        self.assertTrue(link.is_symlink())
        self.assertEqual(real_target.read_text(encoding='utf-8'), 'original-dotfile-content\n')

    def test_own_old_files_upgrade_cleanly_and_write_manifest(self):
        # Historical launchers (including later entries in the case table: opencode-voice, aider-voice).
        old_launcher = self.sb.home / '.local/bin/claude-voice'  # the historical file keeps its historical name
        old_launcher.parent.mkdir(parents=True, exist_ok=True)
        old_launcher.write_text(OLD_CLAUDE_VOICE, encoding='utf-8')
        launcher = self.sb.home / '.local/bin/whisptastic-agent'
        oc_launcher = self.sb.home / '.local/bin/opencode-voice'
        oc_launcher.write_text(
            '#!/usr/bin/bash\n'
            '# Opt-in OpenCode launcher with dictation (Ctrl+Alt+V), see agent-voice.\n'
            'exec "$HOME/.local/share/whisptastic/bin/agent-voice" opencode "$@"\n',
            encoding='utf-8',
        )
        aider_launcher = self.sb.home / '.local/bin/aider-voice'
        aider_launcher.write_text(
            '#!/usr/bin/bash\n'
            '# Opt-in Aider launcher with dictation (Ctrl+Alt+V), see agent-voice.\n'
            'exec "$HOME/.local/share/whisptastic/bin/agent-voice" aider "$@"\n',
            encoding='utf-8',
        )

        icon = self.sb.home / '.local/share/icons/hicolor/scalable/apps/whisptastic.svg'
        icon.parent.mkdir(parents=True, exist_ok=True)
        icon.write_text(OLD_WHISPTASTIC_SVG, encoding='utf-8')

        desk = self.sb.home / '.local/share/applications/whisptastic.desktop'
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text(
            '[Desktop Entry]\nType=Application\nName=Whisptastic\nGenericName=Lokales Diktat\n'
            'Comment=Lokales Diktat mit Parakeet, Audio bleibt auf dem Rechner\n'
            f'Exec={self.sb.home}/.local/bin/whisptastic\nIcon=whisptastic\n'
            'Terminal=false\nCategories=Utility;\nStartupWMClass=whisptastic\n',
            encoding='utf-8',
        )

        pi_ext = self.sb.home / '.pi/agent/extensions/whisptastic.ts'
        pi_ext.parent.mkdir(parents=True, exist_ok=True)
        pi_ext.write_text(
            'import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";\n'
            'import { matchesKey, truncateToWidth } from "@earendil-works/pi-tui";\n'
            f'import {{ registerVoice }} from "{self.sb.home}/.local/share/whisptastic/harness.mjs";\n\n'
            'export default function (pi: ExtensionAPI) {\n'
            '  registerVoice(pi, "Pi", matchesKey, truncateToWidth);\n'
            '}\n',
            encoding='utf-8',
        )

        target = self.sb.home / '.local/share/whisptastic'
        target.mkdir(parents=True, exist_ok=True)
        old_pill = target / 'whisptastic-pill-symbolic.svg'
        old_pill.write_text(OLD_PILL_SYMBOLIC_SVG, encoding='utf-8')
        # Pre-manifest target proof: old install.sh + VERSION + modified voice.py -> backed up!
        (target / 'install.sh').write_text('#!/usr/bin/bash\n# Whisptastic installer: old\n', encoding='utf-8')
        (target / 'VERSION').write_text('1.14.2\n', encoding='utf-8')
        (target / 'voice.py').write_text('# old pre-manifest voice.py\n', encoding='utf-8')

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(launcher.read_bytes(), (self.sb.src / 'bin/whisptastic-agent').read_bytes())
        self.assertEqual(icon.read_bytes(), (self.sb.src / 'whisptastic.svg').read_bytes())
        self.assertFalse(old_pill.exists(), 'own old 1.4.0 symbolic icon should be removed')
        manifest = target / '.install-manifest.sha256'
        self.assertTrue(manifest.is_file(), 'install manifest must be written')
        backups = list(target.glob('.bak.*'))
        self.assertTrue(backups, 'pre-manifest differing target files must be backed up with timestamped .bak')
        self.assertEqual((backups[0] / 'voice.py').read_text(encoding='utf-8'), '# old pre-manifest voice.py\n')

    def test_post_manifest_modified_file_aborts_and_preserves_edit(self):
        res1 = self.sb.run_install()
        self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)

        launcher = self.sb.home / '.local/bin/whisptastic-agent'
        launcher.write_text('#!/usr/bin/bash\n# user custom wrapper\n', encoding='utf-8')

        res2 = self.sb.run_install()
        self.assertNotEqual(res2.returncode, 0, 'post-manifest modified launcher must not be silently overwritten')
        self.assertIn('user custom wrapper', launcher.read_text(encoding='utf-8'))

    def test_repeat_run_is_idempotent_and_check_passes(self):
        res1 = self.sb.run_install()
        self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)

        launcher = self.sb.home / '.local/bin/whisptastic'
        stat1 = launcher.stat()

        res2 = self.sb.run_install()
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        stat2 = launcher.stat()
        self.assertEqual((stat1.st_ino, stat1.st_mtime_ns), (stat2.st_ino, stat2.st_mtime_ns),
                         'repeat run must not rewrite unchanged files')

        chk = self.sb.run_install('--check')
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)


class InstallerEngineAndDownloadTests(unittest.TestCase):
    """Shared ~/.local/src/whisper.cpp is never touched; engine builds into a versioned own dir with atomic switch."""

    def setUp(self):
        self.sb = InstallerSandbox()
        self.addCleanup(self.sb.cleanup)

    def test_shared_whisper_cpp_untouched_and_never_recommended_for_deletion(self):
        shared = self.sb.home / '.local/src/whisper.cpp'
        (shared / '.git').mkdir(parents=True)
        (shared / '.git/FAKE_COMMIT').write_text('0000000000000000000000000000000000000000\n', encoding='utf-8')
        (shared / 'user-notes.txt').write_text('keep my work\n', encoding='utf-8')
        (shared / 'models').mkdir()
        (shared / 'models/custom.bin').write_bytes(b'my-custom-model')

        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        combined = res.stdout + res.stderr
        self.assertNotIn('Delete that folder', combined)
        self.assertEqual((shared / 'user-notes.txt').read_text(encoding='utf-8'), 'keep my work\n')
        self.assertEqual((shared / 'models/custom.bin').read_bytes(), b'my-custom-model')

        current = self.sb.home / '.local/share/whisptastic/engine/current'
        self.assertTrue(current.is_symlink(), 'engine/current symlink must point to versioned build dir')
        self.assertTrue((current / 'build/bin/parakeet-cli').is_file())
        self.assertTrue((current / 'build/bin/whisper-cli').is_file())
        self.assertTrue((current / '.whisptastic-build.sha256').is_file())
        self.assertTrue((self.sb.home / '.local/share/whisptastic/models/ggml-parakeet-tdt-0.6b-v3-q4_k.bin').is_file())

    def test_legacy_verified_model_imported_without_network_or_deleting_legacy(self):
        legacy_model = self.sb.home / '.local/src/whisper.cpp/models/ggml-parakeet-tdt-0.6b-v3-q4_k.bin'
        legacy_model.parent.mkdir(parents=True, exist_ok=True)
        legacy_model.write_bytes(self.sb.default_model_bytes)

        res = self.sb.run_install(extra_env={'FAKE_CURL_MODE': 'fail'})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        own_model = self.sb.home / '.local/share/whisptastic/models/ggml-parakeet-tdt-0.6b-v3-q4_k.bin'
        self.assertTrue(own_model.is_file())
        self.assertEqual(own_model.read_bytes(), self.sb.default_model_bytes)
        self.assertTrue(legacy_model.is_file(), 'legacy model must not be deleted')

    def test_failed_build_preserves_previous_working_install(self):
        res1 = self.sb.run_install()
        self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)
        engine_root = self.sb.home / '.local/share/whisptastic/engine'
        old_dir = engine_root / 'whisper.cpp-v1.9.4-oldbuild'
        (old_dir / 'build/bin').mkdir(parents=True)
        (old_dir / 'build/bin/parakeet-cli').write_text('old-working-binary', encoding='utf-8')
        # Point current to old_dir and remove v1.9.5 dir so installer tries to build v1.9.5.
        v195 = engine_root / f'whisper.cpp-v1.9.5-{WHISPER_COMMIT[:12]}'
        shutil.rmtree(v195)
        current = engine_root / 'current'
        current.unlink()
        current.symlink_to(old_dir.name)
        voice_before = (self.sb.home / '.local/share/whisptastic/voice.py').read_bytes()
        # Simulate updated source voice.py that should NOT be copied if build fails.
        (self.sb.src / 'voice.py').write_bytes(voice_before + b'\n# new-version\n')

        res2 = self.sb.run_install(extra_env={'FAKE_CMAKE_FAIL': '1'})
        self.assertNotEqual(res2.returncode, 0)
        self.assertEqual(os.readlink(current), old_dir.name, 'current symlink must stay on previous working engine')
        self.assertEqual((self.sb.home / '.local/share/whisptastic/voice.py').read_bytes(), voice_before,
                         'program files must not be overwritten when engine build fails')
        self.assertFalse(list(engine_root.glob('.staging-*')), 'failed staging build dir must be cleaned up')

    def test_corrupted_and_aborted_download_leave_no_partial_and_preserve_install(self):
        for mode in ('fail', 'corrupt', 'truncate'):
            with self.subTest(mode=mode):
                sb = InstallerSandbox()
                self.addCleanup(sb.cleanup)
                res = sb.run_install(extra_env={'FAKE_CURL_MODE': mode})
                self.assertNotEqual(res.returncode, 0, f'curl mode {mode} must fail')
                models_dir = sb.home / '.local/share/whisptastic/models'
                self.assertFalse((models_dir / 'ggml-parakeet-tdt-0.6b-v3-q4_k.bin').exists())
                self.assertFalse(list(models_dir.glob('.download.*')) if models_dir.exists() else [])
                self.assertFalse((sb.home / '.local/share/whisptastic/voice.py').exists(),
                                 'program files must not be copied when model download fails')

    def test_tampered_own_engine_dir_aborts_without_deleting(self):
        res1 = self.sb.run_install()
        self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)
        v195 = self.sb.home / f'.local/share/whisptastic/engine/whisper.cpp-v1.9.5-{WHISPER_COMMIT[:12]}'
        (v195 / 'build/bin/parakeet-cli').write_text('tampered!', encoding='utf-8')

        res2 = self.sb.run_install()
        self.assertNotEqual(res2.returncode, 0)
        self.assertTrue(v195.is_dir(), 'tampered engine dir must not be deleted')
        self.assertNotIn('Delete that folder', res2.stdout + res2.stderr)

    def test_backend_prefers_own_engine_and_models_with_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = Path(tmp)
            own_w, own_m = backend.resolve_engine_paths(h)
            self.assertEqual(own_w, h / '.local/src/whisper.cpp')
            self.assertEqual(own_m, h / '.local/src/whisper.cpp/models')

            (h / '.local/share/whisptastic/engine/current/build/bin').mkdir(parents=True)
            (h / '.local/share/whisptastic/engine/current/build/bin/parakeet-cli').write_text('x', encoding='utf-8')
            (h / '.local/share/whisptastic/models').mkdir(parents=True)
            own_w2, own_m2 = backend.resolve_engine_paths(h)
            self.assertEqual(own_w2, h / '.local/share/whisptastic/engine/current')
            self.assertEqual(own_m2, h / '.local/share/whisptastic/models')


class InstallerStatusAndUxTests(unittest.TestCase):
    """Self-test failures exit non-zero, optional hints stay info, prereqs & --check UX are clear."""

    def test_selftest_failure_exits_nonzero_with_diagnosis_and_retry_hint(self):
        sb = InstallerSandbox(test_passes=False)
        self.addCleanup(sb.cleanup)

        res = sb.run_install()
        self.assertNotEqual(res.returncode, 0, 'failed self-test must exit non-zero outside --check mode')
        combined = res.stdout + res.stderr
        self.assertNotIn('Whisptastic is fully set up', combined)
        self.assertIn('unittest', combined)
        self.assertRegex(combined.lower(), r'fail|fehler')

    def test_optional_hints_do_not_fail_or_count_as_todos(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)

        res = sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn('TODO', res.stdout)
        self.assertIn('info', res.stdout)

    def test_prerequisites_path_and_pi_omp_hints_shown(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)

        # Verify real models.json reports ~416 MB in the prerequisites header before Step 1.
        real_check = subprocess.run(
            ['/usr/bin/bash', str(REPO / 'install.sh'), '--check'],
            env={'HOME': str(sb.home), 'PATH': f'{sb.fakebin}:/usr/bin:/bin', 'LANG': 'C.UTF-8'},
            capture_output=True, text=True, timeout=30,
        )
        real_header = real_check.stdout[:real_check.stdout.find('== 1.')]
        self.assertIn('416 MB', real_header)

        res = sb.run_install(include_local_bin_in_path=False)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        out = res.stdout
        # Prerequisites named before step 1
        step1_pos = out.find('== 1.')
        self.assertGreater(step1_pos, 0)
        header = out[:step1_pos]
        self.assertIn('git', header)
        self.assertIn('Python', header)
        self.assertRegex(header, r'~\d+ MB default model')
        self.assertRegex(header.lower(), r'internet|network')
        self.assertRegex(header.lower(), r'compil|build')
        # Absolute launcher path shown when ~/.local/bin not on PATH
        self.assertIn(str(sb.home / '.local/bin/whisptastic'), out)
        # Pi/OMP rerun hint shown
        self.assertRegex(out, r'Pi.*install\.sh|install\.sh.*Pi')
        self.assertRegex(out, r'OMP.*install\.sh|install\.sh.*OMP')

    def test_spaces_in_home_path_install_and_desktop_quoting(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)
        spaced_home = sb.root / 'home with spaces'
        spaced_home.mkdir(mode=0o700)
        sb.home = spaced_home

        res = sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        desk = (spaced_home / '.local/share/applications/whisptastic.desktop').read_text(encoding='utf-8')
        self.assertIn(f'Exec="{spaced_home}/.local/bin/whisptastic"', desk)
        # Repeat run must recognize its own quoted desktop entry and stay idempotent.
        res2 = sb.run_install()
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

    def test_missing_system_packages_fails_with_install_hint(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)
        # Remove cmake from fakebin and use a PATH that hides system cmake if present.
        minbin = sb.root / 'minbin'
        minbin.mkdir()
        for tool in ('bash', 'cat', 'chmod', 'cmp', 'cp', 'cut', 'dirname', 'grep', 'install',
                     'ln', 'mkdir', 'mktemp', 'mv', 'readlink', 'realpath', 'rm', 'rmdir', 'sed',
                     'sha256sum', 'sort', 'stat', 'tail', 'tr', 'wc'):
            real = shutil.which(tool)
            if real:
                (minbin / tool).symlink_to(real)
        res = subprocess.run(
            ['/usr/bin/bash', str(sb.src / 'install.sh'), '--check'],
            env={'HOME': str(sb.home), 'PATH': str(minbin), 'LANG': 'C.UTF-8'},
            capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('Missing:', res.stderr)
        self.assertIn('cmake', res.stderr)

    def test_interrupted_install_leftovers_cleaned_on_rerun(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)
        # Simulate crashed earlier run with leftover staging and partial download directories.
        stale_dl = sb.home / '.local/share/whisptastic/models/.download.crashed'
        stale_dl.mkdir(parents=True)
        (stale_dl / 'partial.bin').write_bytes(b'partial')
        stale_stage = sb.home / '.local/share/whisptastic/engine/.staging-v1.9.5.crashed'
        stale_stage.mkdir(parents=True)

        res = sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(stale_dl.exists(), 'stale .download.* dir must be cleaned up on rerun')
        self.assertFalse(stale_stage.exists(), 'stale .staging-* dir must be cleaned up on rerun')

    def test_non_dir_target_aborts_cleanly(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)
        target = sb.home / '.local/share/whisptastic'
        target.parent.mkdir(parents=True)
        target.write_text('blocking-file', encoding='utf-8')

        res = sb.run_install()
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(target.read_text(encoding='utf-8'), 'blocking-file')
        self.assertFalse((sb.home / '.local/bin/whisptastic').exists())

    @unittest.skipIf(os.geteuid() == 0, 'root bypasses 0500 directory permissions (CAP_DAC_OVERRIDE)')
    def test_readonly_target_dir_fails_cleanly(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)
        local_share = sb.home / '.local/share'
        local_share.mkdir(parents=True)
        local_share.chmod(0o500)
        self.addCleanup(lambda: local_share.chmod(0o700))

        res = sb.run_install()
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse((sb.home / '.local/bin/whisptastic').exists())

    def test_check_distinguishes_fresh_install_from_broken_install(self):
        sb = InstallerSandbox(test_passes=True)
        self.addCleanup(sb.cleanup)

        fresh = sb.run_install('--check')
        self.assertEqual(fresh.returncode, 1)
        self.assertRegex(fresh.stdout.lower(), r'fresh|not installed yet')
        self.assertLess(fresh.stdout.count('  TODO  '), 5,
                        'fresh --check must not spam dozens of TODO items for every uninstalled file')

        # Now install, then break one file -> --check must report broken/incomplete install with exact TODO.
        ok_res = sb.run_install()
        self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)
        (sb.home / '.local/bin/whisptastic-agent').unlink()
        broken = sb.run_install('--check')
        self.assertEqual(broken.returncode, 1)
        self.assertIn('whisptastic-agent', broken.stdout)
        self.assertNotRegex(broken.stdout.lower(), r'not installed yet')


class InstallerClaudeVoiceRenameTests(unittest.TestCase):
    """claude-voice became whisptastic-agent and claude-editor agent-editor: own old files are replaced,
    foreign or changed ones stay."""

    def setUp(self):
        self.sb = InstallerSandbox()
        self.addCleanup(self.sb.cleanup)
        self.old = self.sb.home / '.local/bin/claude-voice'
        self.old.parent.mkdir(parents=True, exist_ok=True)

    def test_own_old_launcher_is_removed_and_the_new_one_installed(self):
        self.old.write_text(OLD_CLAUDE_VOICE, encoding='utf-8')
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(self.old.exists(), 'a stale claude-voice must not stay on PATH')
        new = self.sb.home / '.local/bin/whisptastic-agent'
        self.assertEqual(new.read_bytes(), (self.sb.src / 'bin/whisptastic-agent').read_bytes())
        again = self.sb.run_install()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertFalse(self.old.exists())

    def test_foreign_claude_voice_is_kept_and_reported(self):
        self.old.write_text('#!/bin/sh\n# my own wrapper\n', encoding='utf-8')
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.old.read_text(encoding='utf-8'), '#!/bin/sh\n# my own wrapper\n')
        self.assertIn('whisptastic-agent claude', res.stdout)
        self.assertTrue((self.sb.home / '.local/bin/whisptastic-agent').is_file())

    def _old_editor(self, data):
        editor = self.sb.home / '.local/share/whisptastic/claude-editor'
        editor.parent.mkdir(parents=True, exist_ok=True)
        editor.write_bytes(data)
        editor.chmod(0o700)
        return editor

    def test_own_old_editor_becomes_a_forwarder(self):
        """Rename: Claude sessions started before it keep Ctrl+G through a forwarder in the old editor's place."""
        editor = self._old_editor(OLD_CLAUDE_EDITOR.read_bytes())
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        forwarder = f'#!/bin/sh\nexec "{editor.parent}/agent-editor" "$@"\n'
        self.assertEqual(editor.read_text(encoding='utf-8'), forwarder)
        # A run stopped before it saved the manifest leaves the forwarder without its entry.
        manifest = editor.parent / '.install-manifest.sha256'
        lines = manifest.read_text(encoding='utf-8').splitlines(keepends=True)
        rest = [line for line in lines if not line.endswith(f'  {editor}\n')]
        self.assertEqual(len(rest), len(lines) - 1)
        manifest.write_text(''.join(rest), encoding='utf-8')
        again = self.sb.run_install()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(editor.read_text(encoding='utf-8'), forwarder)
        self.assertNotIn(f'kept {editor}', again.stdout)

    def test_changed_old_editor_is_kept_with_a_note(self):
        """Bug fix: a claude-editor the user changed is kept with a note, never overwritten."""
        changed = OLD_CLAUDE_EDITOR.read_bytes() + b'\n# my own change\n'
        editor = self._old_editor(changed)
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(editor.read_bytes(), changed)
        self.assertIn(f'kept {editor}', res.stdout)

    def test_changed_forwarder_is_kept_with_a_note(self):
        """Bug fix: a forwarder the user changed after the installer wrote it is kept with a note."""
        editor = self._old_editor(OLD_CLAUDE_EDITOR.read_bytes())
        first = self.sb.run_install()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        changed = editor.read_bytes().replace(b'\nexec ', b'\nexport LANG=de_DE.UTF-8\nexec ')
        self.assertNotEqual(changed, editor.read_bytes())
        editor.write_bytes(changed)
        res = self.sb.run_install()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(editor.read_bytes(), changed)
        self.assertIn(f'kept {editor}', res.stdout)


if __name__ == '__main__':
    unittest.main()
