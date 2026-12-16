# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""No microphone, terminal injection, clipboard, or model network calls in these tests."""
import array
import fcntl
import io
import math
import json
import itertools
import os
import re
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import ANY, MagicMock, Mock, patch
import wave

import backend
import i18n
import voice

i18n.set_language('de')  # the assertions below read German texts; English has its own tests

# Never touch the real user preferences from tests.
voice.SETTINGS = Path(backend.runtime_dir()) / f'whisptastic-test-{os.getpid()}' / 'settings.json'
import dictionary
import hotkey
dictionary.PATH = voice.SETTINGS.parent / 'dictionary.txt'
hotkey.SETTINGS = voice.SETTINGS
hotkey.desktop_owner = lambda name: None  # never ask the real desktop from tests
# Tests may run inside whisptastic-agent claude (also install.sh runs them). The inherited relay id would let a test that gives a
# text back write into that real session's pending folder, and its next dictation key would offer the test text.
os.environ.pop('WHISPTASTIC_RELAY', None)


class BackendTests(unittest.TestCase):
    def test_text(self):
        self.assertEqual(backend.clean_text(b' A\n\t B\r\n'), 'A B')
        self.assertEqual(backend.clean_text(b'/voice'), 'Diktat: /voice')
        for bad in (b'', b'[BLANK_AUDIO]', b'(Musik)', b'abc\x1b[201~', b'\xff', 'abc\u202e'.encode(), b'A' * (backend.MAX_TEXT + 1)):
            with self.subTest(bad=bad[:10]), self.assertRaises(backend.VoiceError):
                backend.clean_text(bad)

    def test_progress_reader(self):
        progress = backend.ProgressReader()
        self.assertIsNone(progress.feed(b'sensitive diagnostic 29%\nwhisper_print_progress_callback: pro'))
        self.assertEqual(progress.feed(b'gress =   7%\n'), 7)
        self.assertEqual(progress.feed(b'whisper_print_progress_callback: progress = 101%\n'), 7)
        self.assertEqual(progress.feed(b'whisper_print_progress_callback: progress =   1%\n'), 7)

    def test_wav(self):
        pcm = b'\x01\x00\x02\x00'
        with wave.open(io.BytesIO(backend.wave_header(len(pcm)) + pcm)) as f:
            self.assertEqual((f.getnchannels(), f.getframerate(), f.getsampwidth()), (1, 16000, 2))
            self.assertEqual(f.readframes(2), pcm)

    def test_runtime_dir_asks_findmnt_once_and_never_caches_a_refusal(self):
        real = backend.runtime_dir()
        backend.TMPFS_SEEN.clear()
        try:
            with patch('backend.subprocess.check_output', return_value='ext4\n') as findmnt:
                with self.assertRaises(backend.VoiceError):
                    backend.runtime_dir()
                with self.assertRaises(backend.VoiceError):
                    backend.runtime_dir()
                self.assertEqual(findmnt.call_count, 2)
            with patch('backend.subprocess.check_output', return_value='tmpfs\n') as findmnt:
                self.assertEqual([backend.runtime_dir() for _ in range(5)], [real] * 5)
                self.assertEqual(findmnt.call_count, 1)
        finally:
            backend.TMPFS_SEEN.clear()

    def test_lock_and_anonymous_inode(self):
        # Private lock directory: independent of a VOX window that may be open right now.
        runtime = Path(backend.runtime_dir()) / f'whisptastic-locktest-{os.getpid()}'
        runtime.mkdir(mode=0o700)
        self.addCleanup(lambda: (runtime / 'whisptastic.lock').unlink(missing_ok=True) or runtime.rmdir())
        fd = backend.lock_runtime(runtime)
        try:
            with self.assertRaises(backend.VoiceError):
                backend.lock_runtime(runtime)
            with backend.anonymous_file(runtime) as f:
                s = os.fstat(f.fileno())
                self.assertEqual((stat.S_IMODE(s.st_mode), s.st_nlink), (0o600, 0))
        finally:
            os.close(fd)
        os.close(backend.lock_runtime(runtime))

    def test_empty_and_silent_audio(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            with self.assertRaises(backend.VoiceError):
                audio.transcribe('de')
            audio.wav.write(bytes(400))
            audio.segments = 1
            with self.assertRaisesRegex(backend.VoiceError, 'stumm'):
                audio.transcribe('de')
        finally:
            audio.close()

    def test_size_survives_close(self):
        # The preview reads the recording length after the transcript closed the audio file.
        audio = backend.Audio(backend.runtime_dir())
        audio.wav.write(bytes(3200))
        audio.close()
        self.assertEqual(audio.size, 3200)
        audio.close()  # closing twice is harmless

    def stopping_audio(self, seconds, started_ago, first_data_ago, wait):
        audio = backend.Audio(backend.runtime_dir())
        audio.offset = audio.wav.tell()
        audio.wav.write(bytes(int(seconds * backend.RATE) * 2))
        now = time.monotonic()
        audio.started, audio.first_data_at = now - started_ago, now - first_data_ago
        audio.seen_size, audio.grew_at = os.fstat(audio.wav.fileno()).st_size, now
        audio.proc, audio.control = Mock(), Mock()
        audio.proc.poll.return_value = None
        results = iter(wait)

        def wait_once(timeout=None):
            result = next(results, 0)  # later waits (close_process) find the process gone
            if isinstance(result, BaseException):
                raise result
            return result
        audio.proc.wait.side_effect = wait_once
        audio.diagnostics = backend.anonymous_file(backend.runtime_dir())
        return audio

    def test_stop_keeps_audio_of_a_slow_starting_device(self):
        # Bluetooth: first samples 0.5 s after the recorder started, then 0.9 s of speech.
        audio = self.stopping_audio(0.9, started_ago=1.4, first_data_ago=0.9, wait=[0])
        try:
            self.assertTrue(audio.stop())
            self.assertEqual(audio.segments, 1)
        finally:
            audio.close()

    def test_stop_keeps_audio_when_the_recorder_shuts_down_slowly(self):
        audio = self.stopping_audio(1.0, started_ago=1.0, first_data_ago=1.0,
                                    wait=[subprocess.TimeoutExpired('pw-record', 1), 0])
        try:
            self.assertTrue(audio.stop())
            audio.proc = None
        finally:
            audio.close()

    def test_stop_drops_a_half_sample_after_a_slow_shutdown(self):
        audio = self.stopping_audio(1.0, started_ago=1.0, first_data_ago=1.0,
                                    wait=[subprocess.TimeoutExpired('pw-record', 1), 0])
        audio.wav.write(b'\x01')  # killed in the middle of a sample
        try:
            self.assertTrue(audio.stop())
            self.assertEqual(audio.size % 2, 0)
            self.assertEqual(audio.wav.tell(), os.fstat(audio.wav.fileno()).st_size)
        finally:
            audio.close()

    def test_stop_still_rejects_lost_samples(self):
        audio = self.stopping_audio(0.3, started_ago=2.0, first_data_ago=2.0, wait=[0])
        try:
            with self.assertRaises(backend.VoiceError):
                audio.stop()
        finally:
            audio.close()

    def test_lost_release(self):
        audio = backend.Audio(backend.runtime_dir())
        audio.proc = Mock()
        audio.proc.poll.return_value = None
        audio.started = 0
        try:
            with patch('backend.time.monotonic', return_value=backend.HOLD_SECONDS):
                with self.assertRaisesRegex(backend.VoiceError, 'Sicherheitsstopp'):
                    audio.check_capture()
        finally:
            audio.close()

    def test_frames_read_every_new_frame_once(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            audio.offset = audio.level_end = audio.wav.tell()
            self.assertIsNone(audio.frames())  # not recording
            audio.proc = Mock()
            frame = backend.FRAME_SAMPLES
            audio.wav.write(bytes(frame * 2) + b'\x00\x40\x00\xc0' * (frame // 2) + bytes(300))  # silent, loud, partial
            audio.wav.flush()
            silent, loud = audio.frames()
            self.assertEqual(silent, (-100.0, -100.0))
            self.assertAlmostEqual(loud[0], -6.02, places=1)  # sample peak
            self.assertGreater(loud[1], -9.0)  # alternating +-0.5: high frequency passes the 100 Hz high-pass
            self.assertEqual(audio.frames(), [])  # the partial frame waits for the rest
            audio.wav.write(bytes(frame * 2 - 300))
            audio.wav.flush()
            self.assertEqual(len(audio.frames()), 1)
        finally:
            audio.proc = None
            audio.close()

    def test_frames_after_backlog_and_second_segment(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            audio.offset = audio.level_end = audio.wav.tell()
            audio.proc = Mock()
            audio.wav.write(bytes(backend.FRAME_BYTES * 100))  # 2.5 s backlog
            audio.wav.flush()
            self.assertEqual(len(audio.frames(max_seconds=1.0)), 40)  # only the newest second
            audio.offset = audio.wav.tell()  # what start() does for the next segment
            audio.level_end, audio.hp_state = audio.offset, (None, 0.0)
            audio.wav.write(b'\x00\x10' * backend.FRAME_SAMPLES)  # constant DC offset
            audio.wav.flush()
            (peak, voice_db), = audio.frames()
            self.assertLess(voice_db, -60)  # DC is not voice, no first-frame jump
        finally:
            audio.proc = None
            audio.close()

    def test_voice_level_ignores_rumble(self):
        """A 30 Hz hum at the same amplitude as a 1 kHz tone reads at least 10 dB lower."""
        def level(freq):
            audio = backend.Audio(backend.runtime_dir())
            try:
                audio.offset = audio.level_end = audio.wav.tell()
                audio.proc = Mock()
                samples = array.array('h', (int(8000 * math.sin(2 * math.pi * freq * n / backend.RATE))
                                            for n in range(backend.RATE // 2)))
                audio.wav.write(samples.tobytes())
                audio.wav.flush()
                return audio.frames()[-1][1]
            finally:
                audio.proc = None
                audio.close()
        self.assertGreater(level(1000) - level(30), 10)


    def test_stalled_microphone_is_detected(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            audio.proc = Mock()
            audio.proc.poll.return_value = None
            audio.offset, audio.started = audio.wav.tell(), voice.time.monotonic()
            audio.seen_size, audio.grew_at = audio.offset, audio.started
            audio.wav.write(bytes(3200))
            audio.check_capture()  # growing: fine
            audio.grew_at -= backend.STALL_SECONDS + 0.1
            with self.assertRaisesRegex(backend.VoiceError, 'keine Daten mehr'):
                audio.check_capture()
        finally:
            audio.proc = None
            audio.close()

    def test_aborted_segment_keeps_earlier_segments(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            audio.wav.write(b'\x01\x00' * 1600)
            audio.segments = 1
            audio.offset = audio.wav.tell()
            audio.wav.write(b'\x02\x00' * 999)  # broken second segment
            audio.abort_segment()
            self.assertEqual((audio.size, audio.segments), (3200, 1))
        finally:
            audio.close()

    def test_gpu_failure_is_retried_on_the_cpu(self):
        audio = backend.Audio(backend.runtime_dir())
        commands, stdins = [], []
        def fake_spawn(cmd, **kw):
            commands.append(cmd)
            # the engine reads the recording but can never change it for the CPU retry
            stdin = kw['stdin'] if isinstance(kw['stdin'], int) else kw['stdin'].fileno()
            # read like the engine does, from the current offset: each try must start at the header
            stdins.append((fcntl.fcntl(stdin, fcntl.F_GETFL) & os.O_ACCMODE, os.read(stdin, 4)))
            proc = Mock()
            proc.poll.return_value = 1 if len(commands) == 1 else 0
            proc.stderr.fileno.return_value = os.open('/dev/null', os.O_RDONLY)
            return proc
        try:
            audio.wav.write(b'\x01\x00' * 1600)
            audio.segments = 1
            options = {'model': 'ggml-small.bin', 'threads': 4, 'gpu': True}
            gpu = (Path('/dev/dri/renderD128'), Path('/sys/devices/x'))
            with patch('backend.spawn', side_effect=fake_spawn), patch('backend.gpu_device', return_value=gpu), \
                    patch('backend.kill'), patch('backend.model_ready', return_value=True):
                audio.transcribe('de', options)
                self.assertEqual(audio.wav.tell(), os.fstat(audio.wav.fileno()).st_size)  # a next take appends
                self.assertIsNone(audio.transcript())  # GPU run failed -> CPU retry started
                audio.out.write(b'Hallo Welt')
                self.assertEqual(audio.transcript(), 'Hallo Welt')
            self.assertNotIn('-ng', commands[0])
            self.assertIn('-ng', commands[1])
            self.assertEqual(stdins, [(os.O_RDONLY, b'RIFF')] * 2)
            for cmd in commands:
                self.assertEqual(cmd[:2], ['/usr/bin/prlimit', f'--fsize={backend.ENGINE_FILE_LIMIT}'])
        finally:
            audio.proc = None
            audio.close()

    def test_recorder_runs_with_file_size_limit(self):
        audio = backend.Audio(backend.runtime_dir())
        try:
            with patch('backend.spawn') as spawn:
                spawn.return_value.stdin = Mock()
                audio.start('alsa_input.test')
            cmd = spawn.call_args[0][0]
            self.assertEqual(cmd[:2], ['/usr/bin/prlimit', f'--fsize={backend.RECORDER_FILE_LIMIT}'])
            self.assertIn('--target=alsa_input.test', cmd)
        finally:
            audio.proc = audio.control = None
            audio.close()

    def test_missing_model_gives_a_clear_message(self):
        import tempfile
        with tempfile.TemporaryDirectory() as empty, patch('backend.MODELS', Path(empty)), \
                self.assertRaisesRegex(backend.VoiceError, 'Kein Erkennungsmodell'):
            backend.transcriber_command('de', {'model': 'ggml-small.bin', 'threads': 4, 'gpu': False})

    def test_engine_options_reject_unknown_values(self):
        bad = {'model': '../../etc/passwd', 'threads': True, 'gpu': 'yes'}
        with patch.object(Path, 'is_file', return_value=True):  # also on a PC without models yet
            self.assertEqual(backend.engine_options(bad), backend.DEFAULT_ENGINE)
        self.assertEqual(backend.engine_options({'threads': 99})['threads'], backend.DEFAULT_ENGINE['threads'])

    def test_gpu_sandbox_exposes_only_render_node(self):
        model = backend.MODELS / 'ggml-small.bin'
        gpu = (Path('/dev/dri/renderD128'), Path('/sys/devices/x'))
        cmd = backend.whisper_command('de', 4, model, gpu=gpu)
        pk = backend.parakeet_command(4, model, gpu=gpu)
        for args in (cmd, pk):
            devices = [args[i + 2] for i, a in enumerate(args) if a == '--dev-bind']
            self.assertEqual(devices, ['/dev/dri/renderD128'])
            self.assertNotIn('-ng', args)
            self.assertIn('--unshare-all', args)
            self.assertNotIn('--share-net', args)
        self.assertIn('-ng', backend.parakeet_command(4, model, gpu=None))
        self.assertIn('--new-session', cmd)

    def test_every_sandbox_seals_dev_and_caps_its_tmpfs(self):
        """bwrap's --dev /dev is a writable tmpfs without a size limit and --remount-ro / does not reach it: a
        hostile engine could fill the RAM with many files below the per-file limit."""
        model = backend.MODELS / 'ggml-small.bin'
        gpu = (Path('/dev/dri/renderD128'), Path('/sys/devices/x'))
        commands = [backend.whisper_command('de', 4, model, gpu=g) for g in (None, gpu)]
        commands += [backend.parakeet_command(4, model, gpu=g) for g in (None, gpu)]
        commands.append(backend.recorder_command(Path('/tmp'), 'alsa_input.test'))
        for args in commands:
            box = args[:args.index('--')]
            self.assertEqual(box[-4:], ['--remount-ro', '/dev', '--remount-ro', '/'])  # after every mount into /dev
            for i, a in enumerate(box):
                if a == '--tmpfs':
                    self.assertEqual(box[i - 2], '--size', box[i + 1])

    def test_gpu_choice_prefers_amd_card_with_most_vram(self):
        root = Path(backend.runtime_dir()) / f'whisptastic-gputest-{os.getpid()}'
        self.addCleanup(subprocess.run, ['/usr/bin/rm', '-r', '--', str(root)], check=False)
        cards = {'renderD128': ('0x1002', '536870912'),     # laptop iGPU (512 MB)
                 'renderD129': ('0x1002', '17163091968'),   # dedicated card (16 GB)
                 'renderD130': ('0x10de', '25769803776'),   # NVIDIA: not supported by the RADV sandbox
                 'renderD131': ('0x1002', 'garbage')}       # unreadable value is skipped
        candidates = []
        for name, (vendor, vram) in cards.items():
            (root / name).mkdir(parents=True)
            (root / name / 'vendor').write_text(vendor)
            (root / name / 'mem_info_vram_total').write_text(vram)
            candidates.append((Path('/dev/dri') / name, root / name))
        self.assertEqual(backend.pick_gpu(candidates)[0].name, 'renderD129')
        self.assertEqual(backend.pick_gpu(candidates[:1])[0].name, 'renderD128')
        self.assertIsNone(backend.pick_gpu(candidates[2:3]))

    def test_gpu_falls_back_to_cpu_when_missing(self):
        with patch('backend.gpu_device', return_value=None), patch('backend.model_ready', return_value=True):
            cmd = backend.transcriber_command('de', {'model': 'ggml-small.bin', 'threads': 4, 'gpu': True})
        self.assertIn('-ng', cmd)
        self.assertNotIn('--dev-bind', cmd)

    def test_whisper_failure(self):
        audio = backend.Audio(backend.runtime_dir())
        audio.proc = Mock()
        audio.proc.poll.return_value = 2
        try:
            with self.assertRaisesRegex(backend.VoiceError, 'Sandbox'):
                audio.transcript()
        finally:
            audio.close()

    @unittest.skipUnless(os.environ.get('VOICE_INTEGRATION') == '1', 'optional: uses installed model and synthetic speech')
    def test_offline_whisper(self):
        source = subprocess.check_output(['/usr/bin/espeak-ng', '-v', 'de', '--stdout', 'Die blaue Lampe steht neben dem Fenster.'])
        pcm = subprocess.check_output(['/usr/bin/ffmpeg', '-v', 'error', '-i', '-', '-f', 's16le', '-ar', '16000', '-ac', '1', '-'], input=source)
        cmd = backend.whisper_command('de', 4, backend.MODELS / 'ggml-small.bin')
        reader, writer = os.pipe()
        try:
            p = subprocess.Popen(cmd[:1] + ['--info-fd', str(writer)] + cmd[1:],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 env={}, pass_fds=(writer,))
        finally:
            os.close(writer)
        with os.fdopen(reader, 'rb') as f:
            info = json.load(f)
        try:
            stdout, stderr = p.communicate(backend.wave_header(len(pcm)) + pcm, timeout=30)
        finally:
            backend.kill(p)
        host_net = Path('/proc/self/ns/net').stat().st_ino
        self.assertNotEqual(host_net, info['net-namespace'])
        self.assertEqual(p.returncode, 0)
        self.assertIn('Lampe', backend.clean_text(stdout))
        self.assertEqual(backend.ProgressReader().feed(stderr), 100)
        self.assertNotIn(b'Lampe', stderr)


class ModelCatalogTests(unittest.TestCase):
    """models.json is the single source for selectable models, the info card and install.sh."""

    def test_catalog_is_complete_and_translated(self):
        self.assertTrue(backend.CATALOG)
        self.assertEqual(sum(bool(e.get('default')) for e in backend.CATALOG), 1)
        self.assertEqual(backend.PREFERRED_MODELS[0], next(e['file'] for e in backend.CATALOG if e.get('default')))
        for entry in backend.CATALOG:
            self.assertTrue(entry['url'].startswith('https://huggingface.co/'))
            self.assertTrue(entry['url'].endswith('/' + entry['file']))
            for key in ('variant', 'languages', 'speed', 'note'):
                self.assertIn(entry[key], i18n.STRINGS, f"{entry['id']}: {key}")
                self.assertEqual(set(i18n.STRINGS[entry[key]]), set(i18n.LANGUAGES))
            self.assertTrue(entry['wer'] is None or 0 < entry['wer'] < 100)

    def test_broken_entries_are_skipped(self):
        good = dict(backend.CATALOG[0])
        bad = [dict(good, file='../etc/passwd'), dict(good, engine='rm'), dict(good, sha256='x' * 64), 'text']
        import tempfile
        path = Path(tempfile.mkdtemp()) / 'models.json'
        try:
            path.write_text(json.dumps({'models': [good] + bad}))
            self.assertEqual([e['file'] for e in backend.load_catalog(path)], [good['file']])
            path.write_text('not json')
            self.assertEqual(backend.load_catalog(path), [])
        finally:
            path.unlink(missing_ok=True)
            path.parent.rmdir()

    def test_wrong_types_and_duplicates_are_skipped(self):
        import tempfile
        good = dict(backend.CATALOG[0])
        bad = [dict(good, id='x1', file='ggml-x1.bin', wer='9.6'), dict(good, id='x2', file='ggml-x2.bin', bytes=True),
               dict(good, id='x3', file='ggml-x3.bin', note='no.such.key'), {k: v for k, v in good.items() if k != 'name'},
               dict(good, id='x4'), dict(good, file='ggml-dup.bin')]  # same file / same id as `good`
        path = Path(tempfile.mkdtemp()) / 'models.json'
        try:
            path.write_text(json.dumps({'models': [good] + bad}))
            self.assertEqual([e['id'] for e in backend.load_catalog(path)], [good['id']])
            with self.assertRaises(ValueError):
                backend.load_catalog(path, strict=True)
            path.write_text(json.dumps({'models': [good, dict(good, id='other', file='ggml-other.bin')]}))
            self.assertEqual(sum(bool(e.get('default')) for e in backend.load_catalog(path)), 1)
            with self.assertRaises(ValueError):
                backend.load_catalog(path, strict=True)  # two defaults
        finally:
            path.unlink(missing_ok=True)
            path.parent.rmdir()

    def test_model_must_have_catalog_size(self):
        import tempfile
        folder = Path(tempfile.mkdtemp())
        entry = backend.CATALOG[0]
        try:
            (folder / entry['file']).write_bytes(b'partial')
            with patch('backend.MODELS', folder):
                self.assertFalse(backend.model_ready(entry['file']))
                self.assertEqual(backend.installed_models(), [])
                with self.assertRaises(backend.VoiceError):
                    backend.transcriber_command('de', {'model': entry['file'], 'threads': 4, 'gpu': False})
        finally:
            (folder / entry['file']).unlink()
            folder.rmdir()

    def test_settings_model_of_wrong_type_is_ignored(self):
        for value in ([], {}, 3, None):
            self.assertIn(backend.engine_options({'model': value})['model'], backend.ENGINES)

    def test_install_script_refuses_a_broken_catalog(self):
        import shutil
        import tempfile
        folder = Path(tempfile.mkdtemp())
        try:
            here = Path(__file__).parent
            for name in ('install.sh', 'backend.py', 'i18n.py', 'models.json'):
                shutil.copy(here / name, folder / name)
            catalog = json.loads((folder / 'models.json').read_text())
            catalog['models'][-1]['sha256'] = 'not-a-hash'  # an entry after the default one
            (folder / 'models.json').write_text(json.dumps(catalog))
            out = subprocess.run(['bash', str(folder / 'install.sh'), '--list-models'],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 1, out.stdout)
            self.assertIn('models.json', out.stderr)
            empty = subprocess.run(['bash', str(here / 'install.sh'), '--model', ''],
                                   capture_output=True, text=True, timeout=30)
            self.assertEqual(empty.returncode, 2)
            self.assertIn('Unknown model', empty.stderr)
        finally:
            shutil.rmtree(folder)

    def test_unknown_model_in_settings_falls_back(self):
        options = backend.engine_options({'model': 'ggml-evil.bin'})
        self.assertIn(options['model'], backend.ENGINES)

    def test_install_script_lists_the_catalog(self):
        out = subprocess.run(['bash', str(Path(__file__).with_name('install.sh')), '--list-models'],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        for entry in backend.CATALOG:
            self.assertIn(entry['id'], out.stdout)
        bad = subprocess.run(['bash', str(Path(__file__).with_name('install.sh')), '--model', 'nope', '--check'],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(bad.returncode, 2)


class HardwareTests(unittest.TestCase):
    """CPU and GPU come from /proc and /sys, names from the system's pci.ids."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def fake_system(self, vendor='0x1002', device='0x15bf'):
        cpuinfo = self.tmp / 'cpuinfo'
        blocks = []
        for n in range(4):  # 2 cores x 2 threads
            blocks.append(f'processor\t: {n}\nmodel name\t: AMD Ryzen 7 7840U w/ Radeon 780M\n'
                          f'physical id\t: 0\ncore id\t\t: {n // 2}\n')
        cpuinfo.write_text('\n'.join(blocks))
        dev = self.tmp / 'pci'
        dev.mkdir()
        (dev / 'vendor').write_text(vendor + '\n')
        (dev / 'device').write_text(device + '\n')
        drm = self.tmp / 'drm'
        (drm / 'card1').mkdir(parents=True)
        (drm / 'card1' / 'device').symlink_to(dev)
        (drm / 'card1-DP-1').mkdir()
        ids = self.tmp / 'pci.ids'
        ids.write_text('# comment\n1002  Advanced Micro Devices, Inc. [AMD/ATI]\n\t15bf  Phoenix1 [Radeon 740M / 760M / 780M]\n'
                       '10de  NVIDIA Corporation\n\t2684  AD102 [GeForce RTX 4090]\n')
        return cpuinfo, drm, ids

    def test_cpu_cores_threads_and_gpu_name(self):
        cpuinfo, drm, ids = self.fake_system()
        with patch('backend.PCI_IDS', (ids,)), patch('backend.gpu_device', return_value=None):
            hw = backend.detect_hardware(cpuinfo, drm)
        self.assertEqual((hw.cores, hw.threads), (2, 4))
        self.assertEqual(hw.cpu, 'AMD Ryzen 7 7840U w/ Radeon 780M')
        self.assertEqual(hw.gpus, ['AMD Radeon 780M'])  # connector dirs skipped, shared PCI id narrowed by CPU name
        self.assertIsNone(hw.gpu_ready)

    def test_other_vendor_is_named_but_not_used(self):
        cpuinfo, drm, ids = self.fake_system('0x10de', '0x2684')
        with patch('backend.PCI_IDS', (ids,)), patch('backend.gpu_device', return_value=None):
            hw = backend.detect_hardware(cpuinfo, drm)
        self.assertEqual(hw.gpus, ['NVIDIA GeForce RTX 4090'])
        import settings_window
        self.assertIn('NVIDIA GeForce RTX 4090', settings_window.gpu_subtitle(hw))
        self.assertNotIn('Vulkan', settings_window.gpu_subtitle(hw))

    def test_odd_sysfs_and_names(self):
        cpuinfo, drm, ids = self.fake_system()
        (self.tmp / 'pci' / 'vendor').write_bytes(b'\xff\xfe')
        with patch('backend.PCI_IDS', (ids,)), patch('backend.gpu_device', return_value=None):
            self.assertEqual(backend.detect_hardware(cpuinfo, drm).gpus, [])  # undecodable: skipped, no crash
        self.assertEqual(backend.narrow('AMD Radeon 780M /', 'Ryzen w/ Radeon 780M'), 'AMD Radeon 780M')
        self.assertEqual(backend.narrow('AMD Radeon 740M / 760M / 780M Graphics', 'AMD Ryzen 7 7840U w/ Radeon 780M'),
                         'AMD Radeon 780M')  # pci.ids writes 'Graphics' after the last model
        dev = self.tmp / 'intel'
        dev.mkdir()
        (dev / 'vendor').write_text('0x8086')
        (dev / 'device').write_text('0x7d55')
        intel_ids = self.tmp / 'intel.ids'
        intel_ids.write_text('8086  Intel Corporation\n\t7d55  Meteor Lake-P [Intel Arc Graphics]\n')
        with patch('backend.PCI_IDS', (intel_ids,)):
            self.assertEqual(backend.gpu_title(dev), 'Intel Arc Graphics')

    def test_subtitle_names_the_amd_card_next_to_intel(self):
        import settings_window
        hw = backend.Hardware('cpu', 4, 8, 8, ['Intel Arc Graphics', 'AMD Radeon RX 7800 XT'], None, False)
        self.assertIn('AMD Radeon RX 7800 XT', settings_window.gpu_subtitle(hw))

    def test_missing_files_never_crash(self):
        with patch('backend.gpu_device', return_value=None):
            hw = backend.detect_hardware(self.tmp / 'nope', self.tmp / 'nope')
        self.assertEqual(hw.gpus, [])
        self.assertGreaterEqual(hw.threads, 1)
        import settings_window
        self.assertEqual(settings_window.gpu_subtitle(hw), i18n.t('sub.gpu_none'))

    def test_real_machine_is_detected_quickly(self):
        import time
        start = time.perf_counter()
        hw = backend.hardware(refresh=True)
        self.assertLess(time.perf_counter() - start, 0.5)
        self.assertGreaterEqual(hw.threads, hw.cores)


@unittest.skipUnless(os.environ.get('VOICE_INTEGRATION') == '1', 'optional: uses installed models and synthetic speech')
class EngineIntegrationTests(unittest.TestCase):
    """The default path (Parakeet, GPU if available) through the real sandbox, prlimit and model."""

    def speech(self):
        source = subprocess.check_output(['/usr/bin/espeak-ng', '-v', 'de', '--stdout',
                                          'Die blaue Lampe steht neben dem Fenster.'])
        pcm = subprocess.check_output(['/usr/bin/ffmpeg', '-v', 'error', '-i', '-', '-f', 's16le', '-ar', '16000',
                                       '-ac', '1', '-'], input=source)
        return backend.wave_header(len(pcm)) + pcm

    def run_engine(self, gpu):
        options = {'model': 'ggml-parakeet-tdt-0.6b-v3-q4_k.bin', 'threads': 4, 'gpu': gpu}
        if not (backend.MODELS / options['model']).is_file():
            self.skipTest('Parakeet q4_k not installed')
        cmd = backend.limited(backend.transcriber_command('de', options), backend.ENGINE_FILE_LIMIT)
        result = subprocess.run(cmd, input=self.speech(), capture_output=True, env={}, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertIn('Lampe', backend.clean_text(result.stdout))
        return cmd

    def test_parakeet_cpu(self):
        self.assertIn('-ng', self.run_engine(False))

    def test_parakeet_gpu(self):
        if backend.gpu_device() is None:
            self.skipTest('no AMD GPU / Vulkan build')
        cmd = self.run_engine(True)
        self.assertNotIn('-ng', cmd)
        self.assertIn('MESA_SHADER_CACHE_DISABLE', cmd)


class KeyStateTests(unittest.TestCase):
    def setUp(self):
        self.w = voice.VoiceWindow.__new__(voice.VoiceWindow)
        self.w.args = SimpleNamespace(host='Pi', language='de')
        self.w.held = set()
        self.w.player, self.w.in_fd = Mock(), 0
        self.w.pending_action = None
        self.w.space_mode = 'tap'
        self.w.mode_selector = Mock()
        self.w.record_key = None
        self.w.payload = None
        self.w.deadline = None
        self.w.state = 'pause'
        self.w.active_once = True
        self.w.activated_at = 0.0
        self.w.window, self.w.audio, self.w.status, self.w.loop = (Mock() for _ in range(4))
        self.w.audio.segments = 0
        self.w.audio.size = 0
        self.w.progress, self.w.detail, self.w.elapsed = Mock(), Mock(), Mock()
        self.w.present_state = Mock()
        self.w.meter = voice.LevelMeter()
        self.w.wave = Mock()
        self.w.audio.frames.return_value = [(-20.0, -26.0), (-20.0, -26.0)]
        self.w.pacer = voice.FramePacer()
        self.w.settings_button, self.w.hint = Mock(), Mock()
        self.w.microphone = Mock(return_value='test-mic')
        self.w.quiet_ticks, self.w.recording_hint, self.w.capture_live = 0, '', False
        self.w.microphone_note, self.w.reset_armed_at = None, 0.0
        self.w.update_progress = Mock()
        self.w.parent_alive = Mock(return_value=True)
        self.w.dots, self.w.dot_mode = [], 'idle'
        self.w.layered, self.w.margin, self.w.drag_offset = False, None, None
        self.w.studio_record = Mock()
        self.w.shown_at = 0.0
        self.w.view, self.w.warned, self.w.dot_ticks = 'studio', set(), set()

    def down(self, key):
        self.w.press(None, key, key, 0)

    def up(self, key):
        self.w.release(None, key, key, 0)

    def test_idle_window_does_not_record_or_time_out(self):
        for _ in range(3):
            self.assertTrue(self.w.tick())
        self.w.audio.start.assert_not_called()
        self.assertEqual(self.w.state, 'pause')

    def test_hold_mode_repeats_only_one_segment_and_allows_second(self):
        self.w.space_mode = 'hold'
        space = voice.Gdk.KEY_space
        self.down(space)
        self.down(space)
        self.assertEqual(self.w.state, 'record')
        self.w.audio.start.assert_called_once()
        self.up(space)
        self.w.audio.stop.assert_called_once()
        self.assertEqual(self.w.state, 'pause')
        self.down(space)
        self.assertEqual(self.w.audio.start.call_count, 2)

    def test_tap_space_starts_on_press_and_stops_without_hold(self):
        space = voice.Gdk.KEY_space
        self.up(space)  # orphaned release from the invoking terminal does nothing
        self.w.audio.start.assert_not_called()
        self.down(space)
        self.w.audio.start.assert_called_once()  # key-down: no first syllable lost
        self.down(space)  # autorepeat
        self.up(space)
        self.w.audio.start.assert_called_once()
        self.w.audio.stop.assert_not_called()
        self.assertEqual(self.w.state, 'record')
        self.w.audio.segments = 1
        self.down(space)
        self.down(space)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, 'pause')
        self.up(space)
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ANY)
        self.assertEqual(self.w.state, 'transcribe')

    def test_changed_mode_updates_hint_without_starting_recording(self):
        self.w.space_hint = Mock()
        with patch('voice.save_settings'):
            self.w.on_space_mode(Mock(), 'hold')
        self.assertEqual(self.w.space_mode, 'hold')
        self.w.space_hint.set_text.assert_called_once_with(i18n.t('hint.hold'))
        self.w.audio.start.assert_not_called()

    def test_enter_cannot_repeat_into_pi_during_handoff(self):
        enter = voice.Gdk.KEY_Return
        self.w.audio.segments = 1
        self.down(enter)
        self.up(enter)
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ANY)
        self.down(enter)
        self.w.audio.transcript.return_value = 'Lokaler Entwurf'
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'transcribe')
        self.down(enter)  # autorepeat
        self.up(enter)
        self.assertFalse(self.w.tick())
        self.assertEqual(self.w.exit_code, 0)
        self.w.audio.transcript.assert_called_once()

    def test_enter_starts_on_press_and_stops_on_next_press(self):
        enter = voice.Gdk.KEY_Return
        self.up(enter)  # orphaned release from the invoking terminal must not start
        self.w.audio.start.assert_not_called()
        self.down(enter)
        self.w.audio.start.assert_called_once()  # key-down: no first syllable lost
        self.down(enter)  # autorepeat
        self.up(enter)
        self.w.audio.start.assert_called_once()
        self.assertEqual(self.w.state, 'record')
        self.assertIsNone(self.w.record_key)
        self.w.audio.segments = 1
        self.down(enter)
        self.down(enter)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_not_called()
        self.up(enter)
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ANY)
        self.assertEqual(self.w.state, 'transcribe')

    def test_focus_loss_keeps_transcription_and_delivers_draft(self):
        self.w.state = 'transcribe'
        self.w.held = {voice.Gdk.KEY_Return}
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.assertEqual(self.w.state, 'transcribe')
        self.assertEqual(self.w.held, set())
        self.w.audio.transcript.return_value = 'Lokaler Entwurf'
        self.assertFalse(self.w.tick())
        self.assertEqual((self.w.exit_code, self.w.payload), (0, 'Lokaler Entwurf'))

    def test_focus_loss_keeps_recording(self):
        self.w.state = 'record'
        self.w.audio.started = voice.time.monotonic()
        self.w.audio.size_since_start = 3200
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.w.audio.frames.return_value = [(-20.0, -26.0)] * voice.FramePacer.PREBUFFER
        self.assertTrue(self.w.tick())  # first block: buffered
        self.w.pacer.clock -= 2 * voice.FramePacer.FRAME  # 50 ms later
        self.w.audio.frames.return_value = []
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'record')
        self.w.audio.stop.assert_not_called()
        self.assertEqual(list(self.w.meter.history), [-20.0, -20.0])  # meter keeps sampling in the background

    def test_focus_loss_drops_half_finished_key_action(self):
        self.w.pending_action = (65, 'start', voice.Gdk.KEY_space)
        self.w.held = {65}
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.assertIsNone(self.w.pending_action)
        self.w.window.is_active.return_value = True
        self.down(voice.Gdk.KEY_space)  # not mistaken for autorepeat after returning
        self.assertEqual(self.w.state, 'record')
        self.w.audio.start.assert_called_once()

    def test_pause_mode_space_pauses_and_only_enter_transcribes(self):
        self.w.space_mode = 'pause'
        space, enter = voice.Gdk.KEY_space, voice.Gdk.KEY_Return
        self.down(space)
        self.up(space)
        self.assertEqual(self.w.state, 'record')
        self.w.audio.segments = 1
        self.down(space)
        self.up(space)
        self.assertEqual(self.w.state, 'pause')
        self.w.audio.transcribe.assert_not_called()
        self.down(space)
        self.up(space)
        self.assertEqual((self.w.state, self.w.audio.start.call_count), ('record', 2))
        self.w.audio.segments = 2
        self.down(enter)
        self.up(enter)
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ANY)
        self.assertEqual(self.w.state, 'transcribe')

    def test_reset_discards_audio_and_returns_to_ready(self):
        self.w.runtime = Path('/run/test')
        old = self.w.audio
        self.w.state = 'record'
        with patch('voice.Audio') as audio:
            self.down(voice.Gdk.KEY_BackSpace)
        old.close.assert_called_once()
        audio.assert_called_once_with(Path('/run/test'))
        self.assertEqual((self.w.state, self.w.payload, self.w.audio), ('pause', None, audio.return_value))

    def test_reset_is_ignored_in_preview(self):
        self.w.runtime = Path('/run/test')
        self.w.state = 'preview'
        with patch('voice.Audio') as audio:
            self.w.reset()
        audio.assert_not_called()

    def wave_run(self, silence_db, speech_dbs, seed=1):
        import random
        rnd = random.Random(seed)
        meter = voice.LevelMeter()
        silence = [meter.push(silence_db + rnd.uniform(-3, 3)) for _ in range(40)]
        # Words with short gaps back to the room level, like counting to ten.
        speech = [meter.push(rnd.choice(speech_dbs) if (i // 4) % 3 else silence_db) for i in range(120)]
        return silence, speech

    def test_wave_hides_room_noise_and_follows_speech(self):
        # Two real USB condenser mic measurements: low gain (-50/-37/-7) and high gain (-38/-20/-9 dBFS).
        for silence_db, speech_dbs in ((-50.5, (-42, -36, -30, -24, -7)), (-37.6, (-30, -24, -20, -14, -9))):
            with self.subTest(silence=silence_db):
                silence, speech = self.wave_run(silence_db, speech_dbs)
                self.assertLess(max(silence[10:]), 0.25)  # room noise after 0.5 s
                self.assertGreater(max(speech), 0.95)
                self.assertGreater(sum(v > 0.3 for v in speech) / len(speech), 0.35)  # visibly moving
                self.assertLess(sum(v > 0.95 for v in speech) / len(speech), 0.35)  # not stuck at full

    def test_recording_state_turns_live_with_first_audio(self):
        self.w.space_mode = 'pause'
        self.w.audio.started = voice.time.monotonic()
        self.w.audio.size_since_start = 0
        self.down(voice.Gdk.KEY_space)
        self.assertFalse(self.w.capture_live)
        self.assertTrue(self.w.tick())
        self.assertFalse(self.w.capture_live)
        self.w.audio.size_since_start = 3200
        self.assertTrue(self.w.tick())
        self.assertTrue(self.w.capture_live)
        self.w.status.set_text.assert_called_with('')  # the pulsing live dot replaces the words
        self.assertEqual(self.w.dot_mode, 'live')

    def test_muted_microphone_is_reported_and_cleared(self):
        self.w.detail = Mock()
        self.w.quiet_ticks, self.w.recording_hint = 0, 'Space pausiert'
        for _ in range(voice.MUTED_TICKS):
            self.w.check_muted(-84.0)
        self.assertIn('stummgeschaltet', self.w.detail.set_text.call_args[0][0])
        self.w.detail.get_text.return_value = 'Kaum Signal · Mikrofon stummgeschaltet oder Gain auf null?'
        self.w.check_muted(-30.0)
        self.w.detail.set_text.assert_called_with('Space pausiert')

    def test_push_to_talk_pauses_when_focus_is_lost(self):
        self.w.space_mode = 'hold'
        self.w.audio.stop.return_value = True
        self.w.audio.segments = 1
        self.down(voice.Gdk.KEY_space)
        self.assertEqual(self.w.state, 'record')
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.w.audio.stop.assert_called_once()
        self.assertEqual(self.w.state, 'pause')  # microphone off, recorded part kept

    def test_keys_right_after_the_window_appears_are_ignored(self):
        self.w.active_once = False
        self.w.window.is_active.return_value = True
        self.w.focus_changed()
        self.down(voice.Gdk.KEY_space)  # still typing into the terminal
        self.w.audio.start.assert_not_called()
        self.w.activated_at -= voice.ACTIVATION_GRACE
        self.up(voice.Gdk.KEY_space)
        self.down(voice.Gdk.KEY_space)
        self.w.audio.start.assert_called_once()

    def test_unexpected_error_stops_audio_instead_of_killing_the_watchdog(self):
        self.w.state = 'record'
        self.w.audio.started = voice.time.monotonic()
        self.w.audio.check_capture.side_effect = TypeError('boom')
        self.w.hint = Mock()
        self.assertTrue(self.w.tick())  # timer keeps running
        self.assertEqual(self.w.state, 'error')
        self.assertIsNone(self.w.audio)  # recorder closed

    def test_child_processes_get_a_file_size_limit(self):
        cmd = backend.limited(['/usr/bin/bwrap', 'x'], backend.ENGINE_FILE_LIMIT)
        self.assertEqual(cmd[:3], ['/usr/bin/prlimit', f'--fsize={backend.ENGINE_FILE_LIMIT}', '--'])

    def test_device_names_cannot_spoof_with_control_or_bidi_characters(self):
        self.assertEqual(backend.display_text('Evil\u202eBSU · tsaCdauQ\x07'), 'EvilBSU · tsaCdauQ')
        self.assertEqual(backend.display_text(None), '')
        self.assertEqual(len(backend.display_text('x' * 500)), 120)

    def test_failing_segment_keeps_earlier_segments(self):
        self.w.space_mode = 'pause'
        self.w.audio.segments = 2
        self.w.audio.size = 32000 * 20
        self.down(voice.Gdk.KEY_space)
        self.w.audio.started = voice.time.monotonic()
        self.w.audio.check_capture.side_effect = backend.VoiceError('Mikrofon liefert keine Daten mehr (getrennt?).')
        self.assertTrue(self.w.tick())
        self.w.audio.abort_segment.assert_called_once()
        self.assertEqual(self.w.state, 'pause')  # not 'error': 20 s of earlier dictation survive
        self.w.audio.check_capture.side_effect = None
        self.down(voice.Gdk.KEY_Return)
        self.up(voice.Gdk.KEY_Return)
        self.w.audio.transcribe.assert_called_once()

    def test_limit_pauses_instead_of_discarding(self):
        self.w.state = 'record'
        self.w.audio.segments = 3
        self.w.audio.stop.return_value = True
        self.w.audio.size = backend.MAX_AUDIO
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'pause')
        self.w.audio.close.assert_not_called()
        self.assertIsNone(self.w.deadline)  # paused work is never dropped by a timeout

    def test_backspace_asks_before_discarding_long_recordings(self):
        self.w.runtime = Path('/run/test')
        self.w.audio.size = 32000 * 45  # 45 s
        old = self.w.audio
        with patch('voice.Audio'):
            self.down(voice.Gdk.KEY_BackSpace)
            self.up(voice.Gdk.KEY_BackSpace)
            old.close.assert_not_called()
            self.assertIn('noch einmal', self.w.detail.set_text.call_args[0][0])
            self.down(voice.Gdk.KEY_BackSpace)
        old.close.assert_called_once()

    def test_fallback_microphone_is_shown_in_the_recording_card(self):
        self.w.space_mode = 'pause'
        def mic():
            self.w.microphone_note = 'Gewähltes Mikrofon nicht verbunden · Systemstandard wird genutzt: Laptop · Intern'
            return 'alsa_input.laptop'
        self.w.microphone = mic
        self.down(voice.Gdk.KEY_space)
        self.assertIn('nicht verbunden', self.w.recording_hint)

    def test_recording_uses_resolved_microphone(self):
        self.w.space_mode = 'pause'
        self.down(voice.Gdk.KEY_space)
        self.w.audio.start.assert_called_once_with('test-mic')

    @staticmethod
    def pipewire(default='alsa_input.usb-mic', bluetooth_source=False, bluetooth_idle=False):
        """Shape of real `pw-dump` output (trimmed to the fields VOX reads)."""
        objects = [
            {'id': 45, 'type': 'PipeWire:Interface:Device', 'info': {'props': {
                'device.description': 'HD Audio Controller', 'device.bus': 'pci', 'device.api': 'alsa'}}},
            {'id': 107, 'type': 'PipeWire:Interface:Device', 'info': {'props': {
                'device.description': 'USB Mic', 'device.bus': 'usb', 'device.api': 'alsa'}}},
            {'id': 60, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Source', 'node.name': 'alsa_input.pci-mic1', 'device.id': 45,
                'node.description': 'HD Audio Controller Digital Microphone', 'priority.session': 2000}}},
            {'id': 111, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Source', 'node.name': 'alsa_input.usb-mic', 'device.id': 107,
                'node.description': 'USB Mic Analoges Stereo', 'priority.session': 2109}}},
            {'id': 70, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Sink', 'node.name': 'alsa_output.hdmi', 'node.description': 'HDMI'}}},
            {'id': 0, 'type': 'PipeWire:Interface:Metadata', 'props': {'metadata.name': 'default'},
             'metadata': [{'key': 'default.audio.source', 'value': {'name': default}}]},
        ]
        if bluetooth_source or bluetooth_idle:
            objects.append({'id': 200, 'type': 'PipeWire:Interface:Device', 'info': {
                'props': {'device.description': 'BT Headset', 'device.api': 'bluez5', 'device.bus': 'bluetooth'},
                'params': {'EnumProfile': [{'name': 'a2dp-sink', 'available': 'yes'},
                                           {'name': 'headset-head-unit', 'available': 'yes'}]}}})
        if bluetooth_source:
            objects.append({'id': 201, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Source', 'node.name': 'bluez_input.02_00_00_00_00_01.0', 'device.id': 200,
                'node.description': 'BT Headset', 'priority.session': 2010}}})
        return objects

    def test_inventory_uses_system_names_and_connection_type(self):
        inv = backend.parse_inventory(self.pipewire())
        self.assertEqual([m.title for m in inv.microphones],
                         ['HD Audio Controller Digital Microphone · Intern', 'USB Mic Analoges Stereo · USB'])
        self.assertEqual(inv.default, 'alsa_input.usb-mic')
        self.assertEqual(inv.idle_headsets, [])

    def test_bluetooth_headset_is_detected_with_and_without_active_microphone(self):
        active = backend.parse_inventory(self.pipewire(bluetooth_source=True))
        self.assertIn('BT Headset · Bluetooth', [m.title for m in active.microphones])
        self.assertEqual(active.idle_headsets, [])
        idle = backend.parse_inventory(self.pipewire(bluetooth_idle=True))
        self.assertNotIn('bluetooth', [m.kind for m in idle.microphones])
        self.assertEqual(len(idle.idle_headsets), 1)
        self.assertIn('Profil „Headset“', idle.idle_headsets[0])

    def test_bluetooth_headset_with_voice_profile_disabled_in_system(self):
        # Headset whose WirePlumber config allows only A2DP (bluez5.roles), no HFP/HSP.
        objects = self.pipewire() + [{'id': 139, 'type': 'PipeWire:Interface:Device', 'info': {
            'props': {'device.description': 'BT Headset', 'device.api': 'bluez5', 'device.bus': 'bluetooth',
                      'device.form-factor': 'headset'},
            'params': {'EnumProfile': [{'name': 'off', 'available': 'yes'}, {'name': 'a2dp-sink', 'available': 'yes'}]}}}]
        inv = backend.parse_inventory(objects)
        self.assertNotIn('bluetooth', [m.kind for m in inv.microphones])
        self.assertEqual(len(inv.idle_headsets), 1)
        self.assertIn('im System deaktiviert', inv.idle_headsets[0])

    def test_auto_follows_system_default_then_priority(self):
        inv = backend.parse_inventory(self.pipewire(default='alsa_input.pci-mic1'))
        self.assertEqual(backend.resolve_microphone('auto', inv)[0].name, 'alsa_input.pci-mic1')
        unplugged = backend.parse_inventory(self.pipewire(default='alsa_input.gone'))
        self.assertEqual(backend.resolve_microphone('auto', unplugged)[0].name, 'alsa_input.usb-mic')

    def test_fixed_microphone_falls_back_when_disconnected(self):
        inv = backend.parse_inventory(self.pipewire(default='alsa_input.pci-mic1'))
        self.assertEqual(backend.resolve_microphone('alsa_input.usb-mic', inv),
                         (inv.find('alsa_input.usb-mic'), None))
        mic, note = backend.resolve_microphone('bluez_input.gone', inv)
        self.assertEqual(mic.name, 'alsa_input.pci-mic1')
        self.assertIn('nicht verbunden', note)
        with self.assertRaisesRegex(backend.VoiceError, 'Kein Mikrofon'):
            backend.resolve_microphone('auto', backend.AudioInventory())

    def test_inventory_rejects_hostile_or_malformed_data(self):
        hostile = self.pipewire() + [
            {'id': 300, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Source', 'node.name': 'evil; rm -rf ~', 'node.description': 'x'}}},
            {'id': 301, 'type': 'PipeWire:Interface:Node', 'info': {'props': {
                'media.class': 'Audio/Source', 'node.name': 'alsa_input.long', 'node.description': 'A\n' * 500}}},
            'garbage', {'type': 'PipeWire:Interface:Node', 'info': 'x'},
        ]
        inv = backend.parse_inventory(hostile)
        self.assertNotIn('evil; rm -rf ~', [m.name for m in inv.microphones])
        self.assertLessEqual(max(len(m.label) for m in inv.microphones), 120)
        self.assertNotIn('\n', ''.join(m.label for m in inv.microphones))
        self.assertEqual(backend.parse_inventory({'not': 'a list'}).microphones, [])
        with patch('backend.subprocess.check_output', side_effect=OSError):
            self.assertEqual(backend.audio_inventory().microphones, [])
        with self.assertRaisesRegex(backend.VoiceError, 'Mikrofonname'):
            backend.Audio.start(Mock(proc=None, out=None), 'bad name')

    def test_mic_test_traffic_light(self):
        import settings_window
        v = settings_window.verdict
        # (sample peak, loudest voice RMS, room noise RMS)
        self.assertEqual(v(-84, -95, -95)[1], 'red')      # muted
        self.assertEqual(v(-40, -58, -60)[1], 'idle')     # only room noise: peaks of noise are not speech
        self.assertEqual(v(-38, -50, -65)[1], 'amber')    # speech, but quiet
        self.assertEqual(v(-12, -22, -60)[1], 'green')
        self.assertEqual(v(-2, -14, -60)[1], 'green')     # loud plosive is not clipping
        self.assertEqual(v(-0.2, -10, -60)[1], 'red')     # real clipping

    def test_space_mode_is_saved(self):
        self.w.space_hint = Mock()
        with patch('voice.save_settings') as save:
            self.w.on_space_mode(Mock(), 'pause')
        save.assert_called_once_with(space_mode='pause')
        self.w.space_hint.set_text.assert_called_once_with(i18n.t('hint.pause'))

    def test_fertig_button_stops_and_transcribes_like_enter(self):
        self.w.space_mode = 'pause'
        self.w.transcribe = Mock()
        self.down(voice.Gdk.KEY_space)
        self.up(voice.Gdk.KEY_space)
        self.assertEqual(self.w.state, 'record')
        self.w.audio.stop.return_value = True
        self.w.audio.segments = 1
        self.w.click_done()
        self.w.audio.stop.assert_called_once()
        self.w.transcribe.assert_called_once()

    def test_fertig_button_without_audio_does_nothing(self):
        self.w.transcribe = Mock()
        self.w.click_done()
        self.w.transcribe.assert_not_called()
        self.w.audio.start.assert_not_called()

    def test_pill_record_button_toggles_and_respects_pending_keys(self):
        self.w.click_record()
        self.assertEqual(self.w.state, 'record')
        self.w.audio.start.assert_called_once_with('test-mic')
        self.w.click_record()
        self.assertEqual(self.w.state, 'pause')
        self.w.pending_action = (1, 'start', voice.Gdk.KEY_space)
        self.w.click_record()
        self.assertEqual(self.w.state, 'pause')  # a key action in flight wins over the mouse

    def test_p_toggles_view_in_every_state_but_never_starts_audio(self):
        self.w.toggle_view = Mock()
        self.w.state = 'transcribe'
        self.down(voice.Gdk.KEY_p)
        self.w.toggle_view.assert_called_once_with()
        self.w.audio.start.assert_not_called()

    def test_layer_position_stays_on_screen(self):
        self.assertEqual(voice.layer_margin(0.5, 2560, 600), 980)
        self.assertEqual(voice.layer_margin(0.0, 2560, 600), voice.LAYER_EDGE)
        self.assertEqual(voice.layer_margin(1.0, 2560, 600), 2560 - 600 - voice.LAYER_EDGE)
        self.assertEqual(voice.layer_margin(0.5, 500, 600), 0)  # wider than the screen: no negative margin
        self.assertEqual(voice.drag_margin(400, 120, 2560, 600), 520)
        self.assertEqual(voice.drag_margin(400, -900, 2560, 600), voice.LAYER_EDGE)
        self.assertEqual(voice.drag_margin(1900, 500, 2560, 600), 2560 - 600 - voice.LAYER_EDGE)

    def test_saved_position_is_validated(self):
        for saved, expected in ((0.25, 0.25), ('x', 0.5), (7, 0.5), (None, 0.5), (True, 0.5)):
            with patch('voice.load_settings', return_value={'position': saved}):
                w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
            self.assertEqual(w.position, expected, saved)
            w.window.destroy()

    def test_input_is_ignored_until_the_layer_is_visible(self):
        self.w.shown_at = None
        self.down(voice.Gdk.KEY_space)
        self.w.click_record()
        self.w.audio.start.assert_not_called()
        self.w.shown_at = voice.time.monotonic()  # just appeared: grace period
        self.w.click_record()
        self.w.audio.start.assert_not_called()

    def test_hold_mode_recording_started_by_click_stops_on_space_and_focus_loss(self):
        self.w.space_mode = 'hold'
        self.w.click_record()
        self.assertEqual(self.w.state, 'record')
        self.down(voice.Gdk.KEY_space)
        self.assertEqual(self.w.state, 'pause')
        self.up(voice.Gdk.KEY_space)
        self.w.click_record()
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.assertEqual(self.w.state, 'pause')

    def test_escape_and_parent_eof(self):
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.exit_code, 1)
        self.w.state = 'record'
        self.w.parent_alive.return_value = False
        self.assertFalse(self.w.tick())
        self.assertEqual(self.w.exit_code, 1)



class UiTests(unittest.TestCase):
    """Real GTK widgets (fallback window, no layer shell, no microphone)."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
        self.w.audio = SimpleNamespace(segments=0, size=0)

    def tearDown(self):
        self.w.window.destroy()

    def test_standalone_preview_after_real_transcript(self):
        # Without an agent the transcript closes the real audio file, then the preview shows the length.
        audio = backend.Audio(backend.runtime_dir())
        audio.wav.write(bytes(32000))
        audio.close()
        self.w.args.host = None
        self.w.audio = audio
        self.w.state, self.w.payload = 'transcribe', 'Hallo Welt'
        self.w.parent_alive = lambda: True
        self.w.held = set()
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'preview')

    def test_wrong_types_in_settings_fall_back_to_defaults(self):
        broken = {'space_mode': [], 'placement': {}, 'microphone': 7, 'start_view': ['pill'], 'gpu': True}
        voice.SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        voice.SETTINGS.write_text(json.dumps(broken))
        self.addCleanup(voice.SETTINGS.unlink, missing_ok=True)
        settings = voice.load_settings()
        self.assertEqual(settings, {'gpu': True})
        with patch('voice.load_settings', return_value=settings):
            w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
        try:
            self.assertEqual(w.space_mode, voice.DEFAULT_MODE)
        finally:
            w.window.destroy()

    def test_backspace_discards_a_finished_text_while_keys_are_held(self):
        audio = backend.Audio(backend.runtime_dir())
        audio.wav.write(bytes(32000))
        audio.close()  # the transcript closed the file
        self.w.audio, self.w.runtime = audio, backend.runtime_dir()
        self.w.state, self.w.payload = 'transcribe', 'Hallo Welt'
        self.w.request_reset()
        self.assertIsNone(self.w.payload)
        self.assertNotEqual(self.w.state, 'transcribe')

    def test_ready_state_runs_no_frame_clock_callbacks(self):
        self.w.present_state('Bereit', '', '')
        self.assertEqual(self.w.meter.drawn, {})
        self.assertEqual(self.w.dot_ticks, set())
        self.w.meter.push(-20.0)
        self.assertEqual(set(self.w.meter.drawn), {self.w.wave, self.w.pill_wave})

    def test_state_matrix(self):
        w = self.w
        w.state = 'pause'
        w.present_state('Bereit', '', '')
        self.assertFalse(w.done_button.get_sensitive())  # nothing recorded yet
        self.assertTrue(w.settings_button.get_sensitive())
        self.assertEqual(w.dot_mode, 'idle')
        w.state, w.capture_live, w.audio.segments = 'record', True, 1
        w.present_state('Aufnahme', '', '', 'recording')
        self.assertTrue(w.done_button.get_sensitive())
        self.assertTrue(w.pill_done.get_sensitive())
        self.assertFalse(w.settings_button.get_sensitive())
        self.assertFalse(w.mode_selector.get_sensitive())
        self.assertEqual(w.dot_mode, 'live')
        self.assertEqual(w.record_button.get_icon_name(), 'media-playback-pause-symbolic')
        w.state = 'transcribe'
        w.present_state('Verarbeitung', 'Wird transkribiert', '', 'processing')
        self.assertFalse(w.done_button.get_sensitive())
        self.assertFalse(w.record_button.get_sensitive())
        self.assertEqual(w.wave_stack.get_visible_child_name(), 'progress')
        self.assertEqual(w.dot_mode, 'processing')

    def test_view_toggle_and_its_limits(self):
        w = self.w
        w.toggle_view()
        self.assertEqual(w.views.get_visible_child_name(), 'pill')
        self.assertTrue(w.window.has_css_class('pill'))
        w.state = 'error'
        w.present_state('Fehler', 'Nichts eingefügt', 'x', 'failed')
        self.assertEqual(w.view, 'studio')  # details only fit the studio
        self.assertFalse(w.window.has_css_class('pill'))
        w.state = 'preview'
        w.toggle_view()
        self.assertEqual(w.view, 'studio')

    def test_record_button_is_red_only_while_it_starts_a_recording(self):
        w = self.w
        w.audio = SimpleNamespace(segments=0, size=0, stop=Mock(return_value=False))
        w.present_state('Bereit', '', '')
        for button in (w.record_button, w.studio_record):
            self.assertTrue(button.has_css_class('voice-rec'))
        w.state = 'record'
        w.present_state('Aufnahme', '', '', 'recording')
        for button in (w.record_button, w.studio_record):
            self.assertFalse(button.has_css_class('voice-rec'))  # pause icon stays neutral

    def test_start_view_comes_from_settings(self):
        for stored, expected in (({'start_view': 'pill'}, 'pill'), ({'start_view': 'bogus'}, 'studio'),
                                 ({'start_view': ['pill']}, 'studio'), ({}, 'studio')):
            with patch('voice.load_settings', return_value=stored):
                w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
            try:
                self.assertEqual(w.view, expected, stored)
                self.assertEqual(w.views.get_visible_child_name(), expected)
            finally:
                w.window.destroy()

    def test_own_view_icons_exist_and_are_installed(self):
        here = Path(voice.__file__).parent
        install = (here / 'install.sh').read_text()
        for name in ('whisptastic-mini-symbolic', 'whisptastic-expand-symbolic'):
            self.assertTrue((here / 'icons' / f'{name}.svg').is_file())
            self.assertIn(f'icons/{name}.svg', install)
            self.assertTrue(voice.Gtk.IconTheme.get_for_display(self.w.window.get_display()).has_icon(name))

    def test_warnings_leave_the_pill_once_per_kind(self):
        w = self.w
        w.toggle_view('pill')
        w.warn('Noch 00:59 bis zur Maximallänge', 'limit')
        self.assertEqual(w.view, 'studio')
        w.toggle_view('pill')
        w.warn('Noch 00:58 bis zur Maximallänge', 'limit')
        self.assertEqual(w.view, 'pill')  # the user went back on purpose
        w.warn('', 'microphone')
        self.assertEqual(w.view, 'pill')  # no text, no jump

    def test_p_is_ignored_in_preview(self):
        self.w.state, self.w.shown_at = 'preview', 0.0
        self.w.toggle_view = Mock()
        self.w.press(None, voice.Gdk.KEY_p, 33, 0)
        self.w.toggle_view.assert_not_called()

    def test_drag_saves_only_after_movement(self):
        w = self.w
        w.margin, w.span = (400, 28), (2560, 1396)
        with patch('voice.save_settings') as save, patch.object(w, 'layer_size', return_value=(600, 400)):
            w.drag_begin(None, 0, 0)
            w.drag_end()
            save.assert_not_called()
            w.drag_begin(None, 0, 0)
            w.margin = (520, 300)
            w.drag_end()
            save.assert_called_once_with(position=round(820 / 2560, 4), lift=round(300 / 1396, 4),
                                         placement='last')

    def test_dragging_away_from_a_fixed_spot_switches_to_last_position(self):
        w = self.w
        w.placement, w.margin, w.span = 'top', (980, 900), (2560, 1396)
        with patch('voice.save_settings') as save, patch.object(w, 'layer_size', return_value=(600, 400)):
            w.drag_begin(None, 0, 0)
            w.margin = (700, 600)
            w.drag_end()
        self.assertEqual(w.placement, 'last')
        self.assertEqual(save.call_args.kwargs['placement'], 'last')

    def test_shaky_click_keeps_a_fixed_spot(self):
        w = self.w
        w.placement, w.margin, w.span = 'bottom', (980, 28), (2560, 1396)
        with patch('voice.save_settings') as save, patch.object(w, 'layer_size', return_value=(600, 400)), \
                patch.object(voice, 'LayerShell', Mock()):
            w.drag_begin(None, 0, 0)
            w.margin = (982, 31)
            w.drag_end()
        save.assert_not_called()
        self.assertEqual(w.placement, 'bottom')
        self.assertEqual(w.margin, (980, 28))

    def test_top_waits_for_the_measured_free_height(self):
        w = self.w
        w.layered, w.placement, w.free_height = True, 'top', None
        with patch.object(w, 'area', return_value=(2560, 1440)), \
                patch.object(w, 'layer_size', return_value=(600, 400)), patch.object(voice, 'LayerShell', Mock()):
            w.place()
            self.assertEqual(w.margin[1], voice.LAYER_BOTTOM)  # bottom until the panels are known
            w.free_height = 1396
            w.place()
            self.assertEqual(w.margin[1], 1440 - 400 - voice.LAYER_BOTTOM)

    def test_placements(self):
        area, size = (2560, 1396), (600, 400)
        centre = voice.layer_margin(0.5, 2560, 600)
        self.assertEqual(voice.placed_margin('bottom', 0.1, 0.9, area, size), (centre, voice.LAYER_BOTTOM))
        self.assertEqual(voice.placed_margin('top', 0.1, 0.9, area, size),
                         (centre, 1396 - 400 - voice.LAYER_BOTTOM))  # same gap to the top edge
        self.assertEqual(voice.placed_margin('center', 0.1, 0.9, area, size), (centre, (1396 - 400) // 2))
        self.assertEqual(voice.placed_margin('last', 0.25, 0.5, area, size),
                         (voice.layer_margin(0.25, 2560, 600), 698))
        self.assertEqual(voice.placed_margin('last', 0.5, None, area, size), (centre, voice.LAYER_BOTTOM))

    def test_placement_setting_is_validated(self):
        for stored, expected in (({'placement': 'top'}, 'top'), ({'placement': 'left'}, 'last'),
                                 ({'placement': 3}, 'last'), ({'placement': []}, 'last'), ({}, 'last')):
            with patch('voice.load_settings', return_value=stored):
                w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
            try:
                self.assertEqual(w.placement, expected, stored)
            finally:
                w.window.destroy()

    def test_drag_moves_freely_in_both_directions_and_stays_on_screen(self):
        w = self.w
        w.span, w.committed, w.margin = (2560, 1396), (400, 28), (400, 28)
        with patch.object(w, 'layer_size', return_value=(600, 400)), \
                patch.object(voice, 'LayerShell', Mock()):
            w.drag_update(None, 100, -300)  # right and up
            self.assertEqual(w.margin, (500, 328))
            w.drag_update(None, -5000, 5000)  # far left and down: clamped
            self.assertEqual(w.margin, (voice.LAYER_EDGE, voice.LAYER_EDGE))
            w.drag_update(None, 0, -5000)  # far up: below the top edge
            self.assertEqual(w.margin[1], 1396 - 400 - voice.LAYER_EDGE)

    def test_saved_vertical_position_is_validated(self):
        for saved, expected in ((0.3, 0.3), (2, None), ('x', None), (False, None)):
            with patch('voice.load_settings', return_value={'lift': saved}):
                w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
            self.assertEqual(w.lift, expected, saved)
            w.window.destroy()

    def test_first_placement_gives_up_and_shows(self):
        w = self.w
        w.layered = True
        w.window.set_opacity(0)
        with patch.object(w, 'place', return_value=False):
            results = [w.place_first() for _ in range(voice.PLACE_TRIES)]
        self.assertTrue(all(results[:-1]))
        self.assertFalse(results[-1])
        self.assertEqual(w.window.get_opacity(), 1)
        self.assertIsNotNone(w.shown_at)

    def test_language_switch_is_live(self):
        w = self.w
        w.state = 'pause'
        try:
            with patch.object(w, 'microphone'):
                w.set_language('en')
            self.assertEqual(w.mode_buttons['tap'].get_label(), 'Space finishes')
            self.assertEqual(w.kicker.get_text(), 'READY')
            self.assertEqual(w.done_button.get_tooltip_text(), 'Done (Enter)')
        finally:
            i18n.set_language('de')

    @unittest.skipUnless(hasattr(voice.Gtk, 'InterfaceColorScheme'), 'GTK older than 4.20 has no colour scheme setting')
    def test_css_follows_the_system_colour_scheme(self):
        provider = voice.STYLE[0]
        settings = voice.Gtk.Settings.get_default()
        before = settings.props.gtk_interface_color_scheme
        try:
            settings.props.gtk_interface_color_scheme = voice.Gtk.InterfaceColorScheme.LIGHT
            self.assertEqual(provider.props.prefers_color_scheme, voice.Gtk.InterfaceColorScheme.LIGHT)
            self.assertEqual(voice.theme(), 'light')
            settings.props.gtk_interface_color_scheme = voice.Gtk.InterfaceColorScheme.DARK
            self.assertEqual(provider.props.prefers_color_scheme, voice.Gtk.InterfaceColorScheme.DARK)
            self.assertEqual(voice.theme(), 'dark')
        finally:
            settings.props.gtk_interface_color_scheme = before


def load_claude_editor():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    loader = SourceFileLoader('claude_editor', str(Path(__file__).with_name('agent-editor')))
    module = module_from_spec(spec_from_loader('claude_editor', loader))
    loader.exec_module(module)
    return module


def sound_module():
    import sound
    return sound


class SettingsWindowTests(unittest.TestCase):
    """The settings window with real GTK widgets; the microphone is never opened."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
        import settings_window
        self.sw = settings_window
        # Fixed example hardware, so every test machine shows the same rows and limits (8 threads).
        example = backend.Hardware('Example CPU', 4, 8, 8, ['Example GPU'], 'Example GPU', True)
        with patch('settings_window.audio_inventory', return_value=backend.AudioInventory()), \
                patch('settings_window.hardware', return_value=example), \
                patch('voice.load_settings', return_value={}):
            self.s = settings_window.SettingsWindow(self.w)

    def tearDown(self):
        self.s.close(show_main=False)
        self.w.window.destroy()

    def widgets(self, widget):
        yield widget
        child = widget.get_first_child()
        while child is not None:
            yield from self.widgets(child)
            child = child.get_next_sibling()

    def test_right_column_never_grows_past_its_width(self):
        columns = [w for w in self.widgets(self.s.window)
                   if isinstance(w, voice.Gtk.Box) and w.get_size_request()[0] == self.sw.DROPDOWN_WIDTH]
        self.assertGreaterEqual(len(columns), 10)
        for column in columns:
            minimum, natural, _b, _bn = column.measure(voice.Gtk.Orientation.HORIZONTAL, -1)
            self.assertEqual((minimum, natural), (self.sw.DROPDOWN_WIDTH, self.sw.DROPDOWN_WIDTH))

    def test_hardware_row_opens_and_closes_and_names_what_runs(self):
        s = self.s
        head = next(w for w in self.widgets(s.window) if w.has_css_class('voice-expander'))
        revealer = s.gpu.get_ancestor(voice.Gtk.Revealer)
        self.assertIs(s.threads.get_ancestor(voice.Gtk.Revealer), revealer)
        self.assertFalse(revealer.get_reveal_child())  # closed on every open
        head.emit('clicked')
        self.assertTrue(revealer.get_reveal_child())
        head.emit('clicked')
        self.assertFalse(revealer.get_reveal_child())
        with patch('voice.save_settings'):
            s.gpu.set_active(False)
            s.threads.set_value(3)
        self.assertEqual(s.hardware_sub.get_text(), i18n.t('sub.hardware_cpu', threads=3))

    def test_start_view_choice_is_saved(self):
        with patch('voice.save_settings') as save:
            self.s.view.set_selected(voice.VIEWS.index('pill'))
        save.assert_called_with(start_view='pill')

    def test_error_sound_choice_preview_and_info(self):
        s = self.s
        self.assertEqual(s.sound.get_selected(), sound_module().CHOICES.index('serious'))  # default
        labels = [s.sound.get_model().get_string(i) for i in range(s.sound.get_model().get_n_items())]
        self.assertEqual(labels, ['Aus', 'Glocke', 'Fehler', 'Fehler deutlich'])
        s.player = Mock()
        s.sound_preview.emit('clicked')
        s.player.play.assert_called_once_with('serious')
        with patch('voice.save_settings') as save:
            s.sound.set_selected(0)
        save.assert_called_with(error_sound='off')
        self.assertFalse(s.sound_preview.get_sensitive())  # nothing to hear
        with patch('voice.save_settings'):
            s.sound.set_selected(1)
        self.assertTrue(s.sound_preview.get_sensitive())
        s.sound_preview.emit('clicked')
        s.player.play.assert_called_with('bell')
        card = []
        child = s.sound_card.get_first_child()
        while child is not None:
            card.append(child)
            child = child.get_next_sibling()
        self.assertEqual(card[0].get_text(), 'Fehlerton')
        texts = []
        grid = card[2]
        child = grid.get_first_child()
        while child is not None:
            texts.append(child.get_text())
            child = child.get_next_sibling()
        self.assertTrue(any('Ocean' in text for text in texts))
        self.assertTrue(any('CC BY-SA 4.0' in text for text in texts))

    def test_dictation_key_is_recorded_and_checked(self):
        s, G = self.s, voice.Gdk
        self.assertEqual(s.key_button.get_label(), 'Meta+Leertaste')
        self.assertIn('Zusätzlich zu Strg+Alt+V', s.key_sub.get_text())
        keys = voice.Gtk.EventControllerKey()
        s.window.add_controller(keys)
        with patch('voice.save_settings') as save:
            s.record_key()
            self.assertEqual(s.key_button.get_label(), 'Taste drücken …')
            self.assertTrue(s.key(keys, G.KEY_Control_L, 37, G.ModifierType.CONTROL_MASK))  # modifier alone waits
            self.assertTrue(s.recording_key)
            with patch.object(self.sw, 'key_name', return_value='ctrl+c'):
                s.key(keys, G.KEY_c, 54, G.ModifierType.CONTROL_MASK)
            save.assert_not_called()
            self.assertIn('braucht das Terminal selbst', s.key_sub.get_text())
            s.record_key()
            with patch.object(self.sw, 'key_name', return_value='ctrl+space'):
                s.key(keys, G.KEY_space, 65, G.ModifierType.CONTROL_MASK)
            save.assert_called_with(dictation_key='ctrl+space')
            self.assertEqual(s.key_button.get_label(), 'Strg+Leertaste')
            s.record_key()
            s.key(keys, G.KEY_BackSpace, 22, 0)
            save.assert_called_with(dictation_key='')
            self.assertEqual(s.key_button.get_label(), 'Keine')
            s.record_key()
            with patch.object(s, 'close') as close:
                s.key(keys, G.KEY_Escape, 9, 0)  # cancels the recording, does not close the window
            close.assert_not_called()
            self.assertFalse(s.recording_key)

    def test_key_names_from_gdk(self):
        G = voice.Gdk
        keys = voice.Gtk.EventControllerKey()
        self.s.window.add_controller(keys)
        self.assertEqual(self.sw.key_name(keys, G.KEY_space, 0, G.ModifierType.SUPER_MASK), 'super+space')
        self.assertEqual(self.sw.key_name(keys, G.KEY_D, 0, G.ModifierType.CONTROL_MASK | G.ModifierType.SHIFT_MASK),
                         'ctrl+shift+d')
        self.assertIsNone(self.sw.key_name(keys, G.KEY_F1, 0, G.ModifierType.CONTROL_MASK))
        self.assertEqual(self.sw.key_label('ctrl+alt+v'), 'Strg+Alt+V')

    def test_dictionary_window_adds_and_removes(self):
        dictionary.PATH.unlink(missing_ok=True)
        self.addCleanup(lambda: dictionary.PATH.unlink(missing_ok=True))
        d = self.sw.DictionaryWindow(self.s)
        d.heard.set_text('Codecs')
        d.word.set_text('Codex')
        d.add()
        d.word.set_text('Claude')
        d.add()
        self.assertEqual([(h, w) for _i, h, w in d.words.entries], [('Codecs', 'Codex'), (None, 'Claude')])
        self.assertEqual(self.s.dict_sub.get_text(), '2 Einträge')
        d.word.set_text('a -> b')
        d.add()
        self.assertIn('Nicht hinzugefügt', d.status.get_text())
        dictionary.PATH.write_text(dictionary.PATH.read_text() + '# from an editor\nNeu\n')
        d.remove(d.words.entries[0][0])  # same line still there: removed, the editor's lines stay
        self.assertEqual(dictionary.PATH.read_text().count('Codecs'), 0)
        self.assertIn('# from an editor\nNeu', dictionary.PATH.read_text())
        dictionary.PATH.write_text('Anders\n')
        d.remove(d.words.entries[0][0])  # line changed outside: nothing removed, list shows the file
        self.assertEqual(dictionary.PATH.read_text(), 'Anders\n')
        self.assertEqual([(h, w) for _i, h, w in d.words.entries], [(None, 'Anders')])
        d.close()

    def test_mic_change_during_level_test_keeps_one_recorder(self):
        s = self.s
        made = []

        def fake_audio(_runtime):
            made.append(Mock())
            return made[-1]

        s.mic_choices, s.mic = ['auto'], SimpleNamespace(get_selected=lambda: 0)
        with patch('settings_window.Audio', side_effect=fake_audio), \
                patch.object(s, 'show_current_microphone', return_value='node'), patch.object(s, 'save'):
            s.test_button.set_active(True)
            s.mic_changed()
            self.assertTrue(s.test_button.get_active())  # still running, the button still says stop
            self.assertEqual(len(made), 2)
            made[0].close.assert_called_once()
            s.test_button.set_active(False)
        self.assertIsNone(s.audio)
        self.assertTrue(all(a.close.called for a in made))

    def test_level_meter_glides_and_stops_at_rest(self):
        s = self.s
        s.audio, s.level = Mock(), 0.5
        s.glide()
        self.assertIsNotNone(s.animating)
        steps = [s.animate_bars(None, None) for _ in range(40)]
        self.assertAlmostEqual(s.shown_level, 0.5)
        self.assertIsNone(s.animating)  # no display frames once it has arrived
        self.assertEqual(steps[-1], voice.GLib.SOURCE_REMOVE)
        self.assertGreater(steps.index(voice.GLib.SOURCE_REMOVE), 3)  # several frames, not one jump
        s.audio = None

    def test_hidden_until_placed_is_not_fully_transparent(self):
        """KWin reports the monitor only to a surface that shows something; at 0 the layer never got one and
        stayed bottom left on a setup with several screens."""
        self.assertGreater(voice.HIDDEN_OPACITY, 0)
        self.assertLessEqual(voice.HIDDEN_OPACITY, 0.02)

    def test_position_row_only_where_whisptastic_places_itself(self):
        self.assertFalse(hasattr(self.s, 'placement_sub'))  # fallback window: the desktop places it

    def test_position_choice_is_saved_and_applied_to_the_main_window(self):
        self.s.close(show_main=False)
        self.w.layered = True
        with patch('settings_window.audio_inventory', return_value=backend.AudioInventory()), \
                patch('voice.load_settings', return_value={}):
            self.s = self.sw.SettingsWindow(self.w)
        with patch('voice.save_settings') as save:
            self.s.placement.set_selected(voice.PLACEMENTS.index('top'))
        save.assert_called_with(placement='top')
        self.assertEqual(self.w.placement, 'top')
        self.assertEqual(self.s.placement_sub.get_text(), 'Oben in der Bildschirmmitte')

    def card_texts(self):
        texts, stack = [], [self.s.info_card]
        while stack:
            widget = stack.pop()
            if isinstance(widget, voice.Gtk.Label):
                texts.append(widget.get_text())
            child = widget.get_first_child()
            while child is not None:
                stack.append(child)
                child = child.get_next_sibling()
        return texts

    def test_info_card_for_every_installed_model_and_language(self):
        for code in i18n.LANGUAGES:
            i18n.set_language(code)
            try:
                for index, file in enumerate(self.s.models):
                    with patch('voice.save_settings'):
                        self.s.model.set_selected(index)
                    self.s.show_model_info()
                    texts = self.card_texts()
                    entry = backend.CATALOG_BY_FILE[file]
                    self.assertIn(f"{entry['name']} · {i18n.t(entry['variant'])}", texts)
                    measured = [x for x in texts if '%' in x]
                    if entry['wer'] is None:
                        self.assertEqual(measured, [])  # never invent a number
                    else:
                        self.assertEqual(len(measured), 1)
                        self.assertIn(self.sw.number(entry['wer']), measured[0])
            finally:
                i18n.set_language('de')

    def test_number_follows_language(self):
        i18n.set_language('de')
        self.assertEqual(self.sw.number(9.6), '9,6')
        self.assertEqual(self.sw.number(1234.4, 0), '1.234')
        i18n.set_language('en')
        try:
            self.assertEqual(self.sw.number(9.6), '9.6')
        finally:
            i18n.set_language('de')


class LibraryLayoutTests(unittest.TestCase):
    """Sandboxes find the system libraries on Fedora, Debian/Ubuntu and Arch layouts."""

    def setUp(self):
        import tempfile
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.root)

    def layout(self, real):
        libdir = self.root / real.lstrip('/')
        libdir.mkdir(parents=True, exist_ok=True)
        (libdir / 'ld-linux-x86-64.so.2').write_bytes(b'')
        link = self.root / 'lib64-ld'
        link.unlink(missing_ok=True)
        link.symlink_to(libdir / 'ld-linux-x86-64.so.2')
        return link, libdir

    def test_lib_dir_follows_the_real_loader(self):
        for real in ('/usr/lib64', '/usr/lib/x86_64-linux-gnu', '/usr/lib'):
            link, libdir = self.layout(real)
            self.assertEqual(backend.system_lib_dir(str(link)), libdir, real)

    def test_missing_loader_falls_back_instead_of_guessing(self):
        self.assertEqual(backend.system_lib_dir(str(self.root / 'nothing')), Path('/usr/lib64'))

    def test_cpu_sandbox_mounts_shell_libs_that_exist_and_sets_the_search_path(self):
        libdir = self.root / 'lib'
        libdir.mkdir()
        (libdir / 'libreadline.so.8').write_bytes(b'')
        with patch.object(backend, 'LIB_DIR', libdir):
            args, _ = backend.engine_base(())
            self.assertIn(str(libdir), backend.library_path().split(':'))
        self.assertIn(str(libdir / 'libreadline.so.8'), args)
        self.assertNotIn(str(libdir / 'libncursesw.so.6'), args)
        self.assertEqual(args[args.index('LD_LIBRARY_PATH') + 1], '/lib64')

    def test_tools_are_found_with_or_without_merged_usr(self):
        self.assertTrue(backend.tool('bash').is_file())
        self.assertEqual(backend.tool('does-not-exist'), Path('/usr/bin/does-not-exist'))


class LevelDisplayTests(unittest.TestCase):
    """The recorder writes 128 ms blocks (measured); the display must still move evenly and honestly."""

    def bursts(self, values, seconds=3.0):
        """Feed 25 ms frames in 128 ms bursts like pw-record and sample the pacer at 25 ms ticks."""
        pacer, now, out, sent, per_burst = voice.FramePacer(), 100.0, [], 0, 5
        next_burst = now
        while now < 100.0 + seconds:
            if now >= next_burst and sent < len(values):
                pacer.add(values[sent:sent + per_burst], now)
                sent += per_burst
                next_burst += 0.128
            out.append(pacer.take(now))
            now += 0.025
        return out

    def test_pacer_releases_frames_evenly(self):
        frames = [(-20.0, -26.0)] * 400
        ticks = self.bursts(frames, seconds=4.0)
        steady = [len(t) for t in ticks[20:]]  # after the start-up buffer
        self.assertLessEqual(max(steady), 2)
        self.assertGreater(sum(steady) / len(steady), 0.9)  # ~1 frame per 25 ms tick, no long gaps
        self.assertLessEqual(max((len(list(g)) for k, g in __import__('itertools').groupby(steady) if k == 0), default=0), 2)

    def test_pacer_buffers_only_what_the_bursts_need(self):
        """Unbuffered pw-record delivers about every 43 ms (1-2 frames per poll): playback starts after 3
        frames (75 ms) instead of the 150 ms that 128 ms blocks need."""
        pacer = voice.FramePacer()
        pacer.add([(-20.0, -26.0)] * 2, 1.0)
        self.assertEqual(pacer.take(1.0), [])
        pacer.add([(-20.0, -26.0)], 1.043)
        pacer.take(1.043)
        self.assertTrue(pacer.primed)
        slow = voice.FramePacer()
        slow.add([(-20.0, -26.0)] * 5, 1.0)
        self.assertEqual(slow.prebuffer(), voice.FramePacer.PREBUFFER)

    def test_recorder_writes_unbuffered_when_the_library_exists(self):
        with patch.object(backend, 'STDBUF_LIB', Path('/nonexistent/libstdbuf.so')):
            cmd = backend.recorder_command(Path('/tmp'), 'alsa_input.test')
        self.assertEqual(cmd[cmd.index('voice-capture') + 2], '')
        self.assertNotIn('/nonexistent/libstdbuf.so', cmd)
        lib = Path(__file__)  # any existing file stands in for the library
        with patch.object(backend, 'STDBUF_LIB', lib):
            cmd = backend.recorder_command(Path('/tmp'), 'alsa_input.test')
        self.assertEqual(cmd[cmd.index('voice-capture') + 2], str(lib))
        self.assertIn('--ro-bind', cmd[cmd.index(str(lib)) - 1:cmd.index(str(lib))])

    def test_pacer_does_not_freeze_when_audio_stops_mid_buffer(self):
        pacer = voice.FramePacer()
        pacer.add([(-20.0, -26.0)] * 5, 1.0)  # 5 frames ask for a 6-frame buffer, then nothing more arrives
        self.assertEqual(pacer.take(1.0), [])
        self.assertEqual(pacer.take(1.2), [])  # still waiting for the buffer
        self.assertEqual(pacer.take(1.4), [(-100.0, -100.0)])  # falls silent instead of waiting forever
        self.assertFalse(pacer.queue)

    def test_pacer_falls_silent_when_audio_stops(self):
        pacer = voice.FramePacer()
        pacer.add([(-20.0, -26.0)] * 6, 1.0)
        pacer.take(1.0)
        drained = sum(len(pacer.take(1.0 + i * 0.025)) for i in range(1, 12))
        self.assertEqual(drained, 6)
        self.assertEqual(pacer.take(2.0), [(-100.0, -100.0)])

    def test_pacer_catches_up_after_a_stall(self):
        pacer = voice.FramePacer()
        pacer.add([(-20.0, float(i)) for i in range(40)], 1.0)  # 1 s arrives at once
        pacer.take(1.0)
        released = pacer.take(1.025)
        self.assertEqual(len(released), 1)
        self.assertEqual(released[0][1], 40 - voice.FramePacer.MAX_QUEUE)  # oldest dropped, newest kept
        self.assertLessEqual(len(pacer.queue), voice.FramePacer.MAX_QUEUE)

    def test_continuous_speech_does_not_become_noise(self):
        import settings_window
        meter = settings_window.VoiceMeter()
        for _ in range(20):
            meter.push(-62.0)
        levels = [meter.push(-20.0) for _ in range(160)]  # 4 s without a pause
        self.assertGreater(levels[-1], 0.6)

    def test_meter_is_absolute_gated_and_smooth(self):
        import settings_window
        def settle(voice_db, noise_db=-62.0):
            meter = settings_window.VoiceMeter()
            for _ in range(40):
                meter.push(noise_db)
            values = [meter.push(voice_db) for _ in range(30)]
            return meter, values
        quiet, loud = settle(-40.0)[1][-1], settle(-15.0)[1][-1]
        self.assertGreater(loud, quiet + 0.3)  # louder voice = clearly higher bar, no auto gain
        self.assertAlmostEqual(settle(-62.0)[1][-1], 0.0)  # room noise alone: empty bar
        meter, _values = settle(-15.0)
        falling = [meter.push(-62.0) for _ in range(12)]
        drops = [a - b for a, b in zip([loud] + falling, falling)]
        self.assertLess(max(drops), 0.25)  # falls in steps instead of jumping to zero ...
        self.assertLess(falling[7], loud * 0.2)  # ... yet is nearly empty after 200 ms, not sluggish
        self.assertGreater(meter.peak, meter.level)  # peak marker holds above the falling bar


class StyleTests(unittest.TestCase):
    def test_dropdown_value_row_never_turns_blue(self):
        """Breeze paints row.activatable:hover solid blue; the value row of every drop-down must override it."""
        css = Path(voice.__file__).with_name('voice.css').read_text()
        for state in ('', ':hover', ':active', ':selected'):
            self.assertIn(f'.voice-window dropdown > button row{state}', css)


class MicrophoneMenuTests(unittest.TestCase):
    """Clicking the microphone chip opens a device menu instead of the settings window."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
        self.inventory = backend.AudioInventory(
            [backend.Microphone('usb-mic', 'USB Mic', 'usb', 1000), backend.Microphone('int-mic', 'Intern', 'internal', 500)],
            'usb-mic', [])

    def tearDown(self):
        self.w.window.destroy()

    def rows(self):
        return [self.w.mic_list.get_row_at_index(i) for i in range(len(self.w.mic_choices))]

    def test_menu_lists_auto_and_devices_with_check_on_saved(self):
        with patch('voice.audio_inventory', return_value=self.inventory), \
                patch('voice.load_settings', return_value={'microphone': 'int-mic'}):
            self.w.fill_mic_menu()
        self.assertEqual(self.w.mic_choices, ['auto', 'usb-mic', 'int-mic'])
        marks = [row.get_child().get_first_child().get_opacity() for row in self.rows()]
        self.assertEqual(marks, [0.0, 0.0, 1.0])
        self.assertIsInstance(self.w.mic_chip, voice.Gtk.MenuButton)  # a menu, not the settings window

    def test_picking_saves_the_device(self):
        self.w.state = 'pause'
        with patch('voice.audio_inventory', return_value=self.inventory), \
                patch('voice.load_settings', return_value={}):
            self.w.fill_mic_menu()
        with patch('voice.save_settings') as save, patch.object(self.w, 'microphone') as refresh:
            self.w.mic_picked(self.w.mic_list, self.rows()[2])
        save.assert_called_once_with(microphone='int-mic', microphone_title=self.inventory.find('int-mic').title)
        refresh.assert_called_once()

    def test_keys_belong_to_the_open_menu(self):
        self.w.mic_popover = Mock()
        self.w.mic_popover.get_visible.return_value = True
        with patch.object(self.w, 'finish') as finish, patch.object(self.w, 'start_recording') as start:
            self.assertTrue(self.w.press(None, voice.Gdk.KEY_Escape, 9, 0))
            self.assertFalse(self.w.press(None, voice.Gdk.KEY_space, 65, 0))
            self.assertFalse(self.w.press(None, voice.Gdk.KEY_Return, 36, 0))
        finish.assert_not_called()  # Esc closes only the menu, never the app with its recording
        start.assert_not_called()
        self.w.mic_popover.popdown.assert_called_once()

    def test_disconnected_saved_device_stays_listed(self):
        with patch('voice.audio_inventory', return_value=self.inventory), \
                patch('voice.load_settings', return_value={'microphone': 'gone', 'microphone_title': 'Headset'}):
            self.w.fill_mic_menu()
        self.assertEqual(self.w.mic_choices[-1], 'gone')

    def test_no_switch_while_recording(self):
        with patch('voice.audio_inventory', return_value=self.inventory), \
                patch('voice.load_settings', return_value={}):
            self.w.fill_mic_menu()
        self.w.state = 'record'
        with patch('voice.save_settings') as save:
            self.w.mic_picked(self.w.mic_list, self.rows()[1])
        save.assert_not_called()
        self.assertEqual(self.w.detail.get_text(), i18n.t('detail.mic_locked'))  # said, not silently ignored


class LanguageTests(unittest.TestCase):
    def tearDown(self):
        i18n.set_language('de')

    def test_every_text_exists_in_both_languages(self):
        for key, texts in i18n.STRINGS.items():
            self.assertEqual(set(texts), set(i18n.LANGUAGES), key)
            self.assertTrue(all(texts.values()), key)

    def test_switch_changes_texts_and_errors(self):
        i18n.set_language('en')
        self.assertEqual(i18n.t('mode.pause'), 'Space pauses')
        with self.assertRaises(backend.VoiceError) as caught:
            backend.clean_text(b'   ')
        self.assertIn('nothing sent', str(caught.exception))
        self.assertEqual(backend.clean_text(b'/help'), 'Dictation: /help')
        i18n.set_language('de')
        self.assertEqual(backend.clean_text(b'/help'), 'Diktat: /help')

    def test_unknown_language_falls_back_to_english(self):
        i18n.set_language('fr')
        self.assertEqual(i18n.language(), 'en')

    def test_system_language_ignores_the_c_locale_of_harnesses(self):
        with patch.dict(os.environ, {'LANG': 'C.UTF-8', 'LC_ALL': '', 'LC_MESSAGES': '', 'LANGUAGE': ''}), \
                patch.object(i18n, 'read_small', return_value=b'[Formats]\nLANG=de_DE.UTF-8\n'):
            self.assertEqual(i18n.system_language(), 'de')
        with patch.dict(os.environ, {'LANG': 'en_GB.UTF-8'}):
            self.assertEqual(i18n.system_language(), 'en')

    def test_system_language_reads_the_debian_locale_file(self):
        def read_small(path, limit):
            return b'LANG="de_DE.UTF-8"\n' if str(path) == '/etc/default/locale' else None
        with patch.dict(os.environ, {'LANG': 'C.UTF-8', 'LC_ALL': '', 'LC_MESSAGES': '', 'LANGUAGE': ''}), \
                patch.object(i18n, 'read_small', side_effect=read_small):
            self.assertEqual(i18n.system_language(), 'de')

    def test_choice_from_settings_is_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            with patch.object(i18n, 'SETTINGS', path):
                for saved, expected in (('de', 'de'), ('en', 'en'), ('auto', 'auto'), ('xx', 'auto'), (3, 'auto')):
                    path.write_text(json.dumps({'ui_language': saved}))
                    self.assertEqual(i18n.configured(), expected, saved)

    def test_unusual_settings_files_give_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            for content in ('[' * 200000 + ']' * 200000, '[1]', 'x' * (i18n.MAX_SETTINGS + 1), '\udcff'):
                path.write_text(content, errors='surrogateescape')
                self.assertEqual(i18n.read_settings(path), {})
            path.unlink()
            os.mkfifo(path)
            self.assertEqual(i18n.read_settings(path), {})  # a pipe does not block
            path.unlink()
            path.symlink_to('/dev/zero')
            self.assertEqual(i18n.read_settings(path), {})

    def test_a_pipe_as_locale_file_does_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(Path(tmp) / '.config')
            os.mkfifo(Path(tmp) / '.config/plasma-localerc')
            with patch.object(i18n.Path, 'home', return_value=Path(tmp)), \
                    patch.dict(os.environ, {'LC_ALL': '', 'LC_MESSAGES': '', 'LANG': 'de_DE.UTF-8', 'LANGUAGE': ''}):
                self.assertEqual(i18n.system_language(), 'de')  # returns at all: the pipe was skipped
                self.assertIsNone(i18n.read_small(Path(tmp) / '.config/plasma-localerc', 100))

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_harness_does_not_block_on_a_pipe_or_read_huge_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipe, huge, good = Path(tmp) / 'pipe.json', Path(tmp) / 'huge.json', Path(tmp) / 'good.json'
            os.mkfifo(pipe)
            huge.write_text('{"dictation_key": "ctrl+space", "x": "' + 'x' * i18n.MAX_SETTINGS + '"}')
            good.write_text('{"dictation_key": "ctrl+space"}')
            script = ("import('./harness.mjs').then(m => console.log(JSON.stringify(" + json.dumps(
                [str(pipe), str(huge), str(good)]) + ".map(p => m.settings(p)))))")
            out = subprocess.run(['node', '--input-type=module', '-e', script], cwd=Path(__file__).parent,
                                 capture_output=True, text=True, timeout=20, check=True).stdout
            self.assertEqual(json.loads(out), [{}, {}, {'dictation_key': 'ctrl+space'}])

    def test_mode_names_say_what_space_does(self):
        i18n.set_language('en')
        self.assertEqual([i18n.t(k) for k in voice.MODES.values()], ['Space pauses', 'Space finishes', 'Hold Space'])
        i18n.set_language('de')
        self.assertEqual([i18n.t(k) for k in voice.MODES.values()], ['Space pausiert', 'Space beendet', 'Space halten'])

class PendingTests(unittest.TestCase):
    """Hand-over from the relay to the agent's editor through a private pending file."""

    def setUp(self):
        import tempfile
        import bridge
        self.bridge = bridge
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(__import__('shutil').rmtree, self.runtime)
        for target, value in ((bridge, 'runtime_dir'),):
            p = patch.object(target, value, return_value=self.runtime)
            p.start()
            self.addCleanup(p.stop)
        self.relay_id = 'relay-0123456789abcdef'
        self.addCleanup(bridge._release)  # claims this process took, as if the editor ended
        env = patch.dict(os.environ, {'WHISPTASTIC_RELAY': self.relay_id})
        env.start()
        self.addCleanup(env.stop)

    def pending(self, text='Hallo Claude', mode=0o600, age=0):
        path = self.bridge.pending_path(self.relay_id, create=True)
        self.bridge.write_pending(path, text.encode())
        path.chmod(mode)
        if age:
            os.utime(path, (time_now() - age, time_now() - age))
        return path

    def test_pending_text_is_taken_once(self):
        path = self.pending()
        self.assertEqual(self.bridge.take_pending(), b'Hallo Claude')
        self.assertFalse(path.exists())
        self.assertIsNone(self.bridge.take_pending())
        claim = self.bridge.taking_path(path)
        self.assertTrue(claim.exists())  # claimed until the draft is written: the relay does not report done yet
        self.bridge.taken()
        self.assertEqual(list(path.parent.iterdir()), [])

    def test_file_replaced_between_open_and_claim_is_left_alone(self):
        path = self.pending()
        real_rename = os.rename

        def swap_then_rename(src, dst):
            if str(dst).endswith(self.bridge.TAKING):  # another writer replaces the file just before the claim
                self.bridge.write_pending(path, b'Neu')
                os.utime(path)
            return real_rename(src, dst)
        with patch.object(self.bridge.os, 'rename', side_effect=swap_then_rename):
            self.assertIsNone(self.bridge.take_pending())
        self.assertEqual(json.loads(path.read_bytes())['text'], 'Neu')  # not consumed, not deleted
        self.assertFalse(self.bridge.taking_path(path).exists())

    def test_text_that_could_not_be_written_is_given_back_unclaimed(self):
        path = self.pending()
        text = self.bridge.take_pending()
        self.bridge.give_back(text)
        self.assertFalse(self.bridge.taking_path(path).exists())
        self.assertEqual(json.loads(path.read_bytes())['text'], 'Hallo Claude')

    def test_folder_and_file_are_private_and_written_atomically(self):
        path = self.pending()
        self.assertEqual(oct(path.parent.stat().st_mode & 0o777), '0o700')
        self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), [path.name])  # no temp file left

    def test_text_not_requested_just_now_is_left_alone(self):
        path = self.pending(age=self.bridge.TAKE_SECONDS + 5)
        self.assertIsNone(self.bridge.take_pending())  # the user's own Ctrl+G: normal editor
        self.assertTrue(path.exists())  # the relay offers it again on the next Ctrl+Alt+V

    def test_exposed_pending_text_is_dropped(self):
        path = self.pending(mode=0o644)
        self.assertIsNone(self.bridge.take_pending())
        self.assertEqual(list(path.parent.iterdir()), [])  # neither the text nor a claim stays behind

    def test_pending_text_is_cleaned_like_a_dictation(self):
        self.pending('/clear alles')
        self.assertEqual(self.bridge.take_pending(), b'Diktat: /clear alles')

    def test_dictation_of_symbols_only_reaches_the_draft(self):
        # the window already replaced "percent" by "%" from the dictionary: the hand-over must not call it silence
        self.pending('%')
        self.assertEqual(self.bridge.take_pending(), b'%')
        self.assertEqual(self.bridge.Dictation.parse(b'{"version": 1, "text": "%"}'), b'%')
        with self.assertRaises(backend.VoiceError):
            self.bridge.Dictation.parse(b'{"version": 1, "text": " "}')
        with self.assertRaises(backend.VoiceError):
            backend.clean_text(b'[Musik] ...')  # what the engine says without speech stays an error

    def test_size_limit_counts_the_protecting_prefix(self):
        prefix = i18n.t('prefix.dictation').encode()
        fits = b'/' + b'a' * (backend.MAX_TEXT - len(prefix) - 1)
        self.assertEqual(len(backend.clean_text(fits).encode()), backend.MAX_TEXT)
        with self.assertRaises(backend.VoiceError):
            backend.clean_text(fits + b'a')  # accepted here would be rejected by the hand-over
        self.assertEqual(self.bridge.Dictation.parse(json.dumps({'version': 1, 'text': backend.clean_text(fits)})
                                                     .encode()), backend.clean_text(fits).encode())

    def test_relay_ids_are_validated(self):
        for bad in ('', '../x', 'relay-0123', 'relay-0123456789abcdeg', 'relay-0123456789abcdef/../y'):
            with self.assertRaises(backend.VoiceError, msg=bad):
                self.bridge.pending_path(bad)
            with patch.dict(os.environ, {'WHISPTASTIC_RELAY': bad}):
                self.assertIsNone(self.bridge.take_pending())

    def test_given_back_text_waits_for_the_next_key_not_for_ctrl_g(self):
        self.bridge.give_back(b'Hallo')
        path = self.bridge.pending_path(self.relay_id)
        self.assertTrue(path.exists())
        self.assertIsNone(self.bridge.take_pending())  # outside the delivery window
        self.assertTrue(path.exists())

    def test_future_timestamps_are_not_accepted(self):
        path = self.pending()
        os.utime(path, (time_now() + 60, time_now() + 60))
        self.assertIsNone(self.bridge.take_pending())

    def test_tests_never_write_into_a_real_session(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('WHISPTASTIC_RELAY')
            self.bridge.give_back(b'Hallo')  # without a relay id nothing can be stored
        self.assertEqual(list(self.runtime.iterdir()), [])

    def test_without_a_relay_nothing_is_taken(self):
        self.pending()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('WHISPTASTIC_RELAY')
            self.assertIsNone(self.bridge.take_pending())


class UserEditorTests(unittest.TestCase):
    """The user's own Ctrl+G opens the editor they had before whisptastic-agent claude/codex-voice."""

    def run_editor(self, value, available=('/usr/bin/nano', '/usr/bin/vi')):
        import bridge
        env = {'WHISPTASTIC_USER_EDITOR': value} if value is not None else {}
        with patch.dict(os.environ, env), \
                patch.object(bridge.os, 'access', side_effect=lambda p, _m: p in available), \
                patch.object(bridge.os, 'execv', side_effect=SystemExit(0)) as execv:
            if value is None:
                os.environ.pop('WHISPTASTIC_USER_EDITOR', None)
            try:
                bridge.user_editor(['/tmp/draft.md'], {'agent-editor', 'codex-editor'})
            except SystemExit:
                pass
        return execv.call_args.args if execv.called else None

    def test_user_editor_runs_through_the_shell_like_git(self):
        self.assertEqual(self.run_editor('code --wait'),
                         ('/bin/sh', ['/bin/sh', '-c', 'code --wait "$@"', 'code --wait', '/tmp/draft.md']))

    def test_whisptastic_itself_is_never_the_user_editor(self):
        args = self.run_editor('/home/x/.local/share/whisptastic/agent-editor')
        self.assertEqual(args, ('/usr/bin/nano', ['/usr/bin/nano', '--', '/tmp/draft.md']))

    def test_fallbacks_nano_then_vi(self):
        self.assertEqual(self.run_editor(None)[0], '/usr/bin/nano')
        self.assertEqual(self.run_editor('', available=('/usr/bin/vi',))[0], '/usr/bin/vi')
        import bridge
        with patch.object(bridge.os, 'access', return_value=False), patch.dict(os.environ, {'WHISPTASTIC_USER_EDITOR': ''}):
            with self.assertRaises(OSError):
                bridge.user_editor(['/tmp/draft.md'], set())


class ClaudeEditorTests(unittest.TestCase):
    """agent-editor: appends the relay's text, otherwise Ctrl+G stays Claude's normal external editor."""

    def setUp(self):
        import tempfile
        import bridge
        self.editor = load_claude_editor()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(__import__('shutil').rmtree, self.runtime)
        self.root = self.runtime / 'whisptastic-claude.test'
        self.root.mkdir(mode=0o700)
        folder = self.root / f'claude-{os.getuid()}'
        folder.mkdir(mode=0o700)
        self.draft = folder / 'claude-prompt-12345678-1234-1234-1234-123456789abc.md'
        self.draft.write_bytes(b'vorher')
        self.draft.chmod(0o600)
        for p in (patch.dict(os.environ, {'WHISPTASTIC_CLAUDE_TMP': str(self.root)}),
                  patch.object(self.editor, 'runtime_dir', return_value=self.runtime),
                  patch.object(self.editor.os, 'isatty', return_value=True),
                  patch.object(bridge, 'drop_typeahead')):
            p.start()
            self.addCleanup(p.stop)

    def main(self, argv, pending=None):
        with patch.object(self.editor.sys, 'argv', ['agent-editor', *argv]), \
                patch.object(self.editor, 'take_pending', return_value=pending), \
                patch.object(self.editor, 'user_editor', side_effect=SystemExit(0)) as user:
            try:
                code = self.editor.main()
            except SystemExit:
                code = 'user editor'
        return code, user

    def test_relay_text_is_appended_to_claudes_draft(self):
        code, user = self.main([str(self.draft)], pending=b'Hallo Claude')
        self.assertEqual(code, 0)
        self.assertEqual(self.draft.read_bytes(), b'vorher\n\nHallo Claude')
        user.assert_not_called()

    def test_claude_host_uid_folder_is_accepted(self):
        """Claude Code 2.1.341+ places prompt drafts under claude-host-<uid> inside TMPDIR."""
        folder = self.root / f'claude-host-{os.getuid()}'
        folder.mkdir(mode=0o700)
        draft = folder / self.draft.name
        draft.write_bytes(b'vorher')
        draft.chmod(0o600)
        code, user = self.main([str(draft)], pending=b'Hallo Claude 2.1.341')
        self.assertEqual(code, 0)
        self.assertEqual(draft.read_bytes(), b'vorher\n\nHallo Claude 2.1.341')
        user.assert_not_called()

    def test_own_ctrl_g_opens_the_normal_editor(self):
        code, user = self.main([str(self.draft)])
        self.assertEqual(code, 'user editor')
        self.assertEqual(user.call_args.args[0], [str(self.draft)])
        self.assertEqual(self.draft.read_bytes(), b'vorher')

    def test_tools_without_a_terminal_fail_fast_instead_of_blocking(self):
        with patch.object(self.editor.os, 'isatty', return_value=False), patch('sys.stderr'):
            code, user = self.main(['/tmp/COMMIT_EDITMSG'])
        self.assertEqual(code, 1)
        user.assert_not_called()

    def test_failed_hand_over_gives_the_text_back(self):
        with patch.dict(os.environ, {'WHISPTASTIC_CLAUDE_TMP': str(self.runtime / 'whisptastic-claude.other')}), \
                patch.object(self.editor, 'give_back') as give_back, patch('sys.stderr'):
            code, _ = self.main([str(self.draft)], pending=b'Hallo')
        self.assertEqual(code, 1)
        give_back.assert_called_once_with(b'Hallo')

    def test_agent_that_ended_meanwhile_gets_the_text_back_not_done(self):
        with patch.object(self.editor, 'fill_draft', return_value=False), \
                patch.object(self.editor, 'give_back') as give_back, patch.object(self.editor, 'taken') as taken:
            code, _ = self.main([str(self.draft)], pending=b'Hallo')
        self.assertEqual(code, 1)
        give_back.assert_called_once_with(b'Hallo')
        taken.assert_not_called()

    def test_sessions_started_before_1_7_keep_working(self):
        old_root = self.runtime / 'herdr-voice-claude.old'
        old_root.mkdir(mode=0o700)
        folder = old_root / f'claude-{os.getuid()}'
        folder.mkdir(mode=0o700)
        draft = folder / self.draft.name
        draft.write_bytes(b'alt')
        draft.chmod(0o600)
        with patch.dict(os.environ, {'HERDR_VOICE_CLAUDE_TMP': str(old_root)}):
            os.environ.pop('WHISPTASTIC_CLAUDE_TMP', None)
            code, user = self.main([str(draft)], pending=b'Hallo Claude')
        self.assertEqual(code, 0)
        self.assertEqual(draft.read_bytes(), b'alt\n\nHallo Claude')
        user.assert_not_called()
        with patch.dict(os.environ, {'HERDR_VOICE_CLAUDE_TMP': str(old_root)}):
            self.assertEqual(self.editor.draft_root_env(), str(self.root))  # the new name wins

    def test_other_documents_open_in_the_normal_editor(self):
        code, user = self.main(['/tmp/notes.md'], pending=b'Hallo')
        self.assertEqual(code, 'user editor')

    def test_foreign_prompt_file_is_refused(self):
        other = self.runtime / f'claude-{os.getuid()}'
        other.mkdir(mode=0o700)
        fake = other / self.draft.name
        fake.write_bytes(b'x')
        fake.chmod(0o600)
        with patch('sys.stderr'), patch.object(self.editor, 'give_back') as give_back:
            code, _ = self.main([str(fake)], pending=b'Hallo')
        self.assertEqual(code, 1)
        self.assertEqual(fake.read_bytes(), b'x')
        give_back.assert_called_once_with(b'Hallo')

    def test_old_herdr_binding_only_forwards_the_key(self):
        with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': 'wH:p1'}), \
                patch.object(self.editor.sys, 'argv', ['agent-editor', '--overlay']), \
                patch.object(self.editor.subprocess, 'run') as run:
            self.assertEqual(self.editor.main(), 0)
        self.assertEqual(run.call_args.args[0][1:], ['pane', 'send-keys', 'wH:p1', 'ctrl+alt+v'])
        for bad in ('wH:p1; rm -rf ~', '--help', ''):
            with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': bad}), \
                    patch.object(self.editor.sys, 'argv', ['agent-editor', '--overlay']), \
                    patch.object(self.editor.subprocess, 'run') as run:
                self.assertEqual(self.editor.main(), 1, bad)
            run.assert_not_called()


def private_env(test, base):
    """Environment for a real relay in a test: its own runtime folder (still tmpfs, as the relay demands), no desktop
    session for notifications, no relay id or multiplexer of the session the tests may run in."""
    runtime = Path(tempfile.mkdtemp(dir=backend.runtime_dir(), prefix='whisptastic-test-'))
    runtime.chmod(0o700)
    test.addCleanup(shutil.rmtree, runtime, True)
    drop = ('WHISPTASTIC_RELAY', 'DBUS_SESSION_BUS_ADDRESS', 'WAYLAND_DISPLAY', 'DISPLAY', 'TMUX', 'STY', 'ZELLIJ')
    env = {k: v for k, v in os.environ.items() if k not in drop and not k.startswith('HERDR_')}
    env.update(HOME=str(base), XDG_RUNTIME_DIR=str(runtime))
    return env


def load_relay():
    import importlib
    return importlib.import_module('relay')


class KeyFilterTests(unittest.TestCase):
    """The relay takes Ctrl+Alt+V in every encoding and passes everything else through byte for byte."""

    def feed(self, *chunks, flush=True):
        keys = load_relay().KeyFilter()
        out, presses = bytearray(), 0
        for chunk in chunks:
            o, p = keys.feed(chunk)
            out += o
            presses += p
        if flush:
            out += keys.flush()
        return bytes(out), presses

    def test_all_encodings_of_the_key(self):
        for key in (b'\x1b\x16', b'\x1b[118;7u', b'\x1b[118;7:1u', b'\x1b[118:86;7u', b'\x1b[27;7;118~',
                    b'\x1b[118;71u', b'\x1b[118;199u', b'\x1b[118;7;118u'):
            self.assertEqual(self.feed(b'ab' + key + b'cd'), (b'abcd', 1), key)

    def test_absurdly_long_numbers_pass_instead_of_ending_the_session(self):
        # Python refuses int() of more than 4300 digits: a pasted or garbled sequence must not stop the relay
        for junk in (b'\x1b[' + b'9' * 5000 + b';7u', b'\x1b[' + b'9' * 5000 + b':1:118;7u',
                     b'\x1b[118;' + b'7' * 5000 + b'u', b'\x1b[27;' + b'7' * 5000 + b';118~'):
            self.assertEqual(self.feed(junk), (junk, 0), junk[:12])

    def test_repeat_and_release_are_swallowed_without_a_second_press(self):
        self.assertEqual(self.feed(b'\x1b[118;7u\x1b[118;7:2u\x1b[118;7:3u'), (b'', 1))

    def test_other_keys_pass_unchanged(self):
        for other in (b'\x07', b'\x1b[103;5u', b'\x1bv', b'\x1bV', b'\x16', b'\x1b[118;5u', b'\x1b[118;3u',
                      b'\x1b[118;8u', b'\x1b[<0;10;5M', b'\x1b[I', b'\x1b[?1u', b'\x1b[1;5A', b'\x1bOP',
                      b'\x1b[200~', 'äöü'.encode()):
            self.assertEqual(self.feed(other), (other, 0), other)

    def test_key_split_over_reads(self):
        self.assertEqual(self.feed(b'a\x1b', b'\x16b'), (b'ab', 1))
        self.assertEqual(self.feed(b'\x1b[11', b'8;', b'7u'), (b'', 1))

    def test_lone_escape_is_held_only_until_flush(self):
        keys = load_relay().KeyFilter()
        self.assertEqual(keys.feed(b'x\x1b'), (b'x', 0))
        self.assertEqual(keys.flush(), b'\x1b')
        self.assertEqual(keys.feed(b'\x1b\x1b'), (b'\x1b', 0))  # ESC ESC: first one is not a prefix of ours
        self.assertEqual(keys.flush(), b'\x1b')

    def test_paste_is_never_interpreted(self):
        paste = b'\x1b[200~a\x1b\x16b\x1b[118;7uc\x1b[201~'
        self.assertEqual(self.feed(paste + b'\x1b\x16'), (paste, 1))
        self.assertEqual(self.feed(b'\x1b[200~a\x1b\x16', b'b\x1b[20', b'1~\x1b\x16'),
                         (b'\x1b[200~a\x1b\x16b\x1b[201~', 1))

    def test_held_escape_has_a_deadline_even_while_the_agent_prints(self):
        keys = load_relay().KeyFilter()
        keys.feed(b'\x1b')
        due = keys.deadline()
        self.assertIsNotNone(due)
        self.assertLessEqual(due - time.monotonic(), load_relay().ESCAPE_WAIT)
        self.assertEqual(keys.flush(), b'\x1b')
        self.assertIsNone(keys.deadline())

    def test_plain_escape_presses_are_counted_and_still_pass(self):
        for chunks, escapes in (((b'\x1b',), 1), ((b'x\x1b', b''), 1), ((b'\x1b\x1b',), 2), ((b'\x1b[27u',), 1),
                                ((b'\x1b[27;1u',), 1), ((b'\x1b[27;1:1u',), 1), ((b'\x1b[27;65u',), 1),
                                ((b'\x1b[27;1;27~',), 1), ((b'\x1b[27;1:3u',), 0), ((b'\x1b[27;1:2u',), 0),
                                ((b'\x1b[27;5u',), 0), ((b'\x1b[27;3;27~',), 0), ((b'\x1ba',), 0), ((b'\x1b[A',), 0),
                                ((b'\x1b[200~\x1b\x1b[27u\x1b[201~',), 0), ((b'\x1b[13;1u',), 0)):
            keys = load_relay().KeyFilter()
            out = bytearray()
            for chunk in chunks:
                out += keys.feed(chunk)[0]
            out += keys.flush()
            self.assertEqual(bytes(out), b''.join(chunks), chunks)  # Esc always reaches the agent
            self.assertEqual(keys.escapes, escapes, chunks)

    def test_enter_is_blocked_while_whisptastic_is_open(self):
        keys = load_relay().KeyFilter()
        keys.block_enter = True
        for enter in (b'\r', b'\n', b'\x1b[13u', b'\x1b[13;1:1u', b'\x1b[57414u', b'\x1b[27;1;13~', b'\x1bOM'):
            self.assertEqual(keys.feed(b'a' + enter + b'b'), (b'ab', 0), enter)
        self.assertEqual(keys.feed(b'\x1b[200~x\ry\x1b[201~'), (b'\x1b[200~x\ry\x1b[201~', 0))  # paste kept
        keys.block_enter = False
        self.assertEqual(keys.feed(b'a\r'), (b'a\r', 0))

    def test_paste_over_several_reads_keeps_its_newlines_during_dictation(self):
        keys = load_relay().KeyFilter()
        keys.block_enter = True
        a, _ = keys.feed(b'x\r\x1b[200~line1\rline2\r')
        b, _ = keys.feed(b'line3\rline4\x1b[201~\r')
        self.assertEqual(a + b, b'x\x1b[200~line1\rline2\rline3\rline4\x1b[201~')

    def test_alt_enter_is_dropped_whole_during_dictation(self):
        keys = load_relay().KeyFilter()
        keys.block_enter = True
        self.assertEqual(keys.feed(b'\x1b\r'), (b'', 0))  # no bare ESC: that would interrupt Claude

    def test_no_enter_appears_where_something_was_taken_out(self):
        """ESC, Shift+Enter, O, M in one read: with Shift+Enter dropped, the bare ESC must not turn O M into keypad
        Enter. Same for a dictation key between them. Every order of these pieces is tried, in one read and with a
        read boundary after every piece. Each write to the agent is checked on its own: bytes of different reads
        reach the agent as far apart in time as the user typed them."""
        relay = load_relay()
        pieces = (b'\x1b', b'\x1b[13;2u', b'\x1b[118;7u', b'O', b'M', b'[13u', b'\r', b'a')
        for combo in itertools.product(pieces, repeat=4):
            for reads in ((b''.join(combo),), combo):
                keys = relay.KeyFilter()
                keys.block_enter = True
                for out in [keys.feed(chunk)[0] for chunk in reads] + [keys.flush()]:
                    self.assertIsNone(relay.ENTER.search(out), (reads, out))

    def test_non_latin_layout_reports_the_base_key(self):
        self.assertEqual(self.feed(b'\x1b[1084::118;7u'), (b'', 1))
        self.assertEqual(self.feed(b'\x1b[1084::119;7u'), (b'\x1b[1084::119;7u', 0))

    def test_escape_right_before_ctrl_v_is_not_the_key(self):
        self.assertEqual(self.feed(b'\x1b\x1b\x16'), (b'\x1b\x1b\x16', 0))

    def test_overlong_csi_passes_through(self):
        junk = b'\x1b[' + b'1;' * 40
        self.assertEqual(self.feed(junk), (junk, 0))


class SettingsFileTests(unittest.TestCase):
    """settings.json is replaced atomically through a fresh private file, never through a planted one."""

    def test_save_is_private_atomic_and_never_follows_a_planted_file(self):
        base = Path(tempfile.mkdtemp(prefix='settings'))
        self.addCleanup(shutil.rmtree, base)
        path = base / 'whisptastic/settings.json'
        victim = base / 'victim.txt'
        victim.write_text('keep')
        path.parent.mkdir(mode=0o700)
        (path.parent / 'settings.tmp').symlink_to(victim)  # the fixed name before 1.12.0
        with patch.object(voice, 'SETTINGS', path), patch.object(i18n, 'SETTINGS', path):
            old = os.umask(0o022)
            try:
                voice.save_settings(view='mini')
                voice.save_settings(sound='off')
            finally:
                os.umask(old)
        self.assertEqual(victim.read_text(), 'keep')
        self.assertEqual(json.loads(path.read_text()), {'view': 'mini', 'sound': 'off'})
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ['settings.json', 'settings.tmp'])


    def test_failed_write_keeps_the_previous_file_byte_for_byte(self):
        base = Path(tempfile.mkdtemp(prefix='settings'))
        self.addCleanup(shutil.rmtree, base)
        path = base / 'whisptastic/settings.json'
        with patch.object(voice, 'SETTINGS', path), patch.object(i18n, 'SETTINGS', path):
            voice.save_settings(view='mini')
            before = path.read_bytes()

            def broken_dump(data, f, **kw):
                f.write('{"view": ')  # half written, then the disk is full
                raise OSError(28, 'No space left on device')
            with patch.object(voice.json, 'dump', side_effect=broken_dump):
                voice.save_settings(view='full')
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([p.name for p in path.parent.iterdir()], ['settings.json'])  # no temporary file left


class DictionaryTests(unittest.TestCase):
    """Personal dictionary: hints for Whisper, whole-word replacements, a file that is read and written safely."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'dictionary.txt'

    def tearDown(self):
        self.tmp.cleanup()

    def test_lines(self):
        d = dictionary.Dictionary('# comment\n\nCodex\nCodecs -> Codex\n  open   ai  ->  OpenAI \n'
                                  'x -> \n-> y\nsame -> Same\n\u200bzero\n---\n')
        self.assertEqual([(h, w) for _i, h, w in d.entries],
                         [(None, 'Codex'), ('Codecs', 'Codex'), ('open ai', 'OpenAI'), ('same', 'Same')])
        self.assertEqual(d.invalid, [6, 7, 9, 10])
        self.assertEqual(d.words(), ['Codex', 'OpenAI', 'Same'])

    def test_replacements(self):
        d = dictionary.Dictionary('Codecs -> Codex\nopen ai -> OpenAI\nopen -> Offen\nC++ -> Cpp\n'
                                  'Grüße -> Gruesse\nb -> c\na -> b\n')
        self.assertEqual(d.apply('codecs und CODECS, Codecsfoo'), 'Codex und Codex, Codecsfoo')
        self.assertEqual(d.apply('Open  AI ist open'), 'OpenAI ist Offen')  # longest first
        self.assertEqual(d.apply('ich mag C++.'), 'ich mag Cpp.')
        self.assertEqual(d.apply('viele grüße'), 'viele Gruesse')
        self.assertEqual(d.apply('a'), 'b')  # one pass: b is not replaced again by c
        self.assertEqual(d.apply('xgrüße'), 'xgrüße')  # umlauts are part of a word

    def test_replacement_may_write_only_symbols(self):
        d = dictionary.Dictionary('slash -> /\nSchrägstrich -> /\nPfeil -> =>\n/\n# -> x\nx -> #\n')
        self.assertEqual([(h, w) for _i, h, w in d.entries],
                         [('slash', '/'), ('Schrägstrich', '/'), ('Pfeil', '=>'), ('x', '#')])
        self.assertEqual(d.invalid, [4])  # a hint alone needs letters or digits, it would only confuse Whisper
        self.assertEqual(d.apply('src slash main, Schrägstrich'), 'src/main, /')
        self.assertEqual(d.apply('a Pfeil b'), 'a => b')  # only a slash joins, other symbols keep their spaces
        self.assertIsNone(d.prompt())  # symbols are no spelling hint
        words = dictionary.add('slash', '/', self.path)
        self.assertEqual([(h, w) for _i, h, w in words.entries], [('slash', '/')])
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.add('', '/', self.path)
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.add('/', 'slash', self.path)

    def test_dictated_slash_joins_its_neighbours_like_a_path(self):
        d = dictionary.Dictionary('slash -> /\nbackslash -> \\\nslash exit -> /exit\n')
        self.assertEqual(d.apply('src slash main'), 'src/main')
        self.assertEqual(d.apply('öffne docs SLASH setup.md bitte'), 'öffne docs/setup.md bitte')
        self.assertEqual(d.apply('home slash user slash code'), 'home/user/code')
        self.assertEqual(d.apply('a slash slash b'), 'a//b')
        self.assertEqual(d.apply('Users backslash Max'), 'Users\\Max')
        self.assertEqual(d.apply('Pfad: slash home, slash'), 'Pfad: /home, /')  # punctuation keeps its space
        self.assertEqual(d.apply('~ slash .config'), '~/.config')
        self.assertEqual(d.apply('slash'), '/')
        self.assertEqual(d.apply('und slash, oder'), 'und/, oder')  # only spaces go, punctuation stays
        self.assertEqual(d.apply('bitte slash exit tippen'), 'bitte /exit tippen')  # a word with letters keeps them
        self.assertEqual(d.apply('src / main'), 'src / main')  # a slash Whisper wrote itself stays as it is
        self.assertEqual(d.apply('Fertig. slash home'), 'Fertig. /home')  # a full stop ends the sentence
        self.assertEqual(d.apply('.. slash src'), '../src')  # a dot of a path does not
        self.assertEqual(d.apply('C: backslash Users'), 'C:\\Users')  # a drive letter glues
        self.assertEqual(d.apply('src slash . Dann'), 'src/ . Dann')  # a lone full stop keeps its space
        prefix = i18n.t('prefix.dictation')
        self.assertEqual(backend.clean_text(b'slash help', d), prefix + '/help')  # never a command
        self.assertEqual(backend.clean_text(b'  slash   help ', d), prefix + '/help')
        self.assertEqual(backend.clean_text(b'src slash main', d), 'src/main')
        self.assertEqual(backend.clean_text('src/main'.encode(), speech=False), 'src/main')

    def test_spoken_symbols_work_without_an_entry(self):
        d = dictionary.Dictionary('', symbols=True)
        self.assertEqual(d.apply('src slash main'), 'src/main')
        self.assertEqual(d.apply('öffne src Schrägstrich main'), 'öffne src/main')
        self.assertEqual(d.apply('Fertig. Schrägstrich home'), 'Fertig. /home')
        self.assertEqual(d.apply('src forward slash main'), 'src/main')
        self.assertEqual(d.apply('Users backslash Max'), 'Users\\Max')
        self.assertEqual(d.apply('Users umgekehrter Schrägstrich Max'), 'Users\\Max')
        self.assertEqual(d.apply('zehn Prozentzeichen'), 'zehn %')
        self.assertEqual(d.apply('setz den umgekehrten Schrägstrich'), 'setz den \\')
        self.assertEqual(d.apply('Users Back-Slash Max, Users back slash Max'), 'Users\\Max, Users\\Max')
        self.assertEqual(d.apply('das Schrägstrich-Zeichen und slash-Befehle'), 'das Schrägstrich-Zeichen und slash-Befehle')
        self.assertEqual(d.apply('Ich drücke slash'), 'Ich drücke /')  # nothing on the right: no path
        self.assertEqual(d.apply('ten percent sign'), 'ten %')
        self.assertEqual(d.apply('zehn Prozent mehr, ten percent more'), 'zehn Prozent mehr, ten percent more')
        self.assertEqual((d.entries, d.words(), d.prompt()), ([], [], None))  # no entry, no hint for Whisper
        self.assertEqual(backend.clean_text(b'slash help', d), i18n.t('prefix.dictation') + '/help')
        self.assertEqual(dictionary.Dictionary('').apply('src slash main'), 'src slash main')  # switched off

    def test_spoken_symbols_show_the_names_and_also_hear_the_variants(self):
        shown = {sign: names for sign, names, _variants in dictionary.SYMBOL_NAMES}
        self.assertEqual(shown['\\'], ('backslash', 'umgekehrter Schrägstrich'))  # what the info card lists
        heard = [h for h, _sign in dictionary.SPOKEN_SYMBOLS]
        self.assertEqual(heard, [h for _sign, names, variants in dictionary.SYMBOL_NAMES for h in names + variants])
        self.assertIn('back slash', heard)
        self.assertEqual(len(heard), len({h.casefold() for h in heard}))  # no phrase twice

    def test_own_entry_beats_a_spoken_symbol(self):
        d = dictionary.Dictionary('slash -> Slash\nCodex\n', symbols=True)
        self.assertEqual(d.apply('slash und a backslash b'), 'Slash und a\\b')
        self.assertEqual([w for _i, _h, w in d.entries], ['Slash', 'Codex'])

    def test_spoken_symbols_stay_when_the_file_is_missing_or_broken(self):
        self.assertEqual(dictionary.load(self.path, symbols=True).apply('a slash b'), 'a/b')
        self.path.write_bytes(b'\xff')
        self.assertEqual(dictionary.load(self.path, symbols=True).apply('a slash b'), 'a/b')
        self.assertEqual(dictionary.load(self.path).apply('a slash b'), 'a slash b')

    def test_dictation_uses_the_spoken_symbols_setting(self):
        with patch.object(dictionary, 'PATH', self.path):
            for stored, expected in (({}, 'a/b'), ({'spoken_symbols': True}, 'a/b'), ({'spoken_symbols': False}, 'a slash b'),
                                     ({'spoken_symbols': 'nein'}, 'a/b'), ({'spoken_symbols': 'false'}, 'a/b'),
                                     ({'spoken_symbols': 0}, 'a/b'), ({'spoken_symbols': None}, 'a/b')):
                # only true/false count, as for gpu: a hand-edited value of another type keeps the default
                with patch.object(voice, 'load_settings', return_value=stored):
                    self.assertEqual(voice.dictation_words().apply('a slash b'), expected, stored)
                    self.assertEqual(voice.spoken_symbols(stored), expected == 'a/b', stored)

    def test_read_error_after_open_still_gives_an_empty_dictionary(self):
        self.path.write_text('Codex\n')
        with patch('dictionary.os.read', side_effect=OSError(5, 'I/O error')):
            self.assertEqual(dictionary.load(self.path).entries, [])
            with self.assertRaises(dictionary.DictionaryError) as caught:  # the settings show it, never crash
                dictionary.read(self.path)
        self.assertEqual(str(caught.exception), 'dict.unreadable')

    def test_replacement_may_only_fix_capitals(self):
        d = dictionary.Dictionary('opencode -> OpenCode\nSame -> Same\n')
        self.assertEqual([(h, w) for _i, h, w in d.entries], [('opencode', 'OpenCode')])
        self.assertEqual(d.invalid, [2])  # a rule that changes nothing at all
        self.assertEqual(d.apply('opencode und OPENCODE'), 'OpenCode und OpenCode')
        dictionary.add('codex', 'Codex', self.path)
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.add('Codex', 'Codex', self.path)

    def test_prompt_is_capped_at_a_whole_word(self):
        d = dictionary.Dictionary('\n'.join(f'Wort{i:03}' for i in range(300)))
        prompt = d.prompt()
        self.assertLessEqual(len(prompt), dictionary.MAX_PROMPT)
        self.assertTrue(prompt.endswith('.'))
        self.assertTrue(all(re.fullmatch(r'Wort\d{3}', w) for w in prompt[:-1].split(', ')))
        self.assertIsNone(dictionary.Dictionary('# only a comment').prompt())

    def test_limits(self):
        d = dictionary.Dictionary('\n'.join(f'w{i}' for i in range(dictionary.MAX_ENTRIES + 3)))
        self.assertEqual(len(d.entries), dictionary.MAX_ENTRIES)
        self.assertEqual(len(d.invalid), 3)
        self.assertEqual(dictionary.Dictionary('x' * 101).entries, [])
        self.path.write_bytes(b'a' * (dictionary.MAX_BYTES + 1))
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.read(self.path)
        self.assertEqual(dictionary.load(self.path).entries, [])

    def test_only_a_regular_file_is_read(self):
        os.symlink('/dev/zero', self.path)
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.read(self.path)
        self.path.unlink()
        os.mkfifo(self.path)
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.read(self.path)  # does not block on a pipe
        self.path.unlink()
        self.path.write_bytes(b'\xff\xfe')
        with self.assertRaises(dictionary.DictionaryError):
            dictionary.read(self.path)
        self.assertEqual(dictionary.read(Path(self.tmp.name) / 'missing'), '')

    def test_add_and_remove_keep_comments_and_rights(self):
        d = dictionary.add(None, ' Codex ', self.path)
        d = dictionary.add('Codecs', 'Codex', self.path)
        text = self.path.read_text()
        self.assertTrue(text.startswith('# Whisptastic dictionary'))
        self.assertTrue(text.endswith('Codex\nCodecs -> Codex\n'))
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        for heard, word in (('x', ''), ('', '#nope'), ('a -> b', 'c'), ('same', 'same'), ('\u202e', 'x'), (None, '!!')):
            with self.assertRaises(dictionary.DictionaryError, msg=(heard, word)):
                dictionary.add(heard, word, self.path)
        index, heard, word = d.entries[0]
        d = dictionary.remove(index, d.lines[index], self.path)
        self.assertEqual([(h, w) for _i, h, w in d.entries], [('Codecs', 'Codex')])
        self.assertIn('# Whisptastic dictionary', self.path.read_text())
        self.assertIsNone(dictionary.remove(index, 'Codex', self.path))  # changed meanwhile: nothing removed
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [self.path])  # no temporary file left

    def test_ensure_creates_the_file_once(self):
        dictionary.ensure(self.path)
        self.assertTrue(self.path.read_text().startswith('#'))
        self.path.write_text('Mine\n')
        dictionary.ensure(self.path)
        self.assertEqual(self.path.read_text(), 'Mine\n')

    def test_clean_text_replaces_before_the_command_check(self):
        d = dictionary.Dictionary('slash -> /exit\nCodecs -> Codex\n')
        self.assertEqual(backend.clean_text('slash bitte'.encode(), d), i18n.t('prefix.dictation') + '/exit bitte')
        self.assertEqual(backend.clean_text(' Codecs  ist  gut '.encode(), d), 'Codex ist gut')
        self.assertEqual(backend.clean_text(b'Codecs'), 'Codecs')

    def test_whisper_gets_the_hint_as_one_argument(self):
        with patch.object(backend, 'engine_base', side_effect=lambda *a: ([], Path('/b'))), \
                patch.object(backend, 'readonly', return_value=[]), patch.object(backend, 'tool', return_value='/x'):
            args = backend.whisper_command('de', 4, Path('/m'), None, '-x; rm, "Codex".')
            self.assertEqual(args[-2:], ['--prompt', '-x; rm, "Codex".'])
            self.assertNotIn('--prompt', backend.whisper_command('de', 4, Path('/m'), None, None))

    def test_quiet_takes_get_no_hint(self):
        d = dictionary.Dictionary('Codex\n')
        for amplitude, hinted in ((0, None), (40, False), (3000, True)):
            audio = backend.Audio.__new__(backend.Audio)
            audio.proc = audio.out = None
            audio.segments = 1
            samples = array.array('h', [amplitude, -amplitude] * 8000)
            audio.wav = tempfile.TemporaryFile()
            self.addCleanup(audio.wav.close)
            audio.wav.write(b'\0' * 44 + samples.tobytes())
            with patch.object(backend.os, 'pwrite'), patch.object(backend.Audio, 'run_engine') as run:
                if hinted is None:
                    with self.assertRaises(backend.VoiceError):
                        audio.transcribe('de', {'model': 'm', 'threads': 1, 'gpu': False}, d)
                    continue
                audio.transcribe('de', {'model': 'm', 'threads': 1, 'gpu': False, 'prompt': 'stale'}, d)
                run.assert_called_once()
            self.assertEqual(audio.attempt[1].get('prompt'), 'Codex.' if hinted else None, amplitude)


class HotkeyTests(unittest.TestCase):
    """Key names, their terminal encodings and which names may become the extra dictation key."""

    def test_names_follow_pis_order_and_spelling(self):
        import hotkey
        self.assertEqual(hotkey.parse('ctrl+shift+alt+super+x'), (frozenset({'ctrl', 'shift', 'alt', 'super'}), 'x'))
        for bad in ('alt+ctrl+v', 'ctrl+ctrl+v', 'Ctrl+V', 'ctrl+', 'ctrl+f1', 'hyper+v', '', None, 7, 'ctrl+v ',
                    'ctrl+' * 20 + 'v'):
            self.assertIsNone(hotkey.parse(bad), bad)
        self.assertEqual(hotkey.name_of({'super'}, 'space'), 'super+space')
        self.assertEqual(hotkey.label('ctrl+alt+v'), 'Ctrl+Alt+V')
        self.assertEqual(hotkey.label('super+space'), 'Meta+Space')

    def test_unsafe_keys_are_refused(self):
        import hotkey
        for name, why in (('space', 'key.needs_modifier'), ('shift+a', 'key.needs_modifier'),
                          ('ctrl+c', 'key.reserved'), ('ctrl+m', 'key.reserved'), ('ctrl+i', 'key.reserved'),
                          ('ctrl+g', 'key.reserved'), ('ctrl+x', 'key.reserved'), ('ctrl+alt+v', 'key.is_fixed'), ('nonsense', 'key.invalid'),
                          # legacy bytes the same as Ctrl+D, Ctrl+C (Shift dropped) or Alt+Enter, Alt+Tab, Alt+Backspace
                          ('ctrl+shift+d', 'key.reserved'), ('ctrl+shift+c', 'key.reserved'), ('ctrl+alt+m', 'key.reserved'),
                          ('ctrl+alt+i', 'key.reserved'), ('ctrl+alt+j', 'key.reserved'), ('ctrl+alt+h', 'key.reserved'),
                          ('ctrl+shift+alt+m', 'key.reserved'), ('ctrl+alt+c', 'key.reserved'),
                          ('ctrl+alt+d', 'key.reserved'), ('ctrl+shift+alt+v', 'key.reserved')):
            self.assertEqual(hotkey.problem(name), why, name)
        for name in ('super+space', 'ctrl+space', 'ctrl+shift+k', 'alt+d', 'super+k', 'ctrl+alt+k', 'alt+m'):
            self.assertIsNone(hotkey.problem(name), name)

    def test_legacy_bytes(self):
        import hotkey
        L = lambda n: hotkey.legacy(*hotkey.parse(n))
        self.assertEqual(L('super+space'), b'\x18@s ')  # measured in Konsole 26.08
        self.assertEqual(L('ctrl+alt+v'), b'\x1b\x16')
        self.assertEqual(L('ctrl+space'), b'\x00')
        self.assertEqual(L('ctrl+super+x'), b'\x18@s\x18')
        for none in ('alt+space', 'alt+d', 'ctrl+shift+d', 'ctrl+1', 'shift+super+a'):
            self.assertIsNone(L(none), none)  # legacy terminals cannot tell these from other input

    def test_setting_missing_empty_or_broken(self):
        import hotkey
        self.assertEqual(hotkey.configured({}), 'super+space')
        self.assertIsNone(hotkey.configured({'dictation_key': ''}))
        self.assertEqual(hotkey.configured({'dictation_key': 'ctrl+space'}), 'ctrl+space')
        for broken in ('ctrl+c', 'ctrl+alt+v', ['x'], 3, 'junk'):
            self.assertEqual(hotkey.configured({'dictation_key': broken}), 'super+space', broken)
        self.assertEqual(hotkey.keys({'dictation_key': ''}).names, ('ctrl+alt+v',))

    def test_watcher_follows_the_settings_file(self):
        import hotkey
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'settings.json'
            with patch.object(hotkey, 'SETTINGS', path):
                watcher = hotkey.Watcher()
                self.assertEqual(watcher.key.names, ('ctrl+alt+v', 'super+space'))
                path.write_text('{"dictation_key": "ctrl+space"}')
                self.assertEqual(watcher.check().names, ('ctrl+alt+v', 'ctrl+space'))

    def test_harness_blocks_the_same_keys(self):
        import hotkey
        source = (Path(__file__).parent / 'harness.mjs').read_text()
        listed = set(re.findall(r"'([a-z+]+)'", re.search(r'const BLOCKED = new Set\(\[([^\]]*)\]', source)[1]))
        self.assertEqual(listed, set(hotkey.BLOCKED) | {hotkey.FIXED})

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_harness_accepts_the_same_names(self):
        import hotkey
        import itertools
        names = ['alt+ctrl+v', 'Ctrl+V', 'ctrl+f1', '', 'space', 'shift+a']
        keys = [*'abcdefghijklmnopqrstuvwxyz0123456789', 'space']
        names += ['+'.join(mods + (key,)) for n in range(1, 5)  # every name the settings can hold
                  for mods in itertools.combinations(hotkey.MODIFIERS, n) for key in keys]
        script = ("import('./harness.mjs').then(m => console.log(JSON.stringify(" + json.dumps(names) +
                  ".map(n => [m.validKey(n), m.dictationKeys({dictation_key: n})]))))")
        out = subprocess.run(['node', '--input-type=module', '-e', script], cwd=Path(__file__).parent,
                             capture_output=True, text=True, timeout=20, check=True).stdout
        for name, (valid, keys) in zip(names, json.loads(out)):
            self.assertEqual(valid, hotkey.problem(name) is None, name)
            self.assertEqual(keys, list(hotkey.keys({'dictation_key': name}).names), name)
        out = subprocess.run(['node', '--input-type=module', '-e',
                              "import('./harness.mjs').then(m => console.log(JSON.stringify(m.dictationKeys({}))))"],
                             cwd=Path(__file__).parent, capture_output=True, text=True, timeout=20, check=True).stdout
        self.assertEqual(json.loads(out), ['ctrl+alt+v', 'super+space'])

    def test_gnome_accelerators(self):
        import hotkey
        self.assertEqual(list(hotkey.gnome_accels("['<Super>space', 'XF86Keyboard']")),
                         [(frozenset({'super'}), 'space'), (frozenset(), 'xf86keyboard')])
        self.assertEqual(list(hotkey.gnome_accels("['<Primary><Alt>t']")), [(frozenset({'ctrl', 'alt'}), 't')])

    def test_only_the_running_desktop_is_asked(self):
        import importlib
        real = importlib.reload(hotkey)  # the module-level stub above replaced desktop_owner
        try:
            with patch.object(real, 'kde_owner', return_value='KRunner') as kde, \
                    patch.object(real, 'gnome_owner', return_value='switch-input-source') as gnome:
                with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'KDE'}):
                    self.assertEqual(real.desktop_owner('alt+space'), 'KRunner')
                gnome.assert_not_called()
                with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'ubuntu:GNOME'}):
                    self.assertEqual(real.desktop_owner('super+space'), 'switch-input-source')
                with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'sway'}):
                    self.assertIsNone(real.desktop_owner('super+space'))
                self.assertEqual(kde.call_count, 1)
        finally:
            real.SETTINGS = voice.SETTINGS
            real.desktop_owner = lambda name: None

    def test_desktop_names_reach_the_terminal_without_control_characters(self):
        self.assertEqual(hotkey.printable('\x1b]0;x\x07Krunner\u202e\n'), ']0;xKrunner')
        self.assertEqual(hotkey.printable('a' * 200), 'a' * 80)
        self.assertIsNone(hotkey.printable('\x1b\x07'))
        self.assertIsNone(hotkey.printable(None))

    def test_kde_owner_reads_kglobalaccel(self):
        import hotkey
        reply = "([('_launch', 'KRunner', 'org.kde.krunner.desktop', 'KRunner', 'default', 'Default Context', [1], [1])],)"
        with patch.object(hotkey, 'run', return_value=reply) as run:
            self.assertEqual(hotkey.kde_owner(frozenset({'alt'}), 'space'), 'KRunner')
        self.assertIn('([134217760],)', run.call_args[0][0])  # Qt: Alt 0x08000000 + Space 0x20
        with patch.object(hotkey, 'run', return_value='(@a(ssssssaiai) [],)'):
            self.assertFalse(hotkey.kde_owner(frozenset({'super'}), 'space'))


class ExtraKeyFilterTests(unittest.TestCase):
    """The extra dictation key next to Ctrl+Alt+V: Meta+Space by default, Ctrl+X and pastes stay untouched."""

    def filter(self, *names):
        import hotkey
        return load_relay().KeyFilter(hotkey.Key(('ctrl+alt+v',) + names))

    def feed(self, keys, *chunks):
        out, presses = bytearray(), 0
        for chunk in chunks:
            o, p = keys.feed(chunk)
            out += o
            presses += p
        return bytes(out + keys.flush()), presses

    def test_meta_space_in_all_encodings(self):
        for key in (b'\x18@s ', b'\x1b[32;9u', b'\x1b[32;9:1u', b'\x1b[32;73u', b'\x1b[27;9;32~'):
            self.assertEqual(self.feed(self.filter('super+space'), b'a' + key + b'b'), (b'ab', 1), key)
        self.assertEqual(self.feed(self.filter('super+space'), b'\x1b\x16'), (b'', 1))  # fixed key stays

    def test_konsole_prefix_split_over_reads(self):
        for chunks in ((b'\x18', b'@s '), (b'\x18@', b's '), (b'\x18@s', b' ')):
            self.assertEqual(self.feed(self.filter('super+space'), *chunks), (b'', 1), chunks)

    def test_ctrl_x_and_other_super_keys_pass(self):
        for other in (b'\x18', b'\x18\x0b', b'\x18\r', b'\x18\x05', b'\x18@sk', b'\x18@', b'x\x18y', b' ',
                      b'\x1b[32;5u', b'\x1b[107;9u'):
            self.assertEqual(self.feed(self.filter('super+space'), other), (other, 0), other)

    def test_held_ctrl_x_goes_out_after_the_deadline(self):
        keys = self.filter('super+space')
        self.assertEqual(keys.feed(b'\x18'), (b'', 0))
        self.assertIsNotNone(keys.deadline())
        self.assertEqual(keys.flush(), b'\x18')

    def test_paste_keeps_the_prefix(self):
        paste = b'\x1b[200~\x18@s \x1b[32;9u\x1b[201~'
        self.assertEqual(self.feed(self.filter('super+space'), paste), (paste, 0))

    def test_ctrl_space_and_kitty_only_keys(self):
        self.assertEqual(self.feed(self.filter('ctrl+space'), b'a\x00b'), (b'ab', 1))
        keys = self.filter('alt+d')
        self.assertEqual(self.feed(keys, b'\x1bd'), (b'\x1bd', 0))  # legacy Alt+D stays the shell's
        self.assertEqual(self.feed(keys, b'\x1b[100;3u'), (b'', 1))

    def test_latin_layouts_with_moved_letters_keep_their_own_key(self):
        keys = self.filter('super+y')
        self.assertEqual(self.feed(keys, b'\x1b[122::121;9u'), (b'\x1b[122::121;9u', 0))  # QWERTZ Super+Z
        self.assertEqual(self.feed(keys, b'\x1b[121::122;9u'), (b'', 1))  # QWERTZ Super+Y
        self.assertEqual(self.feed(keys, b'\x1b[1091::121;9u'), (b'', 1))  # Cyrillic: the base key counts

    def test_a_new_held_sequence_gets_its_own_wait(self):
        keys = self.filter('super+space')
        keys.feed(b'\x1b')
        keys.held_since -= 0.02
        keys.feed(b'[A\x1b')
        self.assertGreater(keys.deadline() - time.monotonic(), load_relay().ESCAPE_WAIT - 0.005)
        keys.feed(b'[')  # continuation of the same sequence: same deadline
        self.assertLess(keys.deadline() - time.monotonic(), load_relay().ESCAPE_WAIT)

    def test_without_extra_key_meta_space_is_typed(self):
        self.assertEqual(self.feed(self.filter(), b'\x18@s '), (b'\x18@s ', 0))


class KeyTestTests(unittest.TestCase):
    """whisptastic --key-test and the relay's notice: which layer keeps Meta+Space from arriving, and what helps."""

    def test_terminals_and_multiplexers_from_their_own_variables(self):
        import keytest
        cases = (
            ({'KONSOLE_VERSION': '260803'}, ('konsole', [])),
            ({'TERM_PROGRAM': 'WezTerm', 'WEZTERM_PANE': '0'}, ('wezterm', [])),
            ({'TERM': 'xterm-kitty', 'KITTY_WINDOW_ID': '1'}, ('kitty', [])),
            ({'TERM': 'foot'}, ('foot', [])),
            ({'TERM': 'xterm-256color', 'VTE_VERSION': '8002'}, ('vte', [])),
            ({'TERM': 'xterm-256color'}, (None, [])),
            ({'WEZTERM_PANE': '3', 'HERDR_ENV': '1', 'TERM_PROGRAM': 'herdr'}, ('wezterm', ['herdr'])),
            ({'VTE_VERSION': '8002', 'TMUX': '/tmp/tmux-1000/default,1,0'}, ('vte', ['tmux'])),
            ({'ZELLIJ': '0', 'STY': '1.pts'}, (None, ['zellij', 'screen'])),
        )
        cases += (
            # a terminal started from another one inherits its window variables: the overwritten ones count
            ({'TERM_PROGRAM': 'vscode', 'KITTY_WINDOW_ID': '1'}, ('vscode', [])),
            ({'TERM': 'foot', 'KITTY_WINDOW_ID': '1'}, ('foot', [])),
            ({'KONSOLE_VERSION': '260803', 'TERM': 'xterm-kitty'}, ('kitty', [])),
            ({'KONSOLE_VERSION': '260803', 'VTE_VERSION': '8002'}, (None, [])),  # cannot be told
            ({'TERM_PROGRAM': 'tmux', 'TMUX': 'x', 'TERM': 'tmux-256color', 'GHOSTTY_RESOURCES_DIR': '/g'},
             ('ghostty', ['tmux'])),
            ({'TERM_PROGRAM': 'kgx', 'VTE_VERSION': '8002'}, ('vte', [])),
            ({'TERMINAL_NAME': 'contour'}, ('contour', [])),
        )
        for env, want in cases:
            self.assertEqual(keytest.detect(env), want, env)
        self.assertEqual(keytest.fingerprint({'VTE_VERSION': '1', 'TMUX': 'x'}), 'vte+tmux')

    def test_which_keys_need_the_protocol(self):
        import keytest
        for name in ('super+space', 'ctrl+super+x', 'alt+d', 'ctrl+shift+d'):
            self.assertTrue(keytest.needs_protocol(name), name)
        for name in ('ctrl+space', 'ctrl+alt+v', 'ctrl+k', 'junk'):
            self.assertFalse(keytest.needs_protocol(name), name)

    def feed(self, watch, out=(), into=()):
        for chunk in out:
            watch.agent_output(chunk)
        return [watch.terminal_input(chunk) for chunk in into]

    def test_watch_reads_the_answer_to_the_agents_question(self):
        import keytest
        W = keytest.ProtocolWatch
        self.assertEqual(self.feed(W(), [b'x\x1b[?u\x1b[c'], [b'\x1b[?0u\x1b[?62;22c']), ['supported'])
        self.assertEqual(self.feed(W(), [b'\x1b[?u\x1b[c'], [b'\x1b[?65;1;9c']), ['unsupported'])
        # split over reads in both directions
        self.assertEqual(self.feed(W(), [b'ab\x1b[', b'?u'], [b'\x1b[?6', b'2c']), [None, 'unsupported'])
        self.assertEqual(self.feed(W(), [b'\x1b[?u'], [b'\x1b[?1', b'u\x1b[?62c']), [None, 'supported'])
        # no question, no verdict; typing before the answer changes nothing; one verdict only
        self.assertEqual(self.feed(W(), [b'hello'], [b'\x1b[?62c']), [None])
        self.assertEqual(self.feed(W(), [b'\x1b[?u'], [b'abc', b'\x1b[?62c', b'\x1b[?62c']),
                         [None, 'unsupported', None])
        # an earlier DA1 question is answered first: that answer does not decide
        self.assertEqual(self.feed(W(), [b'\x1b[c', b'\x1b[?u\x1b[c'], [b'\x1b[?62c', b'\x1b[?1u\x1b[?62c']),
                         [None, 'supported'])
        self.assertEqual(self.feed(W(), [b'\x1b[c', b'\x1b[?u\x1b[c'], [b'\x1b[?62c', b'\x1b[?62c']),
                         [None, 'unsupported'])
        # a long DA1 answer split over reads
        long = b'\x1b[?' + b';'.join(b'%d' % n for n in range(40)) + b'c'
        self.assertEqual(self.feed(W(), [b'\x1b[?u\x1b[c'], [long[:70], long[70:]]), [None, 'unsupported'])

    def test_notice_once_per_terminal_in_a_private_file(self):
        import keytest
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base)
        path = base / 'state/whisptastic/key-notice'
        self.assertFalse(keytest.already_told('vte', path))
        self.assertTrue(keytest.already_told('vte', path))
        self.assertFalse(keytest.already_told('vte+tmux', path))
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        for n in range(70):
            keytest.already_told(f't{n}', path)
        self.assertLessEqual(len(path.read_text().split()), 64)  # never grows without end
        link = base / 'link'
        link.symlink_to(base / 'elsewhere')
        self.assertTrue(keytest.already_told('vte', link))  # a planted symlink: no notice, nothing written
        self.assertFalse((base / 'elsewhere').exists())

    def test_relay_notifies_only_for_keys_that_need_the_protocol(self):
        relay = load_relay()
        r = relay.Relay('Test', ['/bin/true'])
        for extra, told, want in (('super+space', False, 1), ('super+space', True, 0), ('ctrl+space', False, 0),
                                  (None, False, 0)):
            r.protocol = __import__('keytest').ProtocolWatch()
            r.protocol.agent_output(b'\x1b[?u')
            with patch.object(relay, 'notify') as notify, patch('hotkey.configured', return_value=extra), \
                    patch('keytest.already_told', return_value=told):
                r.check_protocol(b'\x1b[?62;22c')
            self.assertEqual(notify.call_count, want, (extra, told))
            if want:
                self.assertIn('Meta+Leertaste', notify.call_args[0][0])
                self.assertIn('--key-test', notify.call_args[0][0])

    def test_shown_input_never_carries_control_characters(self):
        import keytest
        self.assertEqual(keytest.shown(b'\x1b]0;evil\x07\x1b[2J'), '\\x1b]0;evil\\x07\\x1b[2J')
        self.assertNotIn('\x1b', keytest.shown(bytes(range(256))))
        self.assertEqual(keytest.shown(b' '), 'ein Leerzeichen')

    def test_advice_has_a_text_for_every_terminal_multiplexer_and_outcome(self):
        import keytest
        terminals = list(keytest.TERMINALS) + [None]
        muxes = [name for name, _ in keytest.MULTIPLEXERS]
        for lang in i18n.LANGUAGES:
            i18n.set_language(lang)
            try:
                for term in terminals:
                    for outcome in ('plain', 'nothing', 'no_protocol'):
                        lines = keytest.advice(outcome, term, muxes, 'super+space', owner='KRunner' if term else None)
                        self.assertTrue(all(line.strip() for line in lines), (lang, term, outcome))
                        self.assertTrue(any('Ctrl+Alt+V' in line or 'Strg+Alt+V' in line for line in lines))
                    self.assertTrue(keytest.t(f'keytest.name.{term or "unknown"}'))
                for mux in muxes:
                    self.assertTrue(keytest.t(f'keytest.name.{mux}'))
                self.assertEqual(len(keytest.advice('ok', 'vte', [], 'super+space')), 1)
                for outcome in ('plain', 'no_protocol', 'nothing'):
                    lines = ' '.join(keytest.advice(outcome, 'vte', ['tmux'], 'alt+d'))
                    self.assertNotIn('Meta', lines, (lang, outcome))  # other keys get no Meta advice
                    self.assertIn('Alt+D', lines)
                self.assertNotIn('KRunner', ' '.join(keytest.advice('plain', 'konsole', [], 'super+space', 'KRunner')))
                self.assertIn('KRunner', ' '.join(keytest.advice('nothing', 'konsole', [], 'super+space', 'KRunner')))
                self.assertEqual(len(keytest.advice('aborted', 'vte', [], 'super+space')), 1)
                hidden = keytest.advice('plain', None, ['herdr'], 'super+space')
                self.assertTrue(any('Herdr' in line and '--key-test' in line for line in hidden), hidden)
            finally:
                i18n.set_language('de')

    def test_interactive_test_on_a_pseudo_terminal(self):
        """The real test program: a terminal with the protocol, one without, and one where nothing arrives."""
        import select as sel
        here = Path(__file__).resolve().parent
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base)
        (base / '.config/whisptastic').mkdir(parents=True)
        (base / '.config/whisptastic/settings.json').write_text('{"ui_language": "en"}')
        script = f"""import sys
sys.path.insert(0, {str(here)!r})
import keytest, hotkey
hotkey.desktop_owner = lambda name: None
keytest.KEY_WAIT = 1.5
sys.exit(keytest.main())
"""
        for reply, key, want_code, want_text in (
                (b'\x1b[?0u\x1b[?62c', b'\x1b[32;9u', 0, b'arrives'),
                (b'\x1b[?62c', b' ', 1, b'a space'),
                (b'\x1b[?0u\x1b[?62c', None, 1, b'Nothing arrived'),
                (b'\x1b[?0u\x1b[?62c', b'q', 130, b'nothing measured'),
                (None, b'\x1b[?0u\x1b[?62c\x1b[32;9u', 0, b'arrives')):  # a slow terminal: answer after the wait
            env = {'HOME': str(base), 'PATH': '/usr/bin', 'TERM': 'xterm-256color', 'VTE_VERSION': '8002'}
            fd, slave = os.openpty()
            proc = subprocess.Popen(['/usr/bin/python3', '-EsB', '-c', script], env=env, stdin=slave,
                                    stdout=slave, stderr=slave, start_new_session=True)
            os.close(slave)
            seen = b''

            def read(until, seconds=3.0):
                nonlocal seen
                end = time.monotonic() + seconds
                while until not in seen and time.monotonic() < end:
                    if sel.select([fd], [], [], 0.05)[0]:
                        try:
                            seen += os.read(fd, 4096)
                        except OSError:
                            return
            read(b'\x1b[c')
            self.assertIn(b'\x1b[?u\x1b[c', seen)
            if reply:
                os.write(fd, reply)
            read(b'Space')
            if key:
                os.write(fd, key)
            read(b'\x00never', 4.0)
            code = proc.wait(timeout=10)
            os.close(fd)
            self.assertEqual(code, want_code, seen)
            self.assertIn(want_text, seen)
            self.assertEqual(b'\x1b[<u' in seen, b'\x1b[>1u' in seen)  # switched off again exactly when on
            self.assertNotIn(b'Arrived: \\x1b[?', seen)  # a late answer is no key press


class RelayGuardTests(unittest.TestCase):
    """The relay never presses Ctrl+G into the user's own editor and follows the agent's bracketed paste mode."""

    def setUp(self):
        import bridge
        self.relay = load_relay()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        p = patch.object(bridge, 'runtime_dir', return_value=self.runtime)
        p.start()
        self.addCleanup(p.stop)
        self.r = self.relay.Relay('Test', ['/bin/true'])
        os.environ['WHISPTASTIC_RELAY'] = self.r.relay_id
        self.addCleanup(os.environ.pop, 'WHISPTASTIC_RELAY', None)

    def test_text_waits_while_the_users_editor_is_open(self):
        import bridge
        import fcntl
        path = bridge.pending_path(self.r.relay_id, create=True)
        bridge.write_pending(path, b'Hallo')
        fd = os.open(bridge.editor_lock(self.r.relay_id), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)  # what hold_editor_lock leaves to the user's editor
        with patch.object(self.relay, 'notify') as notify:
            self.r.deliver(path)
            self.assertEqual(bytes(self.r.to_agent), b'')  # no Ctrl+G into nano
            self.assertEqual(self.r.waiting, path)
            notify.assert_called_once()
            self.r.check_delivery()
            self.assertEqual(bytes(self.r.to_agent), b'')
            os.close(fd)  # the editor closed
            self.r.check_delivery()
        self.assertEqual(bytes(self.r.to_agent), b'\x07')
        self.assertIsNone(self.r.waiting)

    def test_leftover_temporary_file_of_a_crashed_write_does_not_block_the_next(self):
        import bridge
        path = bridge.pending_path(self.r.relay_id, create=True)
        leftover = path.with_name(f'.{path.name}.{os.getpid()}')  # the name before 1.12.0, PIDs are reused
        leftover.write_bytes(b'{')
        self.addCleanup(leftover.unlink, True)
        bridge.write_pending(path, b'Hallo')
        self.assertEqual(json.loads(path.read_bytes())['text'], 'Hallo')
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), sorted([path.name, leftover.name]))

    def test_editor_that_never_lets_go_gives_up_and_keeps_the_text(self):
        import bridge
        import fcntl
        path = bridge.pending_path(self.r.relay_id, create=True)
        bridge.write_pending(path, b'Hallo')
        fd = os.open(bridge.editor_lock(self.r.relay_id), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        with patch.object(self.relay, 'notify') as notify:
            self.r.deliver(path)
            self.r.waiting_until = time.monotonic() - 1
            self.r.check_delivery()
        self.assertIsNone(self.r.waiting)
        self.assertTrue(path.exists())  # offered again on the next key
        self.assertLess(time.time() - path.stat().st_mtime, self.relay.KEEP_SECONDS)  # and still fresh for that
        self.assertEqual(notify.call_count, 2)

    def test_user_editor_runs_as_a_child_that_holds_the_lock(self):
        """The real thing: the editor (a shell script here) runs, the lock is held exactly while it runs, and a
        daemon the editor leaves behind does not inherit it."""
        import sys
        flag = self.runtime / 'editor-running'
        script = self.runtime / 'ed.sh'
        daemon = self.runtime / 'daemon.pid'
        script.write_text(f'#!/bin/sh\nsleep 30 </dev/null >/dev/null 2>&1 &\necho $! > {daemon}\ntouch {flag}\n'
                          'sleep 0.6\nexit 3\n')
        script.chmod(0o700)
        env = dict(os.environ, WHISPTASTIC_USER_EDITOR=str(script))
        code = ('from pathlib import Path; import sys, bridge; '
                'bridge.runtime_dir = lambda: Path(sys.argv[1]); '
                'bridge.user_editor(["x"], ())')
        proc = subprocess.Popen([sys.executable, '-B', '-c', code, str(self.runtime)],
                                cwd=Path(__file__).resolve().parent, env=env)
        end = time.monotonic() + 3
        while not flag.exists() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(self.r.editor_open())
        self.assertEqual(proc.wait(), 3)  # the editor's exit status passes through
        self.assertFalse(self.r.editor_open())  # the left-behind sleep has no copy of the lock
        os.kill(int(daemon.read_text()), signal.SIGTERM)  # only the daemon this test started

    def test_stale_cleanup_keeps_a_held_lock(self):
        import bridge
        import fcntl
        lock = bridge.editor_lock(self.r.relay_id)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        old = time.time() - 2 * self.relay.KEEP_SECONDS
        os.utime(lock, (old, old))
        self.relay.remove_stale()
        self.assertTrue(lock.exists())
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.relay.remove_stale()
        self.assertFalse(lock.exists())

    def test_paste_marker_counts_only_with_bracketed_paste_on(self):
        keys = self.r.keys
        keys.block_enter = True
        self.assertEqual(keys.feed(b'\x1b[200~abc\r'), (b'\x1b[200~abc', 0))  # off: no paste mode, Enter dropped
        self.assertFalse(keys.paste)
        self.r.follow_paste_mode(b'x\x1b[?1004;2004h')
        self.assertEqual(keys.feed(b'\x1b[200~a\rb\x1b[201~'), (b'\x1b[200~a\rb\x1b[201~', 0))
        keys.feed(b'\x1b[200~unfinished')
        self.r.follow_paste_mode(b'\x1b[?20')
        self.r.follow_paste_mode(b'04l')  # split over reads
        self.assertFalse(keys.paste)
        self.assertEqual(keys.feed(b'\r'), (b'', 0))

    def test_split_keypad_enter_is_held_while_dictating(self):
        keys = self.r.keys
        keys.block_enter = True
        out, _ = keys.feed(b'\x1bO')
        out2, _ = keys.feed(b'M')
        self.assertEqual(out + out2, b'')


class RelayEndToEndTests(unittest.TestCase):
    """The real relay on a pseudo terminal: key taken, Whisptastic (fake) asked, Ctrl+G sent, text handed over."""

    def test_dictation_key_reaches_whisptastic_and_the_text_the_agent(self):
        import select as sel
        import shutil
        import tempfile
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base)
        (base / '.local/bin').mkdir(parents=True)
        fake = base / '.local/bin/whisptastic'
        fake.write_text('#!/bin/sh\ncat >/dev/null &\nprintf \'{"version":1,"text":"Hallo Relay"}\'\n')
        fake.chmod(0o755)
        log = base / 'agent.log'
        agent = base / 'agent.py'
        here = Path(__file__).resolve().parent
        agent.write_text(f'''import os, sys, tty
sys.path.insert(0, {str(here)!r})
import bridge
tty.setraw(0)
seen = b''
while True:
    b = os.read(0, 1)
    if not b or b == b'q':
        break
    seen += b
    if b == b'\\x07':
        seen += b'[' + (bridge.take_pending() or b'NONE') + b']'
open({str(log)!r}, 'wb').write(seen)
sys.exit(7)
''')
        env = private_env(self, base)
        fd, slave = os.openpty()
        proc = subprocess.Popen(['/usr/bin/python3', '-EsB', str(here / 'relay.py'), 'Test', '--',
                                 '/usr/bin/python3', str(agent)], env=env, stdin=slave, stdout=slave,
                                stderr=slave, start_new_session=True)
        os.close(slave)

        def drain(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if sel.select([fd], [], [], 0.05)[0]:
                    try:
                        os.read(fd, 4096)
                    except OSError:
                        return
        drain(0.8)
        os.write(fd, b'ab\x1b\x16')
        drain(2.0)
        os.write(fd, b'\x07cdq')  # the user's own Ctrl+G: nothing pending any more
        drain(1.0)
        code = proc.wait(timeout=10)
        os.close(fd)
        self.assertEqual(log.read_bytes(), b'ab\x07[Hallo Relay]\x07[NONE]cd')
        self.assertEqual(code, 7)  # the agent's exit code passes through

    def test_meta_space_from_konsole_and_a_key_change_while_running(self):
        import select as sel
        import shutil
        import tempfile
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base)
        (base / '.local/bin').mkdir(parents=True)
        (base / '.config/whisptastic').mkdir(parents=True)
        fake = base / '.local/bin/whisptastic'
        fake.write_text('#!/bin/sh\ncat >/dev/null &\nprintf \'{"version":1,"text":"Hallo Meta"}\'\n')
        fake.chmod(0o755)
        log = base / 'agent.log'
        agent = base / 'agent.py'
        here = Path(__file__).resolve().parent
        agent.write_text(f'''import os, sys, tty
sys.path.insert(0, {str(here)!r})
import bridge
tty.setraw(0)
seen = b''
while True:
    b = os.read(0, 1)
    if not b or b == b'q':
        break
    seen += b
    if b == b'\\x07':
        seen += b'[' + (bridge.take_pending() or b'NONE') + b']'
open({str(log)!r}, 'wb').write(seen)
''')
        env = private_env(self, base)
        fd, slave = os.openpty()
        proc = subprocess.Popen(['/usr/bin/python3', '-EsB', str(here / 'relay.py'), 'Test', '--',
                                 '/usr/bin/python3', str(agent)], env=env, stdin=slave, stdout=slave,
                                stderr=slave, start_new_session=True)
        os.close(slave)

        def drain(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if sel.select([fd], [], [], 0.05)[0]:
                    try:
                        os.read(fd, 4096)
                    except OSError:
                        return
        drain(0.8)
        os.write(fd, b'a\x18')  # Ctrl+X alone: held 30 ms, then it reaches the agent
        drain(0.2)
        os.write(fd, b'\x0bb')
        drain(0.2)
        os.write(fd, b'\x18@')  # Konsole's Meta+Space, split over two reads
        time.sleep(0.005)
        os.write(fd, b's ')
        drain(2.0)
        (base / '.config/whisptastic/settings.json').write_text('{"dictation_key": ""}')
        drain(0.1)
        os.write(fd, b'\x18@s q')  # no extra key any more: typed through
        drain(1.0)
        proc.wait(timeout=10)
        os.close(fd)
        self.assertEqual(log.read_bytes(), b'a\x18\x0bb\x07[Hallo Meta]\x18@s ')


def load_codex_editor():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    loader = SourceFileLoader('codex_editor', str(Path(__file__).with_name('codex-editor')))
    module = module_from_spec(spec_from_loader('codex_editor', loader))
    loader.exec_module(module)
    return module


class DraftBridgeTests(unittest.TestCase):
    """Shared editor contract of Claude and Codex: append as a draft, never send, never clobber."""

    def setUp(self):
        import tempfile
        import bridge
        self.bridge = bridge
        self.folder = Path(tempfile.mkdtemp())
        self.folder.chmod(0o700)
        self.addCleanup(__import__('shutil').rmtree, self.folder)
        flush = patch.object(bridge, 'drop_typeahead')
        self.flush = flush.start()
        self.addCleanup(flush.stop)

    def draft(self, text=b'', mode=0o600, name='draft.md'):
        path = self.folder / name
        path.write_bytes(text)
        path.chmod(mode)
        return path

    def fill(self, path, produce):
        with self.bridge.open_in_private_folder(self.folder, path.name) as draft:
            self.bridge.fill_draft(draft, produce)
        return path.read_bytes()

    def test_dictation_is_appended_after_a_blank_line(self):
        self.assertEqual(self.fill(self.draft(b'vorher'), lambda parent: b'Hallo'), b'vorher\n\nHallo')
        self.assertEqual(self.fill(self.draft(b''), lambda parent: b'Hallo'), b'Hallo')
        self.flush.assert_called()  # typed-ahead Enter never reaches the harness

    def test_empty_or_cancelled_dictation_changes_nothing(self):
        self.assertEqual(self.fill(self.draft(b'vorher'), lambda parent: None), b'vorher')
        self.assertEqual(self.fill(self.draft(b'vorher'), lambda parent: b''), b'vorher')

    def test_nothing_is_written_when_the_harness_ended(self):
        path = self.draft(b'vorher')
        with patch.object(self.bridge.select, 'select', return_value=([1], [], [])):
            self.assertEqual(self.fill(path, lambda parent: b'Hallo'), b'vorher')

    def test_draft_changed_meanwhile_is_left_alone(self):
        path = self.draft(b'vorher')

        def produce(parent):
            path.write_bytes(b'anders')
            return b'Hallo'
        with self.assertRaises(backend.VoiceError):
            self.fill(path, produce)
        self.assertEqual(path.read_bytes(), b'anders')

    def test_unsafe_files_are_refused(self):
        with self.assertRaises(backend.VoiceError):
            self.fill(self.draft(b'x', mode=0o644), lambda parent: b'Hallo')
        target = self.draft(b'x', name='target.md')
        (self.folder / 'link.md').symlink_to(target)
        with self.assertRaises(OSError):
            self.fill(self.folder / 'link.md', lambda parent: b'Hallo')
        os.link(target, self.folder / 'second.md')
        with self.assertRaises(backend.VoiceError):
            self.fill(target, lambda parent: b'Hallo')
        self.folder.chmod(0o750)
        with self.assertRaises(backend.VoiceError):
            self.fill(self.draft(b'x', name='other.md'), lambda parent: b'Hallo')

    def test_harness_name_is_passed_to_whisptastic(self):
        seen = []

        def popen(argv, **kwargs):
            seen.append((argv, kwargs['start_new_session']))
            raise FileNotFoundError
        with patch.object(self.bridge.subprocess, 'Popen', side_effect=popen), self.assertRaises(FileNotFoundError):
            self.bridge.Dictation().start('Codex')
        # own session: Ctrl+Z in the terminal (killpg) never stops the window
        self.assertEqual(seen, [([str(Path.home() / '.local/bin/whisptastic'), '--host', 'Codex', '--relay'], True)])


class DictationTests(unittest.TestCase):
    """bridge.Dictation against fake windows: the text line, then states on stdin, never blocking the relay."""

    def setUp(self):
        import bridge
        self.bridge = bridge
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        (self.home / '.local/bin').mkdir(parents=True)
        self.log = self.home / 'states.log'
        p = patch.dict(os.environ, {'HOME': str(self.home)})
        p.start()
        self.addCleanup(p.stop)
        self.parent_r, self.parent_w = os.pipe()  # the agent: alive while nothing is readable
        self.addCleanup(os.close, self.parent_r)
        self.addCleanup(os.close, self.parent_w)

    def fake(self, body):
        path = self.home / '.local/bin/whisptastic'
        path.write_text('#!/usr/bin/python3\nimport os, sys, time, signal\n' + body)
        path.chmod(0o700)

    def start(self):
        d = self.bridge.Dictation()
        d.start('OpenCode')
        self.addCleanup(self.end, d)
        return d

    @staticmethod
    def end(d):
        """Kill a window the test left running, reap it and close both pipes."""
        if d.child.poll() is None:
            d.child.kill()
        d.child.wait()
        for pipe in (d.child.stdin, d.child.stdout):
            pipe.close()

    def wait_gone(self, d, seconds=3):
        end = time.monotonic() + seconds
        while d.poll() and time.monotonic() < end:
            time.sleep(0.02)
        return not d.poll()

    def test_text_line_then_states_until_eof(self):
        self.fake(f'print(\'{{"version": 1, "text": "Hallo  Welt"}}\', flush=True)\n'
                  f'open({str(self.log)!r}, "wb").write(sys.stdin.buffer.read())\n')
        d = self.start()
        self.assertEqual(d.read_text(self.parent_r), b'Hallo Welt')  # cleaned like before
        self.assertTrue(d.poll())  # the window stays open
        self.assertTrue(d.send('late'))
        self.assertTrue(d.send('waiting', 'editor'))
        d.drop_input()  # EOF: the window closes itself
        self.assertTrue(self.wait_gone(d))
        self.assertEqual(self.log.read_bytes(), b'{"state": "late"}\n{"state": "waiting", "reason": "editor"}\n')
        self.assertFalse(d.send('done'))  # closed: the caller falls back to a desktop notification

    def test_window_that_died_is_reported(self):
        self.fake('print(\'{"version": 1, "text": "Hallo"}\', flush=True)\n')
        d = self.start()
        self.assertEqual(d.read_text(self.parent_r), b'Hallo')
        self.assertTrue(self.wait_gone(d))
        self.assertFalse(d.send('not_taken'))

    def test_full_pipe_never_blocks(self):
        self.fake('print(\'{"version": 1, "text": "Hallo"}\', flush=True)\ntime.sleep(30)\n')
        d = self.start()
        d.read_text(self.parent_r)
        start = time.monotonic()
        results = [d.send('late') for _ in range(20000)]
        self.assertLess(time.monotonic() - start, 2)
        self.assertFalse(results[-1])  # the window does not read: treated as gone
        d.close()

    def test_longest_text_reaches_the_agent_even_when_escaped(self):
        # 80 000 backslashes are a valid text (below MAX_TEXT) but 160 000 bytes of JSON
        self.fake('import json\nprint(json.dumps({"version": 1, "text": "\\\\" * 80000}), flush=True)\n'
                  'time.sleep(30)\n')
        d = self.start()
        self.assertEqual(d.read_text(self.parent_r), b'\\' * 80000)
        d.close()

    def test_window_without_relay_reply_and_cancel(self):
        self.fake('sys.stdout.write(\'{"version": 1, "text": "Alt"}\')\n')  # the reply at exit, no newline
        self.assertEqual(self.start().read_text(self.parent_r), b'Alt')
        self.fake('sys.exit(1)\n')  # Esc
        self.assertIsNone(self.start().read_text(self.parent_r))

    def test_agent_gone_or_bad_reply(self):
        self.fake('time.sleep(30)\n')
        d = self.start()
        os.write(self.parent_w, b'x')  # the pidfd of an ended agent turns readable
        self.assertIsNone(d.read_text(self.parent_r))
        os.read(self.parent_r, 1)
        d.close()
        self.fake('print(\'{"version": 2, "text": "x"}\', flush=True)\ntime.sleep(30)\n')
        d = self.start()
        with self.assertRaises(backend.VoiceError):
            d.read_text(self.parent_r)
        d.close()
        self.fake('sys.stdout.write("x" * 200000)\nsys.stdout.flush()\ntime.sleep(30)\n')
        self.assertGreater(200000, self.bridge.MAX_REPLY)
        d = self.start()
        with self.assertRaises(backend.VoiceError):
            d.read_text(self.parent_r)
        d.close()

    def test_close_before_the_window_started_ends_it_at_once(self):
        self.fake('time.sleep(30)\n')
        d = self.bridge.Dictation()
        d.close()  # Ctrl+Z while the dictation thread was still starting the window
        d.start('OpenCode')
        self.addCleanup(self.end, d)
        self.assertTrue(self.wait_gone(d))

    def test_close_kills_a_window_that_ignores_sigterm(self):
        self.fake('signal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint(\'{"version": 1, "text": "x"}\', flush=True)\n'
                  'time.sleep(30)\n')
        d = self.start()
        d.read_text(self.parent_r)
        d.close()
        self.assertTrue(d.poll())  # close() never waits
        time.sleep(1.3)
        self.assertTrue(self.wait_gone(d, 1))


class CodexEditorTests(unittest.TestCase):
    """Codex CLI: Ctrl+G opens $VISUAL with $CODEX_HOME/editor/.tmpXXXXXX.md (measured, codex-cli 0.165.0)."""

    def setUp(self):
        import tempfile
        import bridge
        self.editor = load_codex_editor()
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.home)
        (self.home / 'editor').mkdir(mode=0o700)
        env = patch.dict(os.environ, {'CODEX_HOME': str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        for p in (patch.object(bridge, 'drop_typeahead'), patch.object(self.editor.os, 'isatty', return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_only_codex_drafts_are_recognised(self):
        good = self.home / 'editor' / '.tmp7zTxGe.md'
        self.assertTrue(self.editor.is_codex_draft(str(good)))
        for bad in (self.home / '.tmp7zTxGe.md', self.home / 'editor' / 'notes.md',
                    self.home / 'editor' / '.tmp7zTxGe.txt', self.home / 'other' / 'editor' / '.tmp7zTxGe.md',
                    Path('/tmp/.tmp7zTxGe.md')):
            self.assertFalse(self.editor.is_codex_draft(str(bad)), bad)

    def test_codex_home_via_symlink_or_dots_still_matches(self):
        link = self.home.parent / f'{self.home.name}-link'
        link.symlink_to(self.home)
        self.addCleanup(link.unlink)
        with patch.dict(os.environ, {'CODEX_HOME': str(link)}):
            self.assertTrue(self.editor.is_codex_draft(str(self.home / 'editor' / '.tmp7zTxGe.md')))
        self.assertTrue(self.editor.is_codex_draft(str(self.home / 'editor' / '..' / 'editor' / '.tmp7zTxGe.md')))

    def test_missing_fallback_editor_is_reported(self):
        with patch.object(self.editor.sys, 'argv', ['codex-editor', '/tmp/COMMIT_EDITMSG']), \
                patch.object(self.editor, 'user_editor', side_effect=FileNotFoundError), patch('sys.stderr'):
            self.assertEqual(self.editor.main(), 1)

    def test_other_files_open_in_a_normal_editor(self):
        with patch.object(self.editor.sys, 'argv', ['codex-editor', '/tmp/COMMIT_EDITMSG']), \
                patch.object(self.editor, 'take_pending', return_value=b'Hallo') as take, \
                patch.object(self.editor, 'user_editor', side_effect=SystemExit(0)) as user:
            with self.assertRaises(SystemExit):
                self.editor.main()
        self.assertEqual(user.call_args.args[0], ['/tmp/COMMIT_EDITMSG'])
        take.assert_not_called()

    def test_own_ctrl_g_opens_the_normal_editor(self):
        path = self.home / 'editor' / '.tmpAbC123.md'
        path.write_bytes(b'vorher')
        path.chmod(0o600)
        with patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'take_pending', return_value=None), \
                patch.object(self.editor, 'user_editor', side_effect=SystemExit(0)) as user:
            with self.assertRaises(SystemExit):
                self.editor.main()
        self.assertEqual(user.call_args.args[0], [str(path)])
        self.assertEqual(path.read_bytes(), b'vorher')

    def test_relay_text_lands_in_the_codex_draft(self):
        path = self.home / 'editor' / '.tmpAbC123.md'
        path.write_bytes(b'vorher')
        path.chmod(0o600)
        with patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'take_pending', return_value=b'Hallo Codex'):
            self.assertEqual(self.editor.main(), 0)
        self.assertEqual(path.read_bytes(), b'vorher\n\nHallo Codex')

    def test_failure_leaves_the_draft_and_reports(self):
        path = self.home / 'editor' / '.tmpAbC123.md'
        path.write_bytes(b'vorher')
        path.chmod(0o644)  # readable by others: refused
        with patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'take_pending', return_value=b'Hallo'), patch('sys.stderr'), \
                patch.object(self.editor, 'give_back') as give_back:
            self.assertEqual(self.editor.main(), 1)
        self.assertEqual(path.read_bytes(), b'vorher')
        give_back.assert_called_once_with(b'Hallo')

    def test_cwd_codex_editor_draft_is_accepted_and_folder_tightened(self):
        """codex-cli 0.177+ writes drafts under <cwd>/.codex/editor/.tmpXXXXXX.md with caller umask."""
        import tempfile
        work = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, work)
        ed_dir = work / '.codex/editor'
        ed_dir.mkdir(parents=True)
        ed_dir.chmod(0o755)
        path = ed_dir / '.tmpXyZ789.md'
        path.write_bytes(b'vorher')
        path.chmod(0o600)
        with patch.object(self.editor.Path, 'cwd', return_value=work), \
                patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'take_pending', return_value=b'Hallo Codex 0.177'):
            self.assertEqual(self.editor.main(), 0)
        self.assertEqual(path.read_bytes(), b'vorher\n\nHallo Codex 0.177')
        self.assertEqual(stat.S_IMODE(ed_dir.stat().st_mode), 0o700)

    def test_whisptastic_accepts_codex_as_host(self):
        self.assertIn('Codex', voice.HOSTS)


def load_draft_editor():
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    loader = SourceFileLoader('draft_editor', str(Path(__file__).with_name('draft-editor')))
    module = module_from_spec(spec_from_loader('draft_editor', loader))
    loader.exec_module(module)
    return module


class AgentTableTests(unittest.TestCase):
    """bridge.AGENTS is the one place that knows each terminal agent: name, editor key, draft file name."""

    def test_every_agent_is_a_host_whisptastic_accepts(self):
        import bridge
        for agent in bridge.AGENTS.values():
            self.assertIn(agent.host, voice.HOSTS)
        self.assertEqual(voice.HOSTS[:2], ('Pi', 'OMP'))

    def test_editor_keys_are_single_control_keys_never_letters(self):
        import bridge
        for name, agent in bridge.AGENTS.items():
            self.assertTrue(agent.key, name)
            # one control key each (ESC + control is Alt+key): a key press that cannot type a letter by itself
            self.assertTrue(all(b < 0x20 for b in agent.key), name)

    def test_draft_patterns(self):
        import bridge
        opencode, aider = bridge.AGENTS['opencode'].draft, bridge.AGENTS['aider'].draft
        agy, pi = bridge.AGENTS['agy'].draft, bridge.AGENTS['pi'].draft
        self.assertTrue(opencode.fullmatch('1795426085387.md'))
        self.assertTrue(aider.fullmatch('tmpa1b_c9z0.md'))
        self.assertTrue(agy.fullmatch('jetski-prompt-123456789.txt'))
        self.assertTrue(agy.fullmatch('jetski-prompt-0.txt'))
        self.assertTrue(pi.fullmatch('pi-editor-eUJRa9/prompt.md'))
        self.assertTrue(pi.fullmatch('pi-editor-Ab_1-9/prompt.md'))
        for bad in ('1795426085387.txt', '../1795426085387.md', '179542608538.md', 'x1795426085387.md'):
            self.assertFalse(opencode.fullmatch(bad), bad)
        for bad in ('tmpa1b_c9z.md', 'tmpA1B_C9Z0.md', 'tmpa1b_c9z0.txt', 'foo/tmpa1b_c9z0.md'):
            self.assertFalse(aider.fullmatch(bad), bad)
        for bad in ('jetski-prompt-.txt', 'jetski-prompt-abc.txt', 'jetski-prompt-123.md',
                    '../jetski-prompt-123.txt', 'foo/jetski-prompt-123.txt'):
            self.assertFalse(agy.fullmatch(bad), bad)
        for bad in ('prompt.md', 'pi-editor-short/prompt.md', 'pi-editor-eUJRa9/other.md',
                    '../pi-editor-eUJRa9/prompt.md', 'a/pi-editor-eUJRa9/prompt.md', 'pi-editor-eUJRa9/../prompt.md'):
            self.assertFalse(pi.fullmatch(bad), bad)


class DraftEditorTests(unittest.TestCase):
    """OpenCode and Aider write their draft into $TMPDIR, a private folder agent-voice made in the runtime folder."""

    def setUp(self):
        import bridge
        self.editor = load_draft_editor()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        self.folder = self.runtime / 'whisptastic-opencode.Ab12Cd34'
        self.folder.mkdir(mode=0o700)
        for p in (patch.object(self.editor, 'runtime_dir', return_value=self.runtime),
                  patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': str(self.folder)}),
                  patch.object(bridge, 'drop_typeahead'), patch.object(self.editor.os, 'isatty', return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.draft = self.folder / '1795426085387.md'
        self.draft.write_bytes(b'vorher')

    def run_editor(self, *args, pending=b'Hallo OpenCode'):
        with patch.object(self.editor.sys, 'argv', ['draft-editor', *args]), \
                patch.object(self.editor, 'take_pending', return_value=pending) as take, \
                patch.object(self.editor, 'user_editor', side_effect=SystemExit(0)) as user, patch('sys.stderr'):
            try:
                code = self.editor.main()
            except SystemExit:
                code = 'user editor'
        return code, take, user

    def test_relay_text_lands_in_the_draft_and_the_file_becomes_private(self):
        self.draft.chmod(0o644)  # OpenCode writes with the user's umask
        code, _, _ = self.run_editor('--agent=opencode', str(self.draft))
        self.assertEqual(code, 0)
        self.assertEqual(self.draft.read_bytes(), b'vorher\n\nHallo OpenCode')
        self.assertEqual(stat.S_IMODE(self.draft.stat().st_mode), 0o600)

    def test_own_editor_key_opens_the_normal_editor_without_our_argument(self):
        code, _, user = self.run_editor('--agent=opencode', str(self.draft), pending=None)
        self.assertEqual(code, 'user editor')
        self.assertEqual(user.call_args.args[0], [str(self.draft)])
        self.assertEqual(self.draft.read_bytes(), b'vorher')

    def test_other_files_open_in_a_normal_editor(self):
        for args in (['--agent=opencode', '/tmp/COMMIT_EDITMSG'], ['--agent=opencode', 'a', 'b'], ['/tmp/x.md'],
                     ['--agent=claude', str(self.draft)], ['--agent=nobody', str(self.draft)]):
            code, take, user = self.run_editor(*args)
            self.assertEqual(code, 'user editor', args)
            take.assert_not_called()
            expected = args[1:] if args[0].startswith('--agent=') else args
            self.assertEqual(user.call_args.args[0], expected, args)

    def test_only_this_sessions_folder_of_this_agent_is_accepted(self):
        other = self.runtime / 'whisptastic-opencode.Zz99Yy88'
        aider = self.runtime / 'whisptastic-aider.Ab12Cd34'
        for folder in (other, aider):
            folder.mkdir(mode=0o700)
        cases = [(other / '1795426085387.md', 'opencode'),  # another session
                 (aider / 'tmpa1b_c9z0.md', 'aider'),  # this session is OpenCode's
                 (self.folder / 'tmpa1b_c9z0.md', 'opencode'),  # Aider's name in OpenCode's folder
                 (self.folder / '..' / 'whisptastic-opencode.Ab12Cd34' / 'x.md', 'opencode')]
        for path, name in cases:
            self.assertFalse(self.editor.is_draft(name, self.editor.AGENTS[name], str(path)), path)
        self.assertTrue(self.editor.is_draft('opencode', self.editor.AGENTS['opencode'], str(self.draft)))
        self.assertTrue(self.editor.is_draft('opencode', self.editor.AGENTS['opencode'],
                                             str(self.folder / '..' / self.folder.name / self.draft.name)))
        self.assertFalse(self.editor.is_draft('opencode', self.editor.AGENTS['opencode'], self.draft.name))

    def test_folder_must_be_ours_by_name_place_and_mode(self):
        for value in ('', 'relative/whisptastic-opencode.Ab12Cd34', '/tmp/whisptastic-opencode.Ab12Cd34',
                      str(self.runtime / 'whisptastic-opencode.short'), str(self.runtime / 'whisptastic-aider.Ab12Cd34'),
                      str(self.runtime / 'whisptastic-opencode.Ab12/d34')):
            with patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': value}):
                with self.assertRaises(backend.VoiceError, msg=value):
                    self.editor.own_folder('opencode')
        self.folder.chmod(0o755)  # readable by others: refused, the dictation is given back
        with patch.object(self.editor, 'give_back') as give_back:
            code, _, _ = self.run_editor('--agent=opencode', str(self.draft))
        self.assertEqual(code, 1)
        give_back.assert_called_once_with(b'Hallo OpenCode')
        self.assertEqual(self.draft.read_bytes(), b'vorher')

    def test_symlinked_or_linked_draft_is_refused(self):
        target = self.runtime / 'elsewhere.md'
        target.write_bytes(b'fremd')
        self.draft.unlink()
        self.draft.symlink_to(target)
        with patch.object(self.editor, 'give_back') as give_back:
            code, _, _ = self.run_editor('--agent=opencode', str(self.draft))
        self.assertEqual((code, target.read_bytes()), (1, b'fremd'))
        give_back.assert_called_once()
        self.draft.unlink()
        os.link(target, self.draft)
        with patch.object(self.editor, 'give_back'):
            code, _, _ = self.run_editor('--agent=opencode', str(self.draft))
        self.assertEqual((code, target.read_bytes()), (1, b'fremd'))

    def test_agy_draft_is_appended_and_private(self):
        folder = self.runtime / 'whisptastic-agy.Ab12Cd34'
        folder.mkdir(mode=0o700)
        draft = folder / 'jetski-prompt-987654321.txt'
        draft.write_bytes(b'vorher')
        draft.chmod(0o644)
        with patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': str(folder)}):
            code, _, _ = self.run_editor('--agent=agy', str(draft), pending=b'Hallo Antigravity')
        self.assertEqual(code, 0)
        self.assertEqual(draft.read_bytes(), b'vorher\n\nHallo Antigravity')
        self.assertEqual(stat.S_IMODE(draft.stat().st_mode), 0o600)

    def test_pi_nested_draft_is_appended_and_hardened(self):
        folder = self.runtime / 'whisptastic-pi.Ab12Cd34'
        folder.mkdir(mode=0o700)
        sub = folder / 'pi-editor-eUJRa9'
        sub.mkdir(mode=0o700)
        draft = sub / 'prompt.md'
        draft.write_bytes(b'vorher')
        draft.chmod(0o644)
        with patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': str(folder)}):
            code, _, _ = self.run_editor('--agent=pi', str(draft), pending=b'Hallo Pi')
        self.assertEqual(code, 0)
        self.assertEqual(draft.read_bytes(), b'vorher\n\nHallo Pi')
        self.assertEqual(stat.S_IMODE(draft.stat().st_mode), 0o600)

        # A world-readable subdirectory or symlinked subdirectory must be refused.
        sub.chmod(0o755)
        with patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': str(folder)}), \
                patch.object(self.editor, 'give_back') as give_back:
            code, _, _ = self.run_editor('--agent=pi', str(draft), pending=b'Nochmals')
        self.assertEqual(code, 1)
        give_back.assert_called_once_with(b'Nochmals')
        self.assertEqual(draft.read_bytes(), b'vorher\n\nHallo Pi')

        target_dir = self.runtime / 'elsewhere-dir'
        target_dir.mkdir(mode=0o700)
        (target_dir / 'prompt.md').write_bytes(b'fremd')
        sym_sub = folder / 'pi-editor-Sym123'
        sym_sub.symlink_to(target_dir)
        with patch.dict(os.environ, {'WHISPTASTIC_AGENT_TMP': str(folder)}), \
                patch.object(self.editor, 'give_back') as give_back:
            code, _, _ = self.run_editor('--agent=pi', str(sym_sub / 'prompt.md'), pending=b'Geheim')
        self.assertEqual(code, 1)
        give_back.assert_called_once_with(b'Geheim')
        self.assertEqual((target_dir / 'prompt.md').read_bytes(), b'fremd')


class AgentRelayTests(unittest.TestCase):
    """relay.py --agent NAME presses that agent's editor key, and holds the text while the agent is busy."""

    def setUp(self):
        import bridge
        self.relay = load_relay()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        p = patch.object(bridge, 'runtime_dir', return_value=self.runtime)
        p.start()
        self.addCleanup(p.stop)

    def test_usage(self):
        with patch('sys.stderr'):
            for argv in (['relay.py', '--agent', 'nobody', '--', '/bin/true'], ['relay.py', '--agent', 'aider', '/bin/true'],
                         ['relay.py', '--agent', '--', '/bin/true'], ['relay.py', '--agent', 'aider', '--', 'true']):
                self.assertEqual(self.relay.main(argv), 2, argv)

    def test_agent_key_and_host_come_from_the_table(self):
        import bridge
        with patch.object(self.relay, 'Relay') as relay, patch.object(self.relay.os, 'isatty', return_value=True):
            relay.return_value.run.return_value = 0
            self.relay.main(['relay.py', '--agent', 'aider', '--', '/usr/bin/aider', '-v'])
            relay.assert_called_with('Aider', ['/usr/bin/aider', '-v'], bridge.AGENTS['aider'].key, True,
                                    bridge.AGENTS['aider'].question)
            self.relay.main(['relay.py', '--agent', 'opencode', '--', '/usr/bin/opencode'])
            relay.assert_called_with('OpenCode', ['/usr/bin/opencode'], bridge.AGENTS['opencode'].key, False, None)
            self.relay.main(['relay.py', '--agent', 'agy', '--', '/usr/bin/agy'])
            relay.assert_called_with('Antigravity', ['/usr/bin/agy'], bridge.AGENTS['agy'].key, False, None)
            self.relay.main(['relay.py', '--agent', 'pi', '--', '/usr/bin/pi'])
            relay.assert_called_with('Pi', ['/usr/bin/pi'], bridge.AGENTS['pi'].key, False, None)
            self.relay.main(['relay.py', 'Claude Code', '--', '/usr/bin/claude'])  # launchers before 1.11.0
            relay.assert_called_with('Claude Code', ['/usr/bin/claude'], b'\x07', False, None)

    def test_text_waits_while_the_agent_reads_lines_not_keys(self):
        import bridge
        import tty
        r = self.relay.Relay('Aider', ['/bin/true'], bridge.AGENTS['aider'].key)
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        r.master = master  # a fresh pseudo terminal is in line mode, like Aider while it answers
        with patch.dict(os.environ, {'WHISPTASTIC_RELAY': r.relay_id}):
            path = bridge.pending_path(r.relay_id, create=True)
            bridge.write_pending(path, b'Hallo')
            with patch.object(self.relay, 'notify') as notify:
                r.deliver(path)
                self.assertEqual(bytes(r.to_agent), b'')  # ^X^E would be echoed into the answer
                self.assertEqual(r.waiting, path)
                notify.assert_called_once_with(i18n.t('relay.agent_busy'))
                r.check_delivery()
                self.assertEqual(bytes(r.to_agent), b'')
                self.assertIsNone(bridge.take_pending())  # held outside the take window
                tty.setraw(slave)  # back at the prompt
                r.check_delivery()
            self.assertEqual(bytes(r.to_agent), b'\x18\x05')
            self.assertIsNone(r.waiting)
            self.assertEqual(bridge.take_pending(), b'Hallo')

    def test_aider_running_a_program_counts_as_busy(self):
        import tty
        r = self.relay.Relay('Aider', ['/bin/true'], b'\x18\x05', alone=True)
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        tty.setraw(slave)  # bash and vim read keys one by one as well
        r.master, r.pid = master, os.getpid()
        with patch.object(self.relay, 'children', side_effect=[[4242], [4243]]):
            self.assertTrue(r.agent_busy())  # keeper -> Aider -> bash: Ctrl+X Ctrl+E would run its line
        with patch.object(self.relay, 'children', side_effect=[[4242], []]):
            self.assertFalse(r.agent_busy())
        r.alone = False  # OpenCode keeps helpers running all the time, its key is harmless elsewhere
        with patch.object(self.relay, 'children', side_effect=AssertionError):
            self.assertFalse(r.agent_busy())

    def test_aider_question_counts_as_busy(self):
        import bridge
        import tty
        aider = bridge.AGENTS['aider']
        r = self.relay.Relay('Aider', ['/bin/true'], aider.key, question=aider.question)
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        tty.setraw(slave)
        r.master = master
        reads = []
        with patch.object(os, 'read', side_effect=lambda fd, n: reads.pop(0)), \
                patch.object(os, 'write', side_effect=lambda fd, data: len(data)):
            def shown(data):
                reads.append(data)
                self.assertTrue(r.from_agent())
            # measured with aider 0.86.2: the question, then prompt_toolkit redraws the same line
            shown(b'Tokens: 597 sent.\r\n\x1b[7mgreet.py\x1b[0m\r\n\x1b[?2004h\x1b[?25l\x1b[0m\x1b[J\x1b[0;38;5;40m'
                  b'Create new file? (Y)es/(N)o [Yes]:   \r\x1b[119C \r\x1b[35C\x1b[?7h\x1b[0m')
            self.assertTrue(r.agent_busy())  # ^X^E would put the dictation into the answer
            shown(b'\x1b[0;38;5;40my\x1b[0m')  # the answer typed so far, still in the same line
            self.assertTrue(r.agent_busy())
            shown(b'\r\n\x1b[?2004l\x1b[0mApplied edit to greet.py\r\n\x1b[?2004h\x1b[0m> \x1b[?7h')
            self.assertFalse(r.agent_busy())  # back at the prompt
            shown(b'\x1b]0;(Y)es/(N)o\x07')  # an escape sequence does not count as a question
            self.assertFalse(r.agent_busy())
        r.question = None  # OpenCode asks in dialogs, where its editor key does nothing
        r.shown = b'Create new file? (Y)es/(N)o [Yes]: '
        self.assertFalse(r.agent_busy())

    def test_children_reads_proc(self):
        child = subprocess.Popen(['/usr/bin/sleep', '5'])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertIn(child.pid, self.relay.children(os.getpid()))
        self.assertEqual(self.relay.children([999999999]), [])


class RelayHandoverTests(unittest.TestCase):
    """The relay reports the handover to the dictation window; a desktop notification only without a window."""

    def setUp(self):
        import bridge
        self.bridge = bridge
        self.relay = load_relay()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        p = patch.object(bridge, 'runtime_dir', return_value=self.runtime)
        p.start()
        self.addCleanup(p.stop)
        self.r = self.relay.Relay('OpenCode', ['/bin/true'], bridge.AGENTS['opencode'].key)
        self.window = self.r.window = self.fake_window()
        notify = patch.object(self.relay, 'notify')
        self.notify = notify.start()
        self.addCleanup(notify.stop)

    @staticmethod
    def fake_window(alive=True):
        return Mock(send=Mock(return_value=True), poll=Mock(return_value=alive), child=Mock())

    def sent(self, window=None):
        return [c.args if len(c.args) > 1 and c.args[1] else c.args[0] for c in (window or self.window).send.call_args_list]

    def pending(self):
        path = self.bridge.pending_path(self.r.relay_id, create=True)
        self.bridge.write_pending(path, b'Hallo')
        return path

    def test_report_goes_to_the_window_and_falls_back_to_a_notification(self):
        self.r.report('late')
        self.r.report('not_taken')
        self.assertEqual(self.sent(), ['late', 'not_taken'])
        self.notify.assert_not_called()
        self.window.send.return_value = False  # closed with ×, crashed or not reading
        self.r.report('not_taken')
        self.window.close.assert_called_once()
        self.assertIsNone(self.r.window)
        self.assertEqual(self.r.closing, [self.window])
        self.notify.assert_called_once_with(i18n.t('relay.not_taken', keys=load_relay().keytest.dictation_keys()))
        self.r.report('late')
        self.r.report('done')
        self.r.report('waiting', 'editor')
        self.assertEqual(self.notify.call_args_list[1:], [unittest.mock.call(i18n.t('relay.editor_open'))])

    def test_slow_handover_turns_late_then_not_taken_then_done(self):
        path = self.pending()
        self.r.deliver(path)
        self.assertEqual(bytes(self.r.to_agent), b'\x1b\x07')
        self.assertEqual(self.sent(), ['delivering'])
        self.assertEqual((self.relay.LATE_SECONDS, self.relay.FAIL_SECONDS), (2, 6))
        self.assertLess(self.relay.FAIL_SECONDS, self.relay.TAKE_SECONDS)
        start = self.r.delivery[2]
        for elapsed, expected in ((1, []), (2.1, ['late']), (3, []), (6.1, ['not_taken']), (7, [])):
            with patch.object(self.relay.time, 'monotonic', return_value=start + elapsed):
                self.window.send.reset_mock()
                self.r.check_delivery()
                self.assertEqual(self.sent(), expected, elapsed)
        path.unlink()  # the agent took it after all, before TAKE_SECONDS
        with patch.object(self.relay.time, 'monotonic', return_value=start + 7.5):
            self.r.check_delivery()
        self.assertEqual(self.sent(), ['done'])
        self.assertIsNone(self.r.delivery)
        self.notify.assert_not_called()

    def test_deadline_reports_not_taken_once(self):
        path = self.pending()
        self.r.deliver(path)
        start = self.r.delivery[2]
        with patch.object(self.relay.time, 'monotonic', return_value=start + 9):
            self.r.check_delivery()  # straight past the deadline (the relay was stopped meanwhile)
        self.assertEqual(self.sent(), ['delivering', 'not_taken'])
        self.assertTrue(path.exists())  # offered again by the next key
        with patch.dict(os.environ, {'WHISPTASTIC_RELAY': self.r.relay_id}):
            self.assertIsNone(self.bridge.take_pending())  # but never to the user's own editor key
        self.assertTrue(path.exists())

    def test_done_only_after_the_editor_wrote_the_draft(self):
        env = patch.dict(os.environ, {'WHISPTASTIC_RELAY': self.r.relay_id})  # what the agent's editor sees
        env.start()
        self.addCleanup(env.stop)
        path = self.pending()
        self.r.deliver(path)
        self.assertEqual(self.bridge.take_pending(), b'Hallo')
        self.r.check_delivery()
        self.assertEqual(self.sent(), ['delivering'])  # taken but not yet written: a failed write must not say done
        self.bridge.taken()
        self.r.check_delivery()
        self.assertEqual(self.sent(), ['delivering', 'done'])

    def test_editor_that_died_after_taking_gives_the_text_back(self):
        env = patch.dict(os.environ, {'WHISPTASTIC_RELAY': self.r.relay_id})  # what the agent's editor sees
        env.start()
        self.addCleanup(env.stop)
        path = self.pending()
        self.r.deliver(path)
        self.assertEqual(self.bridge.take_pending(), b'Hallo')
        self.addCleanup(self.bridge._release)
        late = self.r.delivery[2] + self.relay.TAKE_SECONDS + 1
        with patch.object(self.relay.time, 'monotonic', return_value=late):
            self.r.check_delivery()
        self.assertFalse(path.exists())  # the editor still holds it (slow machine): never offered twice
        self.assertIsNotNone(self.r.delivery)
        self.bridge._release()  # the editor ended without confirming
        with patch.object(self.relay.time, 'monotonic', return_value=late):
            self.r.check_delivery()
        self.assertEqual(self.sent(), ['delivering', 'not_taken'])
        self.assertEqual(json.loads(path.read_bytes())['text'], 'Hallo')  # the next key offers it again
        self.assertFalse(self.bridge.taking_path(path).exists())

    def not_taken(self):
        """A delivery the agent did not take (a dialog was open): its pending path."""
        path = self.pending()
        self.r.deliver(path)
        with patch.object(self.relay.time, 'monotonic', return_value=self.r.delivery[2] + self.relay.TAKE_SECONDS + 1):
            self.r.check_delivery()
        self.assertEqual(self.sent(), ['delivering', 'not_taken'])
        self.r.to_agent.clear()
        return path

    def test_escape_closes_the_error_window_and_inserts_nothing(self):
        path = self.not_taken()
        self.r.escaped()  # Esc went to the agent (closes its dialog) and closes the window too
        self.window.close.assert_called_once()
        self.assertIsNone(self.r.window)
        self.assertEqual(bytes(self.r.to_agent), b'')  # nothing typed, no editor key
        self.assertTrue(path.exists())  # kept for the next dictation key
        self.r.check_delivery()
        self.assertEqual(bytes(self.r.to_agent), b'')
        self.notify.assert_not_called()

    def test_escape_closes_a_failed_window(self):
        self.r.report('failed')
        self.r.escaped()
        self.window.close.assert_called_once()

    def test_escape_without_an_error_leaves_the_window(self):
        self.r.escaped()  # the agent's own Esc (Claude: interrupt) with nothing shown
        path = self.pending()
        self.r.deliver(path)
        self.r.escaped()  # while it is inserted
        self.r.report('waiting', 'busy')
        self.r.escaped()  # while it waits: × closes it, the text still comes
        self.window.close.assert_not_called()

    def test_escape_after_the_error_turned_into_inserting_leaves_the_window(self):
        self.not_taken()
        self.r.report('delivering')  # the next dictation key offered it again into the same window
        self.r.escaped()
        self.window.close.assert_not_called()

    def test_escape_after_the_window_was_closed_closes_nothing_new(self):
        self.not_taken()
        self.r.close_window()  # × or Ctrl+Z
        new = self.r.window = self.fake_window()  # a later window, before any report
        self.r.escaped()
        new.close.assert_not_called()

    def test_waiting_expires_in_the_window(self):
        path = self.pending()
        with patch.object(self.r, 'blocked', return_value='busy'):
            self.r.deliver(path)
            self.r.waiting_until = time.monotonic() - 1
            self.r.check_delivery()
        self.assertEqual(self.sent(), [('waiting', 'busy'), 'not_taken'])
        self.notify.assert_not_called()

    def test_result_from_the_thread_hands_the_window_to_the_main_loop(self):
        self.r.window = None
        window = self.fake_window()
        with patch.dict(os.environ, {'WHISPTASTIC_RELAY': self.r.relay_id}):
            self.r.results.put((b'Hallo', None, window))
            self.r.handle_results()
        self.assertIs(self.r.window, window)
        self.assertEqual(self.sent(window), ['delivering'])
        failed = self.fake_window()
        self.r.results.put((None, True, failed))
        self.r.handle_results()
        self.assertEqual(self.sent(failed), ['failed'])  # shown red in the window, not as a notification
        cancelled = self.fake_window(alive=False)
        self.r.results.put((None, None, cancelled))
        self.r.handle_results()
        self.assertIn(cancelled, self.r.closing)  # ended by itself (Esc) or by Ctrl+Z: only reaped, never adopted
        self.assertIsNone(self.r.window)
        never = Mock(child=None)  # whisptastic could not even start
        self.r.results.put((None, True, never))
        self.r.handle_results()
        self.notify.assert_called_once_with(i18n.t('relay.failed'))

    def test_new_dictation_closes_an_error_window_and_offers_again_into_it(self):
        path = self.pending()
        old = time.time() - self.bridge.TAKE_SECONDS - 1
        os.utime(path, (old, old))  # not taken
        with patch.object(self.relay.threading, 'Thread') as thread:
            self.r.pressed()  # first key: the same text again, shown in the open window
            thread.assert_not_called()
            self.assertEqual(self.sent(), ['delivering'])
            self.r.delivery = None
            self.r.pressed()  # second key: a new dictation
            thread.assert_called_once()
        self.window.close.assert_called_once()
        self.assertIsNone(self.r.window)
        self.assertIs(thread.call_args.kwargs['args'][0], self.r.dictation)

    def test_text_that_vanished_before_the_key_is_reported(self):
        path = self.pending()
        path.unlink()
        self.r.deliver(path)
        self.assertEqual(self.sent(), ['failed'])  # never an endless "Inserting"
        self.assertIsNone(self.r.delivery)

    def test_a_new_reason_to_wait_is_shown(self):
        path = self.pending()
        with patch.object(self.r, 'blocked', return_value='editor'):
            self.r.deliver(path)
            self.r.check_delivery()
        with patch.object(self.r, 'blocked', return_value='busy'):
            self.r.check_delivery()
            self.r.check_delivery()
        self.assertEqual(self.sent(), [('waiting', 'editor'), ('waiting', 'busy')])

    def test_a_window_that_ended_by_itself_is_no_error_any_more(self):
        self.r.report('not_taken')
        self.window.poll.return_value = False  # closed after its 30 seconds
        self.r.tend_windows()
        self.assertFalse(self.r.alert)

    def test_ended_windows_are_reaped(self):
        closed = self.fake_window()
        self.r.closing = [closed]
        self.window.poll.return_value = False
        closed.poll.return_value = False
        self.r.signals = [signal.SIGCHLD]
        with patch.object(self.r, 'reap'):
            self.r.handle_signals()
        self.assertIsNone(self.r.window)
        self.assertEqual(self.r.closing, [])

    def test_ctrl_z_closes_the_window(self):
        dictation = self.r.dictation = self.fake_window()
        self.r.pid, self.r.master = 999999999, -1
        with patch.object(self.relay.os, 'killpg'), patch.object(self.relay.termios, 'tcgetattr'), \
                patch.object(self.r, 'raw'), patch.object(self.r, 'restore'), patch.object(self.r, 'send'), \
                patch.object(self.relay.select, 'select', return_value=([], [], [])), \
                patch.object(self.relay, 'window_size', return_value=None):
            self.r.suspend()
        self.window.close.assert_called_once()
        dictation.close.assert_called_once()  # a window still recording: its own session would keep it open


class AgentVoiceLauncherTests(unittest.TestCase):
    """bin/agent-voice with a fake harness: private TMPDIR, our editor, the user's editor kept, OpenCode's extra key."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='home'))
        self.addCleanup(shutil.rmtree, self.base)
        here = Path(__file__).resolve().parent
        share = self.base / '.local/share/whisptastic'
        (share / 'bin').mkdir(parents=True)
        for f in ('relay.py', 'bridge.py', 'backend.py', 'hotkey.py', 'keytest.py', 'i18n.py', 'dictionary.py'):
            (share / f).symlink_to(here / f)
        (share / 'bin/agent-voice').symlink_to(here / 'bin/agent-voice')
        self.bin = self.base / 'bin'
        self.bin.mkdir()
        self.out = self.base / 'seen.json'
        for name in ('opencode', 'aider', 'agy', 'pi'):
            fake = self.bin / name
            fake.write_text('#!/usr/bin/python3\nimport json, os, sys\n'
                            f'json.dump({{"argv": sys.argv[1:], "env": dict(os.environ), '
                            f'"tmp_mode": oct(os.stat(os.environ["TMPDIR"]).st_mode & 0o777)}}, open({str(self.out)!r}, "w"))\n')
            fake.chmod(0o755)
        self.env = private_env(self, self.base)
        self.env['PATH'] = f'{self.bin}:/usr/bin'
        for k in ('VISUAL', 'EDITOR', 'WHISPTASTIC_USER_EDITOR', 'OPENCODE_CLI_CONFIG_CONTENT', 'WHISPTASTIC_AGENT_VOICE'):
            self.env.pop(k, None)

    def launch(self, *args, **env):
        result = subprocess.run([str(self.base / '.local/share/whisptastic/bin/agent-voice'), *args],
                                env={**self.env, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=20)
        seen = json.loads(self.out.read_text()) if self.out.exists() else None
        if self.out.exists():
            self.out.unlink()
        return result, seen

    def test_aider_runs_with_a_private_draft_folder_and_our_editor(self):
        result, seen = self.launch('aider', '--model', 'x', VISUAL='vim -u NONE')
        self.assertEqual(result.returncode, 0, result.stderr)
        env = seen['env']
        self.assertEqual(seen['argv'], ['--model', 'x'])
        tmp = Path(env['TMPDIR'])
        self.assertEqual(tmp, Path(env['WHISPTASTIC_AGENT_TMP']))
        self.assertEqual(tmp.parent, Path(self.env['XDG_RUNTIME_DIR']))
        self.assertRegex(tmp.name, r'^whisptastic-aider\.[A-Za-z0-9]{8}$')
        self.assertEqual(seen['tmp_mode'], '0o700')
        share = self.base / '.local/share/whisptastic'
        self.assertEqual(env['VISUAL'], f'{share}/draft-editor --agent=aider')
        self.assertEqual(env['EDITOR'], env['VISUAL'])
        self.assertEqual(env['WHISPTASTIC_USER_EDITOR'], 'vim -u NONE')
        self.assertNotIn('OPENCODE_CLI_CONFIG_CONTENT', env)
        self.assertFalse(tmp.exists())  # removed when the harness ended

    def test_opencode_gets_one_extra_editor_key_merged_into_user_settings(self):
        _, seen = self.launch('opencode')
        self.assertEqual(json.loads(seen['env']['OPENCODE_CLI_CONFIG_CONTENT']),
                         {'keybinds': {'prompt.editor': '<leader>e,ctrl+alt+g'}})
        own = json.dumps({'tabs': {'mode': 'off'}, 'keybinds': {'prompt.editor': 'ctrl+e'}})
        _, seen = self.launch('opencode', OPENCODE_CLI_CONFIG_CONTENT=own)
        self.assertEqual(json.loads(seen['env']['OPENCODE_CLI_CONFIG_CONTENT']),
                         {'tabs': {'mode': 'off'}, 'keybinds': {'prompt.editor': 'ctrl+e,ctrl+alt+g'}})
        result, seen = self.launch('opencode', OPENCODE_CLI_CONFIG_CONTENT='[1]')
        self.assertEqual(seen['env']['OPENCODE_CLI_CONFIG_CONTENT'], '[1]')  # left alone, reported
        self.assertIn('OPENCODE_CLI_CONFIG_CONTENT', result.stderr)

    def test_opencode_runs_its_own_server_unless_one_is_given(self):
        # its background service would outlive the session with this environment (deleted TMPDIR, relay id)
        _, seen = self.launch('opencode', '-c', 'my dir')
        self.assertEqual(seen['argv'], ['--standalone', '-c', 'my dir'])
        for given in (['--server', 'http://127.0.0.1:4096'], ['--server=http://127.0.0.1:4096'], ['--standalone']):
            _, seen = self.launch('opencode', *given)
            self.assertEqual(seen['argv'], given)
        _, seen = self.launch('aider', '--model', 'x')
        self.assertEqual(seen['argv'], ['--model', 'x'])

    def test_agy_and_pi_run_with_a_private_draft_folder_and_our_editor(self):
        here = Path(__file__).resolve().parent
        share = self.base / '.local/share/whisptastic'
        for name, extra in (('agy', ['--continue']), ('pi', ['--no-session'])):
            with self.subTest(agent=name):
                wrapper = here / 'bin' / f'{name}-voice'
                self.assertTrue(wrapper.is_file() and os.access(wrapper, os.X_OK), wrapper)
                result, seen = self.launch(name, *extra, VISUAL='vim -u NONE')
                self.assertEqual(result.returncode, 0, result.stderr)
                env = seen['env']
                self.assertEqual(seen['argv'], extra)
                tmp = Path(env['TMPDIR'])
                self.assertEqual(tmp, Path(env['WHISPTASTIC_AGENT_TMP']))
                self.assertEqual(tmp.parent, Path(self.env['XDG_RUNTIME_DIR']))
                self.assertRegex(tmp.name, rf'^whisptastic-{name}\.[A-Za-z0-9]{{8}}$')
                self.assertEqual(seen['tmp_mode'], '0o700')
                self.assertEqual(env['VISUAL'], f'{share}/draft-editor --agent={name}')
                self.assertEqual(env['EDITOR'], env['VISUAL'])
                self.assertEqual(env['WHISPTASTIC_USER_EDITOR'], 'vim -u NONE')
                self.assertFalse(tmp.exists())

    def test_inside_another_launcher_the_users_editor_stays(self):
        _, seen = self.launch('aider', VISUAL='/x/agent-editor', WHISPTASTIC_USER_EDITOR='emacs -nw')
        self.assertEqual(seen['env']['WHISPTASTIC_USER_EDITOR'], 'emacs -nw')

    def test_refusals(self):
        result, seen = self.launch('claude')
        self.assertEqual((result.returncode, seen), (2, None))
        result, seen = self.launch('aider', WHISPTASTIC_AGENT_VOICE='1')
        self.assertEqual((result.returncode, seen), (1, None))
        result, seen = self.launch('aider', PATH='/usr/bin')
        self.assertEqual((result.returncode, seen), (127, None))
        odd = self.base / 'my home'
        (odd / '.local/share').mkdir(parents=True)
        (odd / '.local/share/whisptastic').symlink_to(self.base / '.local/share/whisptastic')
        result, seen = self.launch('aider', HOME=str(odd))
        self.assertEqual((result.returncode, seen), (1, None))

    def test_crashed_sessions_folder_is_cleaned_up_a_live_one_kept(self):
        import fcntl
        runtime = Path(self.env['XDG_RUNTIME_DIR'])
        dead, live = runtime / 'whisptastic-aider.Dead0000', runtime / 'whisptastic-aider.Live0000'
        for folder in (dead, live):
            folder.mkdir(mode=0o700)
            (folder / '.lock').touch()
        fd = os.open(live / '.lock', os.O_RDWR)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self.launch('aider')
        self.assertFalse(dead.exists())
        self.assertTrue(live.exists())


def time_now():
    import time
    return time.time()


class ClaudeVoiceLauncherTests(unittest.TestCase):
    """bin/whisptastic-agent: its own folders stay private, Claude and its tools keep the user's umask."""

    def test_claude_keeps_the_users_umask_and_gets_a_private_draft_folder(self):
        base = Path(tempfile.mkdtemp(prefix='home'))
        self.addCleanup(shutil.rmtree, base)
        here = Path(__file__).resolve().parent
        share = base / '.local/share/whisptastic'
        (share / 'bin').mkdir(parents=True)
        for f in ('relay.py', 'bridge.py', 'backend.py', 'hotkey.py', 'keytest.py', 'i18n.py', 'dictionary.py'):
            (share / f).symlink_to(here / f)
        (share / 'bin/whisptastic-agent').symlink_to(here / 'bin/whisptastic-agent')
        fakes = base / 'bin'
        fakes.mkdir()
        out = base / 'seen.json'
        claude = fakes / 'claude'
        claude.write_text('#!/usr/bin/python3\nimport json, os\n'
                          f'json.dump({{"umask": oct(os.umask(0)), "tmp": os.environ["TMPDIR"], '
                          f'"tmp_mode": oct(os.stat(os.environ["TMPDIR"]).st_mode & 0o777)}}, open({str(out)!r}, "w"))\n')
        claude.chmod(0o755)
        env = private_env(self, base)
        env['PATH'] = f'{fakes}:/usr/bin'
        result = subprocess.run([str(share / 'bin/whisptastic-agent'), 'claude'], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=20, preexec_fn=lambda: os.umask(0o022))
        self.assertEqual(result.returncode, 0, result.stderr)
        seen = json.loads(out.read_text())
        self.assertEqual(seen['umask'], '0o22')
        self.assertEqual(seen['tmp_mode'], '0o700')
        self.assertRegex(Path(seen['tmp']).name, r'^whisptastic-claude\.[A-Za-z0-9]{8}$')
        self.assertFalse(Path(seen['tmp']).exists())


class RelayProtocolTests(unittest.TestCase):
    """voice.py --relay: state lines from the relay on stdin, at most 256 bytes each, 4 KiB buffered."""

    def test_lines_are_parsed_across_reads(self):
        reader = voice.RelayInput()
        self.assertEqual(reader.feed(b'{"state":"deliv'), [])
        self.assertEqual(reader.feed(b'ering"}\n{"state":"late"}\n{"state":"done"'), [('delivering', None), ('late', None)])
        self.assertEqual(reader.feed(b'}\n'), [('done', None)])

    def test_waiting_carries_a_known_reason_only(self):
        reader = voice.RelayInput()
        self.assertEqual(reader.feed(b'{"state":"waiting","reason":"editor"}\n{"state":"waiting","reason":"busy"}\n'
                                     b'{"state":"waiting","reason":"x"}\n{"state":"waiting"}\n'),
                         [('waiting', 'editor'), ('waiting', 'busy'), ('waiting', 'busy'), ('waiting', 'busy')])
        self.assertEqual(reader.feed(b'{"state":"late","reason":"editor","extra":1}\n'), [('late', None)])

    def test_broken_unknown_and_oversized_lines_are_ignored(self):
        reader = voice.RelayInput()
        junk = (b'{"state":"exit"}\n', b'not json\n', b'\xff\xfe\n', b'["done"]\n', b'{"state":["done"]}\n',
                b'{"state":"done","pad":"' + b'x' * 300 + b'"}\n', b'\n', b'{"state":"DONE"}\n')
        for line in junk:
            self.assertEqual(reader.feed(line), [], line)
        self.assertEqual(reader.feed(b'{"state":"failed"}\n'), [('failed', None)])

    def test_overlong_line_is_dropped_even_when_it_arrives_in_pieces(self):
        reader = voice.RelayInput()
        self.assertEqual(reader.feed(b'{"state":"done","x":"' + b'x' * 300), [])
        self.assertEqual(reader.feed(b'"}\n{"state":"late"}\n'), [('late', None)])  # rest of the long line dropped
        self.assertEqual(reader.feed(b'y' * 5000), [])
        self.assertLessEqual(len(reader.buffer), voice.RelayInput.BUFFER)
        self.assertEqual(reader.feed(b'{"state":"done"}\n{"state":"done"}\n'), [('done', None)])

    def test_view_per_state(self):
        delivering = voice.relay_view('delivering', None, 'OpenCode')
        late = voice.relay_view('late', None, 'OpenCode')
        busy = voice.relay_view('waiting', 'busy', 'Aider')
        editor = voice.relay_view('waiting', 'editor', 'Aider')
        refused = voice.relay_view('not_taken', None, 'OpenCode')
        aider = voice.relay_view('not_taken', None, 'Aider')
        failed = voice.relay_view('failed', None, 'Codex')
        self.assertEqual((delivering.style, delivering.sound, delivering.title), ('processing', False, 'Wird eingefügt …'))
        self.assertEqual((late.style, late.sound), ('processing', False))
        self.assertIn('OpenCode übernimmt den Text noch nicht', late.detail)
        self.assertEqual((busy.style, busy.sound, busy.title), ('processing', False, 'Wartet auf Aider'))
        self.assertIn('trotzdem', busy.detail)
        self.assertIn('Editor', editor.detail)
        self.assertEqual((refused.style, refused.sound, refused.title), ('alert', True, 'Nicht übernommen'))
        self.assertIn('In OpenCode ist ein Dialog offen. Schließen, dann fügt Meta+Leertaste oder Strg+Alt+V den Text ein',
                      refused.detail)
        self.assertTrue(refused.detail.endswith('Esc oder\xa0×\xa0schließt'))  # one Esc: the agent's dialog and the window
        self.assertIn('Sobald es bereit ist: Meta+Leertaste oder Strg+Alt+V.', aider.detail)
        with patch.object(hotkey, 'configured', return_value=None):  # no extra key: only the fixed one is named
            self.assertIn('dann fügt Strg+Alt+V den Text ein', voice.relay_view('not_taken', None, 'Codex').detail)
        self.assertNotEqual(aider.detail, refused.detail.replace('OpenCode', 'Aider'))  # Aider has no dialogs
        self.assertEqual((failed.style, failed.sound, failed.title), ('alert', True, 'Diktat fehlgeschlagen'))
        self.assertEqual(failed.detail.split('\n')[0], 'Nichts eingefügt.')
        for view in (delivering, late, busy, editor, refused, aider, failed):
            self.assertNotIn('{', view.title + view.detail + view.kicker)


class RelayWindowTests(unittest.TestCase):
    """voice.py --relay with real widgets: the text goes out at once, the window stays and shows the handover."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='OpenCode', language='de', relay=True))
        self.addCleanup(self.w.window.destroy)
        self.in_r, self.in_w = os.pipe()
        self.out_r, self.out_w = os.pipe()
        for fd in (self.in_r, self.out_r, self.out_w):
            self.addCleanup(os.close, fd)
        self.addCleanup(lambda: self.in_w is not None and os.close(self.in_w))
        os.set_blocking(self.in_r, False)
        self.w.in_fd, self.w.out_fd = self.in_r, self.out_w
        self.w.audio = SimpleNamespace(segments=1, size=64000, close=Mock())
        self.w.player = Mock()
        lock = Path(tempfile.mkdtemp()) / 'whisptastic.lock'
        self.addCleanup(shutil.rmtree, lock.parent)
        self.lock_path = lock
        self.w.lock = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        import fcntl
        fcntl.flock(self.w.lock, fcntl.LOCK_EX)
        self.layer = patch.object(voice, 'LayerShell')
        self.shell = self.layer.start()
        self.addCleanup(self.layer.stop)
        self.w.layered = True
        self.w.state, self.w.payload, self.w.held = 'transcribe', 'Hallo Welt', set()

    def send(self, *lines):
        os.write(self.in_w, b''.join(json.dumps(line).encode() + b'\n' for line in lines))

    def classes(self):
        return set(self.w.stateful[0].get_css_classes())

    def test_text_goes_out_at_once_and_the_window_lets_go_of_keyboard_and_lock(self):
        self.assertTrue(self.w.tick())
        self.assertEqual(os.read(self.out_r, 4096), b'{"version": 1, "text": "Hallo Welt"}\n')
        self.assertEqual(self.w.state, 'handed')
        self.shell.set_keyboard_mode.assert_called_with(self.w.window, self.shell.KeyboardMode.NONE)
        self.assertIsNone(self.w.lock)
        other = os.open(self.lock_path, os.O_RDWR)
        self.addCleanup(os.close, other)
        import fcntl
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # another terminal can dictate now
        self.assertIsNone(self.w.audio)
        self.assertEqual(self.w.status.get_text(), 'Wird eingefügt …')
        self.assertEqual(self.w.detail.get_text(), 'In OpenCode')
        self.assertEqual(self.w.elapsed.get_text(), '00:02')  # the recorded length stays
        self.assertFalse(self.w.controls.get_visible())  # keys reach the terminal now, no key hints
        self.assertFalse(self.w.mic_chip.get_visible())
        self.assertTrue(self.w.close_button.get_visible())

    def test_states_from_the_relay(self):
        self.w.tick()
        self.send({'state': 'late'})
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.detail.get_text(), 'OpenCode übernimmt den Text noch nicht …')
        self.assertIn('processing', self.classes())
        self.w.player.play.assert_not_called()
        self.send({'state': 'not_taken'})
        self.w.tick()
        self.assertIn('alert', self.classes())
        self.assertEqual(self.w.status.get_text(), 'Nicht übernommen')
        self.w.player.play.assert_called_once_with('serious')
        self.send({'state': 'not_taken'})
        self.w.tick()
        self.w.player.play.assert_called_once()  # not twice for the same error
        self.send({'state': 'delivering'}, {'state': 'failed'})  # offered again, failed again: a new error
        self.w.tick()
        self.assertEqual(self.w.player.play.call_count, 2)
        self.send({'state': 'done'})
        self.assertFalse(self.w.tick())
        self.assertEqual((self.w.state, self.w.exit_code), ('closed', 0))

    def test_waiting_and_closing_on_eof(self):
        self.w.tick()
        self.send({'state': 'waiting', 'reason': 'editor'})
        self.w.tick()
        self.assertEqual(self.w.kicker.get_text(), 'WARTET')
        self.assertEqual(self.w.status.get_text(), 'Wartet auf OpenCode')
        self.assertIn('Editor', self.w.detail.get_text())
        os.close(self.in_w)
        self.in_w = None
        self.assertFalse(self.w.tick())  # relay gone: the window closes
        self.assertEqual(self.w.state, 'closed')

    def test_error_closes_after_its_time_and_with_the_sound_setting(self):
        self.w.tick()
        with patch('voice.load_settings', return_value={'error_sound': 'off'}):
            self.send({'state': 'not_taken'})
            self.w.tick()
        self.w.player.play.assert_called_once_with('off')  # Player stays silent for off
        self.w.deadline = time.monotonic() - 1
        self.assertFalse(self.w.tick())

    def test_pill_shows_errors_in_the_studio(self):
        self.w.toggle_view('pill')
        self.w.tick()
        self.assertEqual(self.w.view, 'pill')  # a quick handover stays small
        self.send({'state': 'not_taken'})
        self.w.tick()
        self.assertEqual(self.w.view, 'studio')

    def test_lines_before_the_handover_are_ignored_only_eof_counts(self):
        self.w.state, self.w.payload = 'pause', None
        self.send({'state': 'done'}, {'state': 'failed'})
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'pause')
        os.close(self.in_w)
        self.in_w = None
        self.assertFalse(self.w.tick())

    def test_without_layer_shell_the_window_closes_as_before(self):
        self.w.layered = False  # a normal window cannot give the keyboard back
        self.assertFalse(self.w.tick())
        self.assertEqual((self.w.state, self.w.exit_code), ('closed', 0))
        self.assertTrue(self.w.result_due())  # the text goes out on exit, as without --relay

    def test_a_failure_after_the_text_went_out_never_says_nothing_inserted(self):
        self.shell.set_keyboard_mode.side_effect = RuntimeError('compositor')
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, 'handed')
        self.assertEqual(self.w.status.get_text(), 'Wird eingefügt …')
        self.w.player.play.assert_not_called()
        self.send({'state': 'done'})
        self.assertFalse(self.w.tick())
        self.assertEqual(self.w.exit_code, 0)

    def test_handed_text_is_not_printed_again_on_exit(self):
        self.w.tick()
        self.send({'state': 'done'})
        self.w.tick()
        self.assertFalse(self.w.result_due())

    def test_window_errors_play_the_sound_in_every_mode(self):
        self.w.args.relay = False
        self.w.fail(backend.VoiceError('kaputt'))
        self.w.player.play.assert_called_once_with('serious')

    def test_relay_only_for_terminal_agents(self):
        for argv in (['voice.py', '--relay'], ['voice.py', '--host', 'OMP', '--relay']):
            with patch('sys.argv', argv), patch.object(voice, 'harden_process'):
                self.assertEqual(voice.main(), 2, argv)


class SoundTests(unittest.TestCase):
    """Error sound: a fixed choice of three bundled files, played by pw-play without shell or user data."""

    def setUp(self):
        import sound
        self.sound = sound

    def test_choice_falls_back_to_the_default(self):
        self.assertEqual(self.sound.choice({}), 'serious')
        for value in ('bell', 'error', 'serious', 'off'):
            self.assertEqual(self.sound.choice({'error_sound': value}), value)
        for value in ('loud', '', None, 3, ['bell'], '../dialog-error', 'Bell'):
            self.assertEqual(self.sound.choice({'error_sound': value}), 'serious', value)

    def test_paths_only_point_at_the_three_bundled_files(self):
        folder = Path(self.sound.__file__).with_name('sounds')
        self.assertEqual({name: self.sound.path(name) for name in self.sound.CHOICES}, {
            'off': None, 'bell': folder / 'bell-window-system.oga', 'error': folder / 'dialog-error.oga',
            'serious': folder / 'dialog-error-serious.oga'})
        for name in ('../x', '/etc/passwd', 'dialog-error.oga', '', None):
            self.assertIsNone(self.sound.path(name))
        for name in ('bell', 'error', 'serious'):
            data = self.sound.path(name).read_bytes()
            self.assertTrue(data.startswith(b'OggS'))  # shipped unchanged, Ogg Vorbis
            self.assertIn('CC-BY-SA-4.0', self.sound.path(name).with_suffix('.oga.license').read_text())
        self.assertTrue((folder.parent / 'LICENSES/CC-BY-SA-4.0.txt').is_file())

    def test_play_runs_pw_play_without_shell_and_with_a_minimal_environment(self):
        player = self.sound.Player()
        child = MagicMock(pid=4242)
        env = {'XDG_RUNTIME_DIR': '/run/user/1', 'PIPEWIRE_RUNTIME_DIR': '/run/pw', 'HOME': '/h', 'LD_PRELOAD': 'x'}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(self.sound.subprocess, 'Popen', return_value=child) as popen, \
                patch.object(self.sound.GLib, 'child_watch_add') as watch, \
                patch.object(self.sound.os, 'access', return_value=True):
            self.assertTrue(player.play('error'))
            self.assertFalse(player.play('serious'))  # one sound at a time
            watch.call_args[0][2](4242, 0)  # pw-play ended and was reaped
            self.assertTrue(player.play('bell'))
            self.assertFalse(self.sound.Player().play('off'))
        argv, kwargs = popen.call_args_list[0][0][0], popen.call_args_list[0][1]
        self.assertEqual(argv, ['/usr/bin/pw-play', str(self.sound.path('error'))])
        self.assertEqual(kwargs['env'], {'XDG_RUNTIME_DIR': '/run/user/1', 'PIPEWIRE_RUNTIME_DIR': '/run/pw'})
        self.assertEqual(kwargs['cwd'], '/')
        self.assertTrue(kwargs['start_new_session'])
        self.assertNotIn('shell', kwargs)
        for stream in ('stdin', 'stdout', 'stderr'):
            self.assertEqual(kwargs[stream], subprocess.DEVNULL)
        self.assertEqual(popen.call_count, 2)

    def test_missing_player_or_file_stays_silent(self):
        player = self.sound.Player()
        with patch.object(self.sound.subprocess, 'Popen') as popen:
            with patch.object(self.sound.os, 'access', return_value=False):
                self.assertFalse(player.play('error'))
            with patch.object(self.sound, 'FOLDER', Path('/nonexistent')), \
                    patch.object(self.sound.os, 'access', return_value=True):
                self.assertFalse(player.play('error'))
            popen.assert_not_called()
        with patch.object(self.sound.os, 'access', return_value=True), \
                patch.object(self.sound.subprocess, 'Popen', side_effect=OSError):
            self.assertFalse(player.play('error'))

    def test_error_sound_is_a_text_setting(self):
        self.assertIn('error_sound', voice.TEXT_SETTINGS)


class CloseConfirmTests(unittest.TestCase):
    """Esc and the close button ask once before they throw away a long recording, like Backspace does."""

    def setUp(self):
        KeyStateTests.setUp(self)
        self.w.runtime = Path('/run/test')
        self.clock = patch('voice.time.monotonic', return_value=1000.0)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def down(self, key):
        self.w.press(None, key, key, 0)

    def up(self, key):
        self.w.release(None, key, key, 0)

    def at(self, seconds):
        self.now.return_value = 1000.0 + seconds

    def long_take(self, seconds=45):
        self.w.audio.size = 32000 * seconds

    def test_escape_asks_before_closing_a_long_recording(self):
        self.long_take()
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'pause')
        self.w.loop.quit.assert_not_called()
        self.assertIn('Esc', self.w.detail.set_text.call_args[0][0])
        self.assertIn('noch einmal', self.w.detail.set_text.call_args[0][0])
        self.assertIn('00:45', self.w.detail.set_text.call_args[0][0])
        self.at(0.5)
        self.down(voice.Gdk.KEY_Escape)  # held Esc (key repeat) never discards
        self.assertEqual(self.w.state, 'pause')
        self.w.loop.quit.assert_not_called()
        self.up(voice.Gdk.KEY_Escape)
        self.at(1)
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual((self.w.state, self.w.exit_code), ('closed', 1))
        self.w.loop.quit.assert_called_once()

    def test_the_close_button_asks_the_same_way_and_always_swallows_the_event(self):
        self.long_take()
        self.assertTrue(self.w.close_request())
        self.assertEqual(self.w.state, 'pause')
        self.at(1)
        self.assertTrue(self.w.close_request())
        self.assertEqual(self.w.state, 'closed')

    def test_escape_and_the_close_button_confirm_each_other(self):
        self.long_take()
        self.down(voice.Gdk.KEY_Escape)
        self.at(1)
        self.w.close_request()
        self.assertEqual(self.w.state, 'closed')

    def test_short_recordings_close_at_once(self):
        self.long_take(29)
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'closed')

    def test_the_limit_is_the_one_backspace_uses(self):
        self.assertEqual(voice.RESET_CONFIRM_SECONDS, 30)
        self.long_take(30)
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'pause')

    def test_the_question_runs_out(self):
        self.long_take()
        self.down(voice.Gdk.KEY_Escape)
        self.up(voice.Gdk.KEY_Escape)
        self.at(voice.RESET_CONFIRM_WINDOW + 0.1)
        self.down(voice.Gdk.KEY_Escape)
        self.up(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'pause')  # too late: asked again instead of closing
        self.at(voice.RESET_CONFIRM_WINDOW + 0.5)
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'closed')

    def test_a_question_for_backspace_is_not_an_answer_for_escape(self):
        self.long_take()
        with patch('voice.Audio'):
            self.down(voice.Gdk.KEY_BackSpace)
        self.at(0.5)
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'pause')

    def test_a_recording_in_progress_and_a_running_transcription_are_protected_too(self):
        self.long_take()
        for state in ('record', 'transcribe'):
            with self.subTest(state=state):
                self.w.state = state
                self.w.close_armed_at = 0.0
                self.w.close_request()
                self.assertEqual(self.w.state, state)

    def test_the_question_stays_visible_while_the_transcription_reports_progress(self):
        self.long_take()
        self.w.state = 'transcribe'
        self.w.last_progress = None
        self.w.audio.progress.return_value = 40
        self.w.close_request()
        self.w.detail.set_text.reset_mock()
        voice.VoiceWindow.update_progress(self.w)
        self.w.detail.set_text.assert_not_called()
        self.at(voice.RESET_CONFIRM_WINDOW + 0.1)
        self.w.audio.progress.return_value = 41
        voice.VoiceWindow.update_progress(self.w)
        self.assertIn('41', self.w.detail.set_text.call_args[0][0])

    def test_nothing_to_lose_nothing_to_ask(self):
        self.long_take()
        for state in ('error', 'handed', 'preview', 'closed'):
            with self.subTest(state=state):
                self.w.state = state
                self.w.close_request()
                self.assertEqual(self.w.state, 'closed')
        self.w.state = 'pause'
        self.w.audio = None  # a failed start: no recording at all
        self.w.close_request()
        self.assertEqual(self.w.state, 'closed')

    def test_signals_end_the_window_without_asking(self):
        self.long_take()
        self.assertTrue(self.w.terminate())  # SIGHUP / SIGINT / SIGTERM: nobody is there to answer
        self.assertEqual(self.w.state, 'closed')
        self.assertEqual(i18n.t('warn.close', length='00:45').count('Esc'), 1)

    def test_both_languages_have_the_question(self):
        for code in ('de', 'en'):
            i18n.set_language(code)
            try:
                text = i18n.t('warn.close', length='00:45')
            finally:
                i18n.set_language('de')
            self.assertIn('00:45', text)
            self.assertIn('Esc', text)


class RelayNoticeTests(unittest.TestCase):
    """--key-test knows only its own shell: it says so when that shell runs without a dictation relay."""

    def setUp(self):
        import keytest
        self.keytest = keytest

    def test_silent_inside_a_relay_session(self):
        self.assertEqual(self.keytest.relay_notice({'WHISPTASTIC_RELAY': 'relay-0123456789abcdef'}), [])

    def test_names_the_launchers_when_the_variable_is_missing_or_empty(self):
        for env in ({}, {'WHISPTASTIC_RELAY': ''}):
            with self.subTest(env=env):
                text = ' '.join(self.keytest.relay_notice(env))
                for launcher in ('whisptastic-agent', 'codex-voice', 'opencode-voice', 'aider-voice', 'agy-voice', 'pi-voice'):
                    self.assertIn(launcher, text)

    def test_says_what_it_cannot_know(self):
        text = ' '.join(self.keytest.relay_notice({}))
        self.assertIn('Shell', text)  # this shell only, not "your agent has no relay"
        self.assertIn('Pi und OMP brauchen keinen Starter', text)  # they take the key through their own extension
        self.assertIn('kann er nicht erkennen', text)  # and other panes stay unknown

    def test_english_text(self):
        i18n.set_language('en')
        try:
            text = ' '.join(self.keytest.relay_notice({}))
        finally:
            i18n.set_language('de')
        self.assertIn('This shell', text)
        self.assertIn('whisptastic-agent', text)

    def test_main_prints_it_after_the_advice_for_every_outcome(self):
        import io
        for outcome in ('ok', 'nothing', 'plain'):
            with self.subTest(outcome=outcome):
                out = io.StringIO()
                with patch.dict(os.environ, {}, clear=False), \
                        patch.object(self.keytest.os, 'isatty', return_value=True), \
                        patch.object(self.keytest, 'detect', return_value=('kitty', [])), \
                        patch.object(self.keytest, 'run_test', return_value=(outcome, b'')), \
                        patch.object(self.keytest.hotkey, 'desktop_owner', return_value=None), \
                        patch('sys.stdout', out):
                    os.environ.pop('WHISPTASTIC_RELAY', None)
                    self.keytest.main()
                self.assertIn('whisptastic-agent', out.getvalue())
                out = io.StringIO()
                with patch.dict(os.environ, {'WHISPTASTIC_RELAY': 'relay-0123456789abcdef'}), \
                        patch.object(self.keytest.os, 'isatty', return_value=True), \
                        patch.object(self.keytest, 'detect', return_value=('kitty', [])), \
                        patch.object(self.keytest, 'run_test', return_value=(outcome, b'')), \
                        patch.object(self.keytest.hotkey, 'desktop_owner', return_value=None), \
                        patch('sys.stdout', out):
                    self.keytest.main()
                self.assertNotIn('whisptastic-agent', out.getvalue())


class LastDictationTests(unittest.TestCase):
    """The relay keeps the last text in memory only; the window can ask for it again."""

    def setUp(self):
        import bridge
        self.bridge = bridge
        self.relay = load_relay()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        p = patch.object(bridge, 'runtime_dir', return_value=self.runtime)
        p.start()
        self.addCleanup(p.stop)
        self.r = self.relay.Relay('OpenCode', ['/bin/true'], bridge.AGENTS['opencode'].key)
        self.r.deliver = Mock()
        self.notify = patch.object(self.relay, 'notify').start()
        self.addCleanup(patch.stopall)

    @staticmethod
    def window():
        return Mock(send=Mock(return_value=True), poll=Mock(return_value=True), child=Mock())

    def result(self, text, window=None):
        self.r.results.put((text, None, window or self.window()))
        self.r.handle_results()

    def test_the_reply_line_for_again_has_its_own_shape(self):
        parse = self.bridge.Dictation.parse
        self.assertIs(parse(b'{"version": 1, "again": true}'), self.bridge.Dictation.AGAIN)
        for bad in (b'{"version": 1, "again": false}', b'{"version": 1, "again": "true"}', b'{"version": 1, "again": 1}',
                    b'{"version": 1, "again": true, "text": "x"}', b'{"version": 2, "again": true}', b'{"again": true}'):
            with self.subTest(bad=bad), self.assertRaises(backend.VoiceError):
                parse(bad)

    def test_a_dictation_is_remembered_in_memory(self):
        self.assertIsNone(self.r.last_text)
        self.result(b'Hallo Welt')
        self.assertEqual(self.r.last_text, b'Hallo Welt')
        self.result(b'Zweiter Text')
        self.assertEqual(self.r.last_text, b'Zweiter Text')

    def test_nothing_is_remembered_for_a_cancelled_or_failed_dictation(self):
        self.result(b'Hallo')
        self.result(None)
        self.r.results.put((None, True, self.window()))
        self.r.handle_results()
        self.assertEqual(self.r.last_text, b'Hallo')  # the earlier one stays offered

    def test_again_hands_the_remembered_text_over_like_a_new_one(self):
        self.result(b'Hallo Welt')
        self.r.deliver.reset_mock()
        self.result(self.bridge.Dictation.AGAIN)
        self.r.deliver.assert_called_once()
        path = self.r.deliver.call_args[0][0]
        self.assertEqual(json.loads(path.read_text()), {'version': 1, 'text': 'Hallo Welt'})
        self.assertEqual(self.r.last_text, b'Hallo Welt')  # and can be asked for once more

    def test_again_without_a_remembered_text_says_failed(self):
        window = self.window()
        self.result(self.bridge.Dictation.AGAIN, window)
        self.r.deliver.assert_not_called()
        window.send.assert_called_with('failed', None)

    def test_the_window_is_told_only_when_there_is_something_to_offer(self):
        class Quiet(self.bridge.Dictation):
            def start(self, host, relay=True):
                self.started = True

            def read_text(self, parent):
                return None
        with patch.object(os, 'pidfd_open', return_value=os.open('/dev/null', os.O_RDONLY)):
            first = Quiet()
            first.send = Mock()
            self.r.pid = os.getpid()
            self.r.wake_w = os.open('/dev/null', os.O_WRONLY)
            self.addCleanup(os.close, self.r.wake_w)
            self.r.dictate(first)
            first.send.assert_not_called()
            self.r.last_text = b'Hallo'
            second = Quiet()
            second.send = Mock()
            self.r.dictate(second)
            second.send.assert_called_once_with('again')

    def test_the_text_is_forgotten_when_the_relay_ends(self):
        self.r.last_text = b'Hallo'
        self.r.drop_pending()
        self.assertIsNone(self.r.last_text)

    def test_the_remembered_text_never_reaches_a_file_notification_or_state_line(self):
        window = self.window()
        self.result(b'Geheimer Satz', window)
        path = self.bridge.pending_path(self.r.relay_id)
        path.unlink()  # the agent took it: the pending file is gone, only the memory copy is left
        self.assertEqual(list(self.runtime.rglob('*')), [path.parent])
        self.notify.assert_not_called()
        for call in window.send.call_args_list:
            self.assertNotIn('Geheimer', str(call))


class AgainWindowTests(unittest.TestCase):
    """The studio offers the last dictation again (R) when the relay says there is one."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='OpenCode', language='de', relay=True))
        self.addCleanup(self.w.window.destroy)
        self.in_r, self.in_w = os.pipe()
        self.out_r, self.out_w = os.pipe()
        for fd in (self.in_r, self.out_r, self.out_w):
            self.addCleanup(os.close, fd)
        self.addCleanup(lambda: self.in_w is not None and os.close(self.in_w))
        os.set_blocking(self.in_r, False)
        os.set_blocking(self.out_r, False)  # a request that never came is a failing test, not a hanging one
        self.w.in_fd, self.w.out_fd = self.in_r, self.out_w
        self.w.audio = SimpleNamespace(segments=0, size=0, close=Mock())
        self.w.player = Mock()
        lock = Path(tempfile.mkdtemp()) / 'whisptastic.lock'
        self.addCleanup(shutil.rmtree, lock.parent)
        self.w.lock = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(self.w.lock, fcntl.LOCK_EX)
        self.layer = patch.object(voice, 'LayerShell')
        self.shell = self.layer.start()
        self.addCleanup(self.layer.stop)
        self.w.layered = True
        self.w.state, self.w.payload, self.w.held = 'pause', None, set()
        self.w.shown_at = 0.0
        self.w.activated_at = 0.0
        self.w.active_once = True
        self.w.window = Mock(wraps=self.w.window, is_active=Mock(return_value=True))
        self.w.input_ready = Mock(return_value=True)
        self.w.present_state(voice.t('state.ready'), '', '')

    def send(self, *lines):
        os.write(self.in_w, b''.join(json.dumps(line).encode() + b'\n' for line in lines))

    def press(self, key=voice.Gdk.KEY_r, mods=0):
        return self.w.press(None, key, 27, mods)

    def test_the_relay_line_is_understood(self):
        self.assertEqual(voice.relay_state(b'{"state": "again"}'), ('again', None))
        self.assertIsNone(voice.relay_state(b'{"state": "again2"}'))

    def test_hidden_until_the_relay_offers_it(self):
        self.assertFalse(self.w.again_button.get_visible())
        self.assertTrue(self.w.tick())
        self.assertFalse(self.w.again_button.get_visible())
        self.send({'state': 'again'})
        self.assertTrue(self.w.tick())
        self.w.present_state(voice.t('state.ready'), '', '')
        self.assertTrue(self.w.again_button.get_visible())

    def test_r_hands_the_request_over_and_the_window_shows_the_handover(self):
        self.send({'state': 'again'})
        self.w.tick()
        self.assertTrue(self.press())
        self.assertEqual(os.read(self.out_r, 4096), b'{"version": 1, "again": true}\n')
        self.assertEqual(self.w.state, 'handed')
        self.assertIsNone(self.w.lock)
        self.shell.set_keyboard_mode.assert_called_with(self.w.window, self.shell.KeyboardMode.NONE)
        self.assertEqual(self.w.status.get_text(), 'Wird eingefügt …')
        self.assertFalse(self.w.again_button.get_visible())
        self.send({'state': 'done'})
        self.assertFalse(self.w.tick())
        self.assertEqual(self.w.exit_code, 0)
        self.assertFalse(self.w.result_due())  # nothing is printed on exit: the relay has the text

    def test_the_button_does_the_same(self):
        self.send({'state': 'again'})
        self.w.tick()
        self.w.again_button.emit('clicked')
        self.assertEqual(os.read(self.out_r, 4096), b'{"version": 1, "again": true}\n')

    def test_r_does_nothing_without_an_offer(self):
        self.press()
        with self.assertRaises(BlockingIOError):
            os.read(self.out_r, 10)
        self.assertEqual(self.w.state, 'pause')

    def test_not_while_there_is_a_recording_and_not_with_a_modifier(self):
        self.send({'state': 'again'})
        self.w.tick()
        self.press(mods=voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.segments = 1
        self.w.present_state(voice.t('state.paused'), '', '')
        self.assertFalse(self.w.again_button.get_visible())
        self.press()
        self.w.audio.segments = 0
        self.w.state = 'record'
        self.press()
        with self.assertRaises(BlockingIOError):
            os.read(self.out_r, 10)

    def test_without_the_floating_layer_there_is_no_offer(self):
        self.w.layered = False  # a normal window cannot give the keyboard back, the text could not be handed over
        self.send({'state': 'again'})
        self.w.tick()
        self.w.present_state(voice.t('state.ready'), '', '')
        self.assertFalse(self.w.again_button.get_visible())

    def test_the_offer_is_ignored_outside_relay_mode(self):
        self.w.args = SimpleNamespace(host='Pi', language='de')
        self.w.again_offered = True
        self.w.present_state(voice.t('state.ready'), '', '')
        self.assertFalse(self.w.again_button.get_visible())

    def test_texts_in_both_languages(self):
        for code in ('de', 'en'):
            i18n.set_language(code)
            try:
                self.assertIn('(R)', i18n.t('tip.again'))
            finally:
                i18n.set_language('de')


class CloseConfirmHardeningTests(unittest.TestCase):
    """Regression tests for held Esc, last-minute limit warning, mini view, signal wiring and relay core dumps."""

    def setUp(self):
        KeyStateTests.setUp(self)
        self.w.runtime = Path('/run/test')
        self.w.view = 'studio'
        self.w.warned = set()
        self.w.toggle_view = MagicMock(side_effect=lambda view=None: setattr(
            self.w, 'view', view or ('pill' if self.w.view == 'studio' else 'studio')))
        self.clock = patch('voice.time.monotonic', return_value=1000.0)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def down(self, key):
        self.w.press(None, key, key, 0)

    def up(self, key):
        self.w.release(None, key, key, 0)

    def at(self, seconds):
        self.now.return_value = 1000.0 + seconds

    def long_take(self, seconds=45):
        self.w.audio.size = 32000 * seconds

    def test_held_escape_never_discards_a_long_recording(self):
        self.long_take()
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.state, 'pause')
        self.assertIn(voice.Gdk.KEY_Escape, self.w.held)
        for offset in (0.4, 0.8, 1.2):
            self.at(offset)
            self.down(voice.Gdk.KEY_Escape)  # key repeat without release
            self.assertEqual(self.w.state, 'pause')
            self.w.loop.quit.assert_not_called()
        self.up(voice.Gdk.KEY_Escape)
        self.at(1.5)
        self.down(voice.Gdk.KEY_Escape)  # deliberate second press
        self.assertEqual((self.w.state, self.w.exit_code), ('closed', 1))
        self.w.loop.quit.assert_called_once()

    def test_limit_warning_does_not_overwrite_close_question(self):
        self.long_take(voice.HOLD_SECONDS - 45)
        self.w.state = 'record'
        self.w.capture_live = True
        self.w.audio.started = 1000.0
        self.w.audio.size_since_start = 1024
        self.w.audio.frames.return_value = None
        self.w.parent_alive = MagicMock(return_value=True)
        self.w.keep_placed = MagicMock()
        self.w.elapsed = MagicMock()
        self.down(voice.Gdk.KEY_Escape)
        self.assertIn('14:15', self.w.detail.set_text.call_args[0][0])
        self.w.detail.set_text.reset_mock()
        self.at(0.05)
        voice.VoiceWindow.tick(self.w)
        self.w.detail.set_text.assert_not_called()
        self.at(voice.RESET_CONFIRM_WINDOW + 0.1)
        voice.VoiceWindow.tick(self.w)
        self.assertIn('00:45', self.w.detail.set_text.call_args[0][0])

    def test_second_close_question_in_mini_view_still_switches_to_studio(self):
        self.long_take()
        self.w.view = 'pill'
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.view, 'studio')
        self.up(voice.Gdk.KEY_Escape)
        self.at(voice.RESET_CONFIRM_WINDOW + 0.1)
        self.w.view = 'pill'
        self.down(voice.Gdk.KEY_Escape)
        self.assertEqual(self.w.view, 'studio')

    def test_run_wires_unix_signals_to_terminate(self):
        self.w.layered = True
        self.w.clip = None
        self.w.lock = None
        self.w.exit_code = 1
        self.w.present_state = MagicMock()
        self.w.microphone = MagicMock()
        self.w.result_due = MagicMock(return_value=False)
        self.w.window.destroy = MagicMock()
        self.w.window.present = MagicMock()
        registered = {}

        def capture_signal(_prio, sig, handler):
            registered[sig] = handler
            return 1

        audio = self.w.audio
        with (patch('voice.GLib.timeout_add'),
              patch('voice.add_unix_signal', side_effect=capture_signal),
              patch('voice.runtime_dir', return_value=Path('/run/test')),
              patch('voice.lock_runtime', return_value=99),
              patch('voice.Audio', return_value=audio),
              patch('voice.os.close')):
            voice.VoiceWindow.run(self.w)

        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            self.assertIn(sig, registered)
            self.assertEqual(registered[sig], self.w.terminate)
            self.w.audio = audio
            self.w.state = 'pause'
            self.long_take()
            self.assertTrue(registered[sig]())
            self.assertEqual(self.w.state, 'closed')

    def test_relay_disables_core_dumps_after_spawn(self):
        import bridge
        import relay
        r = relay.Relay('OpenCode', ['/bin/true'], bridge.AGENTS['opencode'].key)
        order = []

        def fake_spawn(*_args):
            order.append('spawn')
            return 12345, 7

        def fake_disable():
            order.append('disable_core_dumps')

        with (patch('relay.termios.tcgetattr', return_value=[]),
              patch('relay.remove_stale'),
              patch('relay.os.pipe2', return_value=(10, 11)),
              patch('relay.signal.set_wakeup_fd'),
              patch('relay.signal.signal'),
              patch('relay.window_size', return_value=None),
              patch('relay.spawn', side_effect=fake_spawn),
              patch('relay.disable_core_dumps', side_effect=fake_disable),
              patch('relay.os.set_blocking'),
              patch.object(r, 'raw'),
              patch.object(r, 'loop'),
              patch.object(r, 'restore'),
              patch.object(r, 'drop_pending'),
              patch.object(r, 'close_window')):
            r.run()
        self.assertEqual(order, ['spawn', 'disable_core_dumps'])

    def test_disable_core_dumps_sets_rlimit_and_prctl(self):
        import sys
        code = (
            'import ctypes, resource, backend; '
            'backend.disable_core_dumps(); '
            'dumpable = ctypes.CDLL(None, use_errno=True).prctl(3, 0, 0, 0, 0); '
            'print(resource.getrlimit(resource.RLIMIT_CORE), dumpable)'
        )
        out = subprocess.run([sys.executable, '-B', '-c', code], cwd=Path(__file__).parent,
                             capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), '(0, 0) 0')


class RelayProtocolStateBaselineTests(unittest.TestCase):
    """Baseline contract for the 7 documented relay protocol states and wait reasons."""

    def test_all_seven_relay_states_and_two_wait_reasons_are_defined(self):
        self.assertEqual(
            voice.RELAY_STATES,
            ('delivering', 'waiting', 'late', 'not_taken', 'failed', 'done', 'again'),
        )
        self.assertEqual(voice.RELAY_REASONS, ('busy', 'editor'))

    def test_relay_state_parses_every_documented_state(self):
        for state in ('delivering', 'late', 'not_taken', 'failed', 'done', 'again'):
            line = json.dumps({'state': state}).encode('ascii')
            self.assertEqual(voice.relay_state(line), (state, None))
        for reason in ('busy', 'editor'):
            line = json.dumps({'state': 'waiting', 'reason': reason}).encode('ascii')
            self.assertEqual(voice.relay_state(line), ('waiting', reason))
        # Unknown or missing waiting reason normalizes to 'busy'.
        self.assertEqual(voice.relay_state(b'{"state":"waiting","reason":"other"}'), ('waiting', 'busy'))
        self.assertEqual(voice.relay_state(b'{"state":"waiting"}'), ('waiting', 'busy'))

    def test_relay_notices_cover_fallback_desktop_notifications(self):
        relay = load_relay()
        self.assertEqual(
            set(relay.NOTICES),
            {('waiting', 'editor'), ('waiting', 'busy'), ('not_taken', None), ('failed', None)},
        )

    def test_relay_view_styles_and_sounds_for_handover_states(self):
        expected = {
            ('delivering', None): ('processing', False),
            ('late', None): ('processing', False),
            ('waiting', 'busy'): ('processing', False),
            ('waiting', 'editor'): ('processing', False),
            ('not_taken', None): ('alert', True),
            ('failed', None): ('alert', True),
        }
        for (state, reason), (style, has_sound) in expected.items():
            view = voice.relay_view(state, reason, 'Claude Code')
            self.assertEqual((view.style, view.sound), (style, has_sound), (state, reason))


class RelayLifecycleBaselineTests(unittest.TestCase):
    """Baseline contract for Relay dictation/waiting/delivery/alert lifecycle and Enter blocking."""

    def setUp(self):
        import bridge
        self.bridge = bridge
        self.relay = load_relay()
        self.runtime = Path(tempfile.mkdtemp())
        self.runtime.chmod(0o700)
        self.addCleanup(shutil.rmtree, self.runtime)
        p = patch.object(bridge, 'runtime_dir', return_value=self.runtime)
        p.start()
        self.addCleanup(p.stop)
        self.r = self.relay.Relay('Claude Code', ['/bin/true'], bridge.AGENTS['claude'].key)
        self.window = self.r.window = Mock(send=Mock(return_value=True), poll=Mock(return_value=True), child=Mock())
        p_notify = patch.object(self.relay, 'notify')
        self.notify = p_notify.start()
        self.addCleanup(p_notify.stop)

    def pending(self):
        path = self.bridge.pending_path(self.r.relay_id, create=True)
        self.bridge.write_pending(path, b'Hallo')
        return path

    def test_enter_blocking_across_dictating_waiting_delivering_and_done(self):
        self.assertFalse(self.r.keys.block_enter)
        # Start dictating: Enter blocked, second press ignored
        with patch.object(self.relay.threading, 'Thread') as thread:
            self.r.pressed()
            self.assertTrue(self.r.dictating)
            self.assertTrue(self.r.keys.block_enter)
            self.r.pressed()
            thread.assert_called_once()

        # Result arrives while blocked by editor -> waiting: Enter unblocked
        fake_win = Mock(send=Mock(return_value=True), poll=Mock(return_value=True), child=Mock())
        self.r.results.put((b'Hallo', None, fake_win))
        with patch.object(self.r, 'blocked', return_value='editor'):
            self.r.handle_results()
        self.assertFalse(self.r.dictating)
        self.assertIsNotNone(self.r.waiting)
        self.assertFalse(self.r.keys.block_enter)

        # Editor closes -> delivering: Enter blocked again
        with patch.object(self.r, 'blocked', return_value=None):
            self.r.check_delivery()
        self.assertIsNone(self.r.waiting)
        self.assertIsNotNone(self.r.delivery)
        self.assertTrue(self.r.keys.block_enter)

        # Delivery finishes -> idle: Enter unblocked
        self.r.delivery[0].unlink()
        self.r.check_delivery()
        self.assertIsNone(self.r.delivery)
        self.assertFalse(self.r.keys.block_enter)

    def test_alert_allows_escape_and_new_dictation(self):
        path = self.pending()
        self.r.deliver(path)
        start = self.r.delivery[2]
        # Past deadline -> alert, Enter unblocked
        with patch.object(self.relay.time, 'monotonic', return_value=start + self.relay.TAKE_SECONDS + 1):
            self.r.check_delivery()
        self.assertIsNone(self.r.delivery)
        self.assertFalse(self.r.keys.block_enter)
        self.assertTrue(self.r.alert)

        # Plain Esc closes alert window
        self.r.escaped()
        self.assertFalse(self.r.alert)
        self.assertIsNone(self.r.window)
        self.assertEqual(self.r.phase, self.relay.RelayPhase.IDLE)

    def test_phase_tracks_full_slow_delivery_progression(self):
        self.assertEqual(self.r.phase, self.relay.RelayPhase.IDLE)
        path = self.pending()
        self.r.deliver(path)
        self.assertEqual(self.r.phase, self.relay.RelayPhase.DELIVERING)
        start = self.r.delivery[2]
        with patch.object(self.relay.time, 'monotonic', return_value=start + self.relay.LATE_SECONDS + 0.1):
            self.r.check_delivery()
        self.assertEqual(self.r.phase, self.relay.RelayPhase.LATE)
        with patch.object(self.relay.time, 'monotonic', return_value=start + self.relay.FAIL_SECONDS + 0.1):
            self.r.check_delivery()
        self.assertEqual(self.r.phase, self.relay.RelayPhase.NOT_TAKEN)
        self.assertTrue(self.r.keys.block_enter)
        with patch.object(self.relay.time, 'monotonic', return_value=start + self.relay.TAKE_SECONDS + 0.1):
            self.r.check_delivery()
        self.assertEqual(self.r.phase, self.relay.RelayPhase.ALERT)
        self.assertFalse(self.r.keys.block_enter)


class ConfirmGuardBaselineTests(unittest.TestCase):
    """Baseline contract for double-press Esc/close and Backspace/reset confirmation guards."""

    def setUp(self):
        KeyStateTests.setUp(self)
        self.w.runtime = Path('/run/test')
        self.clock = patch('voice.time.monotonic', return_value=1000.0)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def at(self, seconds):
        self.now.return_value = 1000.0 + seconds

    def test_close_confirmation_disarms_on_state_transitions(self):
        self.w.audio.size = 32000 * 45
        self.w.audio.segments = 1
        for action in (
            lambda: self.w.start_recording(None),
            lambda: self.w.pause(),
            lambda: self.w.transcribe(),
        ):
            self.w.state = 'pause'
            self.w.close_armed_at = 0.0
            self.w.request_close()
            self.assertTrue(self.w.close_pending())
            with patch('voice.dictation_words', return_value=None), \
                    patch('voice.load_settings', return_value={}), \
                    patch('voice.engine_options', return_value={}):
                action()
            self.assertFalse(self.w.close_pending())

    def test_reset_confirmation_arms_expires_and_confirms(self):
        self.w.audio.size = 32000 * 45
        with patch('voice.Audio', return_value=Mock(size=0, segments=0)) as new_audio:
            self.w.request_reset()
            new_audio.assert_not_called()
            # Expired: re-arms instead of resetting
            self.at(voice.RESET_CONFIRM_WINDOW + 0.1)
            self.w.request_reset()
            new_audio.assert_not_called()
            # Within window: confirms and resets
            self.at(voice.RESET_CONFIRM_WINDOW + 0.5)
            self.w.request_reset()
            new_audio.assert_called_once()

    def test_confirm_guard_state_machine_and_early_monotonic_clock(self):
        guard = voice.ConfirmGuard(window=2.5)
        self.assertEqual(guard.state(0.5), voice.ConfirmState.IDLE)
        # Even right after boot (monotonic < window), first press must arm instead of confirming.
        self.assertFalse(guard.step(0.5, required=True))
        self.assertEqual(guard.state(0.5), voice.ConfirmState.ARMED)
        self.assertEqual(guard.state(3.0), voice.ConfirmState.ARMED)
        self.assertEqual(guard.state(3.1), voice.ConfirmState.IDLE)
        # Second press within window confirms and returns to IDLE.
        self.assertTrue(guard.step(2.0, required=True))
        self.assertEqual(guard.state(2.0), voice.ConfirmState.IDLE)
        # Disarm clears ARMED back to IDLE.
        self.assertFalse(guard.step(10.0, required=True))
        guard.disarm()
        self.assertEqual(guard.state(10.5), voice.ConfirmState.IDLE)

    def test_confirm_guard_at_zero_time_confirms_on_second_press(self):
        guard = voice.ConfirmGuard(window=2.5)
        self.assertEqual(guard.state(0.0), voice.ConfirmState.IDLE)
        self.assertFalse(guard.step(0.0, required=True))
        self.assertEqual(guard.state(0.0), voice.ConfirmState.ARMED)
        self.assertEqual(guard.state(1.0), voice.ConfirmState.ARMED)
        self.assertTrue(guard.step(1.0, required=True))
        self.assertEqual(guard.state(1.0), voice.ConfirmState.IDLE)


class WindowLifecycleBaselineTests(unittest.TestCase):
    """Baseline contract for VoiceWindow session state transitions."""

    def setUp(self):
        KeyStateTests.setUp(self)
        self.w.runtime = Path('/run/test')

    def test_record_pause_transcribe_preview_and_close_flow(self):
        self.assertEqual(self.w.state, 'pause')
        self.w.start_recording(None)
        self.assertEqual(self.w.state, 'record')
        self.w.audio.stop.return_value = True
        self.w.audio.segments = 1
        self.w.pause()
        self.assertEqual(self.w.state, 'pause')
        with patch('voice.dictation_words', return_value=None), \
                patch('voice.load_settings', return_value={}), \
                patch('voice.engine_options', return_value={}):
            self.w.transcribe()
        self.assertEqual(self.w.state, 'transcribe')
        self.w.finish(0)
        self.assertEqual(self.w.state, 'closed')
        self.assertEqual(self.w.exit_code, 0)

    def test_recover_and_fail_and_reset_transitions(self):
        self.w.audio.segments = 1
        self.w.start_recording(None)
        self.assertEqual(self.w.state, 'record')
        self.w.recover(voice.VoiceError('mic lost'))
        self.assertEqual(self.w.state, 'pause')
        self.w.fail(voice.VoiceError('fatal'))
        self.assertEqual(self.w.state, 'error')
        with patch('voice.Audio', return_value=Mock(size=0, segments=0)):
            self.w.reset()
        self.assertEqual(self.w.state, 'pause')

    def test_reset_is_ignored_in_terminal_or_handed_states(self):
        for state in ('preview', 'closed', 'handed'):
            self.w.state = state
            with patch('voice.Audio') as audio_cls:
                self.w.reset()
                audio_cls.assert_not_called()
            self.assertEqual(self.w.state, state)

    def test_invalid_window_state_transition_is_rejected(self):
        self.w.state = voice.WindowState.CLOSED
        with self.assertRaises(RuntimeError):
            self.w._transition(voice.WindowState.RECORD)
        self.w.state = voice.WindowState.PREVIEW
        with self.assertRaises(RuntimeError):
            self.w._transition(voice.WindowState.PAUSE)


class KeyTestStateBaselineTests(unittest.TestCase):
    """Baseline contract for keytest.ProtocolWatch states and keytest outcomes."""

    def test_protocol_watch_state_transitions_and_terminal_done(self):
        import keytest
        w = keytest.ProtocolWatch()
        self.assertEqual(w.state, 'idle')
        # Unsolicited input in idle (no DA1 asked yet) is ignored
        self.assertIsNone(w.terminal_input(b'\x1b[?0u\x1b[?62c'))
        self.assertEqual(w.state, 'idle')
        # Earlier DA1 question before CSI ? u is skipped
        w.agent_output(b'\x1b[c\x1b[?u\x1b[c')
        self.assertEqual(w.state, 'asked')
        self.assertIsNone(w.terminal_input(b'\x1b[?62c'))  # answer to the earlier DA1
        self.assertEqual(w.state, 'asked')
        self.assertEqual(w.terminal_input(b'\x1b[?62c'), 'unsupported')
        self.assertEqual(w.state, 'done')
        # Terminal done state ignores all subsequent queries and answers
        w.agent_output(b'\x1b[?u\x1b[c')
        self.assertIsNone(w.terminal_input(b'\x1b[?0u\x1b[?62c'))
        self.assertEqual(w.state, 'done')

    def test_advice_covers_all_five_outcomes(self):
        import keytest
        for outcome in keytest.KeyTestOutcome:
            lines = keytest.advice(outcome, 'kitty', [], 'super+space')
            self.assertTrue(lines, outcome)

    def test_protocol_watch_rejects_invalid_transition(self):
        import keytest
        w = keytest.ProtocolWatch()
        with self.assertRaises(RuntimeError):
            w._transition(keytest.WatchState.DONE)

    def test_state_enums_avoid_python311_strenum_and_format_as_plain_strings(self):
        import bridge
        import keytest
        relay = load_relay()
        root = Path(__file__).parent
        for name in ('bridge.py', 'relay.py', 'voice.py', 'keytest.py'):
            source = (root / name).read_text(encoding='utf-8')
            self.assertNotIn('StrEnum', source, name)
        for member in (
            bridge.RelayState.DELIVERING,
            bridge.WaitReason.EDITOR,
            relay.RelayPhase.WAITING,
            voice.WindowState.RECORD,
            voice.DotMode.LIVE,
            voice.ConfirmState.ARMED,
            keytest.WatchState.ASKED,
            keytest.ProtocolVerdict.SUPPORTED,
            keytest.KeyTestOutcome.OK,
        ):
            self.assertIsInstance(member, str)
            self.assertEqual(str(member), member.value)
            self.assertEqual(f'{member}', member.value)


def tearDownModule():
    shutil.rmtree(voice.SETTINGS.parent, ignore_errors=True)  # the private settings folder of this test run


class RightCtrlDictationTests(unittest.TestCase):
    """Window-local Right Ctrl dictation logic (Infinitary 0.8.19 tap=toggle / >=250 ms hold)."""

    RCTRL = voice.Gdk.KEY_Control_R
    RCTRL_CODE = 105
    LCTRL = voice.Gdk.KEY_Control_L
    LCTRL_CODE = 37

    def setUp(self):
        self.now = 10.0
        self.next_timer_id = 1
        self.timers = {}
        self.w = voice.VoiceWindow.__new__(voice.VoiceWindow)
        self.w.args = SimpleNamespace(host='Pi', language='de', relay=False)
        self.w.held = set()
        self.w.player, self.w.in_fd = Mock(), 0
        self.w.pending_action = None
        self.w.space_mode = 'pause'
        self.w.mode_selector = Mock()
        self.w.record_key = None
        self.w.payload = None
        self.w.ready_at = None
        self.w.deadline = None
        self.w.state = voice.WindowState.PAUSE
        self.w.active_once = True
        self.w.activated_at = 0.0
        self.w.shown_at = 0.0
        self.w.window, self.w.audio, self.w.status, self.w.loop = (Mock() for _ in range(4))
        self.w.window.is_active.return_value = True
        self.w.window.get_visible.return_value = True
        self.w.audio.segments = 0
        self.w.audio.size = 0
        self.w.audio.size_since_start = 0
        self.w.audio.started = 0.0
        self.w.audio.stop.return_value = True
        self.w.audio.frames.return_value = None
        self.w.audio.transcript.return_value = None
        self.w.progress, self.w.detail, self.w.elapsed = Mock(), Mock(), Mock()
        self.w.detail.get_text.return_value = ''
        self.w.present_state = Mock()
        self.w.meter = voice.LevelMeter()
        self.w.wave = Mock()
        self.w.pacer = voice.FramePacer()
        self.w.settings_button, self.w.hint = Mock(), Mock()
        self.w.microphone = Mock(return_value='test-mic')
        self.w.quiet_ticks, self.w.recording_hint, self.w.capture_live = 0, '', False
        self.w.microphone_note = None
        self.w.update_progress = Mock()
        self.w.parent_alive = Mock(return_value=True)
        self.w.dots, self.w.dot_mode = [], voice.DotMode.IDLE
        self.w.layered, self.w.margin, self.w.drag_offset = False, None, None
        self.w.studio_record = Mock()
        self.w.view, self.w.warned, self.w.dot_ticks = 'studio', set(), set()
        self.w.handed = False
        self.w.exit_code = 1
        self.w.right_ctrl_enabled = True

        self._patches = [
            patch('voice.time.monotonic', side_effect=lambda: self.now),
            patch('voice.GLib.timeout_add', side_effect=self._add_timer),
            patch('voice.GLib.source_remove', side_effect=self._remove_timer),
            patch('voice.load_settings', return_value={}),
            patch('voice.dictation_words', return_value=()),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def _add_timer(self, delay_ms, callback, *args):
        tid = self.next_timer_id
        self.next_timer_id += 1
        self.timers[tid] = (delay_ms, callback, args)
        return tid

    def _remove_timer(self, tid):
        self.timers.pop(tid, None)
        return True

    def fire_timers(self):
        for tid in list(self.timers):
            item = self.timers.pop(tid, None)
            if item is not None:
                _delay, cb, args = item
                cb(*args)

    def test_249ms_tap_starts_hands_free_and_next_press_finishes_once(self):
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.audio.start.assert_not_called()  # no microphone before 250 ms or release
        self.assertEqual(len(self.timers), 1)
        self.now += 0.249
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.timers, {})
        self.w.audio.start.assert_called_once()
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.assertTrue(self.w.right_ctrl.tapped_recording)
        self.assertIsNone(self.w.record_key)

        self.w.audio.segments = 1
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.audio.stop.assert_not_called()
        self.w.audio.transcribe.assert_not_called()
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ())
        self.assertEqual(self.w.state, voice.WindowState.TRANSCRIBE)
        self.w.audio.start.assert_called_once()

    def test_hands_free_ctrl_c_keeps_recording_until_a_later_unmodified_tap(self):
        # The requested shortcut must neither stop recording nor transfer a partial draft.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.090
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.segments = 1
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.press(None, voice.Gdk.KEY_c, 54, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.release(None, voice.Gdk.KEY_c, 54, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.w.audio.stop.assert_not_called()
        self.w.audio.transcribe.assert_not_called()
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ())

    def test_250ms_hold_starts_recording_live_dot_waits_for_pcm_and_release_transcribes(self):
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.audio.start.assert_not_called()
        self.now += 0.250
        self.fire_timers()
        self.w.audio.start.assert_called_once()
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.assertEqual(self.w.record_key, self.RCTRL_CODE)
        self.assertFalse(self.w.capture_live)
        self.assertEqual(self.w.dot_mode, voice.DotMode.IDLE)  # present_state is mocked; capture_live stays False

        # First real PCM audio turns capture_live on.
        self.w.audio.started = self.now
        self.w.audio.size_since_start = 1600
        self.assertTrue(self.w.tick())
        self.assertTrue(self.w.capture_live)
        self.assertEqual(self.w.dot_mode, voice.DotMode.LIVE)

        self.w.audio.segments = 1
        self.now += 0.400
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}), ())
        self.assertEqual(self.w.state, voice.WindowState.TRANSCRIBE)

        # Bound session receives the draft once, never auto-sends.
        self.w.audio.transcript.return_value = 'Lokaler Entwurf'
        self.assertFalse(self.w.tick())
        self.assertEqual((self.w.exit_code, self.w.payload), (0, 'Lokaler Entwurf'))

    def test_short_or_empty_hold_audio_does_not_transcribe(self):
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.250
        self.fire_timers()
        self.w.audio.start.assert_called_once()
        self.w.audio.stop.return_value = False
        self.w.audio.segments = 0
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)

    def test_left_ctrl_repeat_shortcuts_menu_and_disabled_start_nothing(self):
        # Left Ctrl never starts.
        self.w.press(None, self.LCTRL, self.LCTRL_CODE, 0)
        self.w.release(None, self.LCTRL, self.LCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.timers, {})
        self.w.audio.start.assert_not_called()

        # Right Ctrl + C before 250 ms cancels gesture and never opens mic.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.press(None, voice.Gdk.KEY_c, 54, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.timers, {})
        self.w.release(None, voice.Gdk.KEY_c, 54, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.start.assert_not_called()

        # Right Ctrl + V after hold began stops mic without auto-transcribing; valid audio stays paused.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.250
        self.fire_timers()
        self.w.audio.segments = 1
        self.w.press(None, voice.Gdk.KEY_v, 55, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)
        self.w.release(None, voice.Gdk.KEY_v, 55, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.transcribe.assert_not_called()

        # Older paused segments are not started or finished by Right Ctrl.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.assertEqual(self.timers, {})
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.transcribe.assert_not_called()

        # Autorepeat starts nothing extra.
        self.w.audio.segments = 0
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        first_timer = next(iter(self.timers))
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.assertEqual(list(self.timers), [first_timer])
        self.w.right_ctrl.reset_all()
        self.w.held.clear()

        # Disabled setting, open menu, and start grace all block Right Ctrl.
        self.w.right_ctrl_enabled = False
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.assertEqual(self.timers, {})
        self.w.held.clear()

        self.w.right_ctrl_enabled = True
        self.w.mic_popover = Mock()
        self.w.mic_popover.get_visible.return_value = True
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.assertEqual(self.timers, {})
        self.w.mic_popover.get_visible.return_value = False

        self.w.activated_at = self.now - 0.1
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.assertEqual(self.timers, {})

    def test_focus_loss_stops_hold_and_tap_without_transcribing_or_restarting(self):
        # Focus loss during hold stops mic, keeps audio paused, never transcribes.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.250
        self.fire_timers()
        self.w.audio.segments = 1
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.w.audio.stop.assert_called_once()
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)
        # Returning focus does not restart recording.
        self.w.window.is_active.return_value = True
        self.w.focus_changed()
        self.w.audio.start.assert_called_once()

        # Focus loss during hands-free tap also stops mic without transcribing.
        self.w.audio.segments = 0
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.100
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.assertEqual(self.w.audio.stop.call_count, 2)
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)
        self.assertFalse(self.w.right_ctrl.tapped_recording)

    def test_stale_timer_and_stale_release_never_affect_later_recording(self):
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        stale_token = self.w.right_ctrl.token
        self.w.window.is_active.return_value = False
        self.w.focus_changed()
        self.w.window.is_active.return_value = True
        self.w.focus_changed()
        # Stale timer callback from cancelled press must be ignored.
        self.assertFalse(self.w._right_ctrl_hold_timeout(stale_token))
        self.w.audio.start.assert_not_called()

        # Start a new tap recording, then send an orphaned/mismatched release: must not stop it.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.100
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.w.audio.stop.assert_not_called()

    def test_esc_discard_guard_at_30s_and_15_minute_limit_preserved(self):
        # Hold recording >= 30 s: first Esc cancels Right Ctrl gesture and arms 30 s guard instead of closing.
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.250
        self.fire_timers()
        self.w.audio.size = int(31 * voice.RATE * 2)
        self.w.press(None, voice.Gdk.KEY_Escape, 9, 0)
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.assertTrue(self.w.close_pending())
        # Releasing Right Ctrl now must not transcribe.
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.transcribe.assert_not_called()

        # 15-minute limit during tap recording pauses cleanly; next Right Ctrl press does not start or transcribe.
        self.w.audio.size = 0
        self.w.audio.segments = 0
        self.w.close_guard.disarm()
        self.w.state = voice.WindowState.PAUSE
        self.w.right_ctrl.reset_all()
        self.w.held.clear()
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.now += 0.100
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertTrue(self.w.right_ctrl.tapped_recording)
        self.w.audio.segments = 1
        self.w.audio.size = int(voice.HOLD_SECONDS * voice.RATE * 2)
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)
        self.assertTrue(self.w.right_ctrl.limit_stopped)
        self.w.press(None, self.RCTRL, self.RCTRL_CODE, 0)
        self.w.release(None, self.RCTRL, self.RCTRL_CODE, voice.Gdk.ModifierType.CONTROL_MASK)
        self.w.audio.transcribe.assert_not_called()
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)


class RightCtrlUiTests(unittest.TestCase):
    """Real GTK4 tests for Standard/Mini hints, DE/EN settings toggle + info, existing clicks, and standalone preview."""

    def setUp(self):
        i18n.set_language('de')
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host=None, language='de', relay=False))
        self.w.audio = Mock()
        self.w.audio.segments = 0
        self.w.audio.size = 0
        self.w.audio.stop.return_value = True
        self.w.audio.progress.return_value = None
        self.w.audio.transcript.return_value = None
        self.w.microphone = Mock(return_value='test-mic')
        self.w.shown_at = 0.0
        self.w.activated_at = 0.0
        self.addCleanup(self.w.window.destroy)

    def test_standard_mini_hints_and_de_en_toggle_in_settings(self):
        import settings_window
        self.assertTrue(self.w.right_ctrl_hint_box.get_visible())
        self.assertEqual(self.w.right_ctrl_key_label.get_text(), 'Rechte Strg')
        self.assertIn('Rechte Strg', self.w.record_button.get_tooltip_text())
        self.assertIn('Rechte Strg', self.w.studio_record.get_tooltip_text())

        # Language switch updates hints in both Standard and Mini.
        self.w.set_language('en')
        self.assertEqual(self.w.right_ctrl_key_label.get_text(), 'Right Ctrl')
        self.assertIn('Right Ctrl', self.w.record_button.get_tooltip_text())
        self.w.set_language('de')

        example = backend.Hardware('Example CPU', 4, 8, 8, ['Example GPU'], 'Example GPU', True)
        with patch('settings_window.audio_inventory', return_value=backend.AudioInventory()), \
                patch('settings_window.hardware', return_value=example), \
                patch('voice.load_settings', return_value={}):
            s = settings_window.SettingsWindow(self.w)
        self.addCleanup(lambda: s.close(show_main=False))
        self.assertTrue(s.right_ctrl.get_active())
        with patch('voice.save_settings') as save:
            s.right_ctrl.set_active(False)
        save.assert_called_with(right_ctrl_dictation=False)
        self.assertFalse(self.w.right_ctrl_enabled)
        self.assertFalse(self.w.right_ctrl_hint_box.get_visible())
        self.assertEqual(self.w.record_button.get_tooltip_text(), i18n.t('tip.record'))

        # Info popover carries title and explanation.
        card_texts = []
        child = s.right_ctrl_card.get_first_child()
        while child is not None:
            if hasattr(child, 'get_text'):
                card_texts.append(child.get_text())
            child = child.get_next_sibling()
        self.assertIn('Rechte Strg im Fenster', card_texts)

        # Invalid hand-edited settings fall back to default True.
        self.assertTrue(voice.right_ctrl_dictation({}))
        self.assertTrue(voice.right_ctrl_dictation({'right_ctrl_dictation': 'nope'}))
        self.assertFalse(voice.right_ctrl_dictation({'right_ctrl_dictation': False}))

    def test_existing_clicks_and_standalone_copy_preview_work(self):
        # Existing clicks on studio_record / record_button stay intact.
        self.w.studio_record.emit('clicked')
        self.assertEqual(self.w.state, voice.WindowState.RECORD)
        self.w.audio.segments = 1
        self.w.record_button.emit('clicked')
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)

        # Standalone Right Ctrl tap -> next press -> local transcribe -> copy preview (no auto-send).
        self.w.audio.segments = 0
        self.w.window.is_active = Mock(return_value=True)
        # Hidden window must ignore Right Ctrl.
        self.w.window.get_visible = Mock(return_value=False)
        self.w.press(None, voice.Gdk.KEY_Control_R, 105, 0)
        self.w.release(None, voice.Gdk.KEY_Control_R, 105, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.PAUSE)
        self.w.window.get_visible = Mock(return_value=True)
        now = [10.0]
        with patch('voice.time.monotonic', side_effect=lambda: now[0]), \
                patch('voice.GLib.timeout_add', return_value=1), \
                patch('voice.GLib.source_remove', return_value=True), \
                patch('voice.load_settings', return_value={}), \
                patch('voice.dictation_words', return_value=()):
            self.w.press(None, voice.Gdk.KEY_Control_R, 105, 0)
            now[0] += 0.120
            self.w.release(None, voice.Gdk.KEY_Control_R, 105, voice.Gdk.ModifierType.CONTROL_MASK)
            self.assertEqual(self.w.state, voice.WindowState.RECORD)
            self.w.audio.segments = 1
            self.w.press(None, voice.Gdk.KEY_Control_R, 105, 0)
            self.w.release(None, voice.Gdk.KEY_Control_R, 105, voice.Gdk.ModifierType.CONTROL_MASK)
        self.assertEqual(self.w.state, voice.WindowState.TRANSCRIBE)
        self.w.audio.transcript.return_value = 'Eigenständiger Entwurf'
        self.assertTrue(self.w.tick())
        self.assertEqual(self.w.state, voice.WindowState.PREVIEW)


class WhisptasticAgentUsageTests(unittest.TestCase):
    def test_without_a_known_agent_it_prints_usage_and_starts_nothing(self):
        launcher = Path(__file__).resolve().parent / 'bin/whisptastic-agent'
        for args in ([], ['unknown']):
            result = subprocess.run([str(launcher), *args], stdin=subprocess.DEVNULL, capture_output=True,
                                    text=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertIn('Usage: whisptastic-agent claude', result.stderr)


if __name__ == '__main__':
    unittest.main()
