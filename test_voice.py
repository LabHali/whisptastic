"""No microphone, terminal injection, clipboard, or model network calls in these tests."""
import array
import io
import math
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch
import wave

import backend
import i18n
import voice

i18n.set_language('de')  # the assertions below read German texts; English has its own tests

# Never touch the real user preferences from tests.
voice.SETTINGS = Path(backend.runtime_dir()) / f'whisptastic-test-{os.getpid()}' / 'settings.json'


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
        commands = []
        def fake_spawn(cmd, **_kw):
            commands.append(cmd)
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
                self.assertIsNone(audio.transcript())  # GPU run failed -> CPU retry started
                audio.out.write(b'Hallo Welt')
                self.assertEqual(audio.transcript(), 'Hallo Welt')
            self.assertNotIn('-ng', commands[0])
            self.assertIn('-ng', commands[1])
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


@unittest.skipUnless(os.environ.get('VOICE_INTEGRATION') == '1', 'optional: uses installed models and synthetic speech')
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
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}))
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
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}))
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
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}))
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
        self.w.audio.transcribe.assert_called_once_with('de', voice.engine_options({}))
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
        with patch('voice.open', unittest.mock.mock_open(read_data=json.dumps(broken)), create=True):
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
    loader = SourceFileLoader('claude_editor', str(Path(__file__).with_name('claude-editor')))
    module = module_from_spec(spec_from_loader('claude_editor', loader))
    loader.exec_module(module)
    return module


class SettingsWindowTests(unittest.TestCase):
    """The settings window with real GTK widgets; the microphone is never opened."""

    def setUp(self):
        with patch('voice.load_settings', return_value={}):
            self.w = voice.VoiceWindow(SimpleNamespace(host='Pi', language='de'))
        import settings_window
        self.sw = settings_window
        with patch('settings_window.audio_inventory', return_value=backend.AudioInventory()), \
                patch('voice.load_settings', return_value={}):
            self.s = settings_window.SettingsWindow(self.w)

    def tearDown(self):
        self.s.close(show_main=False)
        self.w.window.destroy()

    def test_start_view_choice_is_saved(self):
        with patch('voice.save_settings') as save:
            self.s.view.set_selected(voice.VIEWS.index('pill'))
        save.assert_called_with(start_view='pill')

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
                patch.object(i18n.Path, 'read_text', return_value='[Formats]\nLANG=de_DE.UTF-8\n'):
            self.assertEqual(i18n.system_language(), 'de')
        with patch.dict(os.environ, {'LANG': 'en_GB.UTF-8'}):
            self.assertEqual(i18n.system_language(), 'en')

    def test_system_language_reads_the_debian_locale_file(self):
        def read_text(path, *args, **kwargs):
            if str(path) == '/etc/default/locale':
                return 'LANG="de_DE.UTF-8"\n'
            raise FileNotFoundError(path)
        with patch.dict(os.environ, {'LANG': 'C.UTF-8', 'LC_ALL': '', 'LC_MESSAGES': '', 'LANGUAGE': ''}), \
                patch.object(i18n.Path, 'read_text', autospec=True, side_effect=read_text):
            self.assertEqual(i18n.system_language(), 'de')

    def test_choice_from_settings_is_validated(self):
        for saved, expected in (('de', 'de'), ('en', 'en'), ('auto', 'auto'), ('xx', 'auto'), (3, 'auto')):
            with patch('builtins.open', unittest.mock.mock_open(read_data=json.dumps({'ui_language': saved}))):
                self.assertEqual(i18n.configured(), expected, saved)

    def test_mode_names_say_what_space_does(self):
        i18n.set_language('en')
        self.assertEqual([i18n.t(k) for k in voice.MODES.values()], ['Space pauses', 'Space finishes', 'Hold Space'])
        i18n.set_language('de')
        self.assertEqual([i18n.t(k) for k in voice.MODES.values()], ['Space pausiert', 'Space beendet', 'Space halten'])

class ConversationViewTests(unittest.TestCase):
    """Classic Claude: the conversation stays visible during dictation; fullscreen Claude is left alone."""

    def run_view(self, tui, fail=False):
        editor = load_claude_editor()
        written = []
        with patch.object(editor, 'claude_tui', return_value=tui), \
                patch.object(editor.os, 'open', return_value=99) as opened, \
                patch.object(editor.os, 'write', side_effect=lambda fd, data: written.append(data) or len(data)), \
                patch.object(editor.os, 'close'):
            try:
                with editor.ConversationView():
                    if fail:
                        raise RuntimeError
            except RuntimeError:
                pass
        return written, opened

    def test_classic_mode_shows_the_conversation_and_switches_back(self):
        self.assertEqual(self.run_view('default')[0], [b'\x1b[?1049l', b'\x1b[?1049h'])

    def test_switch_back_happens_even_on_errors(self):
        self.assertEqual(self.run_view('default', fail=True)[0][-1], b'\x1b[?1049h')

    def test_fullscreen_mode_is_left_alone(self):
        written, opened = self.run_view('fullscreen')
        self.assertEqual(written, [])
        opened.assert_not_called()

    def test_tui_setting_is_read_like_claude(self):
        import tempfile
        editor = load_claude_editor()
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as project:
            Path(home, '.claude').mkdir()
            Path(home, '.claude/settings.json').write_text(json.dumps({'tui': 'fullscreen'}))
            with patch.object(editor.Path, 'home', return_value=Path(home)), \
                    patch.object(editor.Path, 'cwd', return_value=Path(project)):
                self.assertEqual(editor.claude_tui(), 'fullscreen')
                Path(project, '.claude').mkdir()
                Path(project, '.claude/settings.local.json').write_text(json.dumps({'tui': 'default'}))
                self.assertEqual(editor.claude_tui(), 'default')  # project setting wins


class ClaudeOverlayTests(unittest.TestCase):
    """Strg+Alt+V via Herdr: Claude stays visible, the finished text is handed over through a private file."""

    def setUp(self):
        import tempfile
        self.editor = load_claude_editor()
        self.runtime = Path(tempfile.mkdtemp())
        self.root = self.runtime / 'whisptastic-claude.test'
        self.root.mkdir(mode=0o700)
        self.env = patch.dict(os.environ, {'WHISPTASTIC_CLAUDE_TMP': str(self.root)})
        self.env.start()
        self.runtime_patch = patch.object(self.editor, 'runtime_dir', return_value=self.runtime)
        self.runtime_patch.start()

    def tearDown(self):
        import shutil
        self.env.stop()
        self.runtime_patch.stop()
        shutil.rmtree(self.runtime)

    def pending(self, text='Hallo Claude', mode=0o600, age=0):
        path = self.editor.pending_path(self.root, create=True)
        path.write_text(json.dumps({'version': 1, 'text': text}))
        path.chmod(mode)
        if age:
            os.utime(path, (time_now() - age, time_now() - age))
        return path

    def test_pending_text_is_taken_once(self):
        path = self.pending()
        self.assertEqual(self.editor.take_pending(), b'Hallo Claude')
        self.assertFalse(path.exists())
        self.assertIsNone(self.editor.take_pending())

    def test_pending_text_lives_outside_claudes_tmpdir(self):
        self.assertNotEqual(self.editor.pending_path(self.root, create=True).parent, self.root)
        self.assertEqual(oct(self.editor.pending_path(self.root).parent.stat().st_mode & 0o777), '0o700')
        (self.root / 'whisptastic-pending.json').write_text(json.dumps({'version': 1, 'text': 'untergeschoben'}))
        self.assertIsNone(self.editor.take_pending())  # a file in Claude's TMPDIR is never read

    def test_text_not_requested_just_now_is_left_alone(self):
        path = self.pending(age=self.editor.TAKE_SECONDS + 5)
        self.assertIsNone(self.editor.take_pending())
        self.assertTrue(path.exists())  # overlay() delivers it again on the next Ctrl+Alt+V

    def test_exposed_pending_text_is_dropped(self):
        path = self.pending(mode=0o644)
        self.assertIsNone(self.editor.take_pending())
        self.assertFalse(path.exists())

    def test_pending_text_is_cleaned_like_a_dictation(self):
        self.pending('/clear alles')
        self.assertEqual(self.editor.take_pending(), b'Diktat: /clear alles')

    def test_write_is_atomic_and_private(self):
        path = self.editor.pending_path(self.root, create=True)
        self.editor.write_pending(path, b'Hallo')
        self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), [path.name])  # no temp file left

    def test_only_the_topmost_running_claude_process_counts(self):
        env = {b'VISUAL': str(self.editor.EDITOR).encode(), b'WHISPTASTIC_CLAUDE_TMP': str(self.root).encode()}
        replies = {('pane', 'get', 'wH:p1'): {'result': {'pane': {'agent_session': {'agent': 'claude'}}}},
                   ('pane', 'process-info', '--pane', 'wH:p1'): {'result': {'process_info': {
                       'foreground_processes': [{'pid': 300}, {'pid': 200}, {'pid': 100}]}}}}
        tree = {100: (1, 'S'), 200: (100, 'S'), 300: (200, 'S')}  # wrapper -> claude -> MCP server
        envs = {100: {}, 200: env, 300: env}  # the wrapper exports VISUAL only after its own start
        with patch.object(self.editor, 'herdr', side_effect=lambda *a: replies[a]), \
                patch.object(self.editor, 'process_info', side_effect=lambda pid: tree[pid]), \
                patch.object(self.editor, 'process_env', side_effect=lambda pid: envs[pid]):
            self.assertEqual(self.editor.claude_in_pane('wH:p1'), (200, self.root))
            tree[200] = (100, 'T')  # Ctrl+Z: stopped
            self.assertIsNone(self.editor.claude_in_pane('wH:p1'))

    def test_nothing_is_sent_when_claude_left_the_pane_during_dictation(self):
        answers = iter([(os.getpid(), self.root), None])
        with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': 'wH:p1'}), \
                patch.object(self.editor, 'claude_in_pane', side_effect=lambda pane: next(answers)), \
                patch.object(self.editor, 'herdr') as herdr, \
                patch.object(self.editor, 'notify') as notify, \
                patch.object(self.editor, 'dictate', return_value=b'Hallo'):
            self.assertEqual(self.editor.overlay(), 0)
        herdr.assert_not_called()
        notify.assert_called_once()

    def test_other_panes_get_the_key_unchanged(self):
        calls = []
        with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': 'wH:p9'}), \
                patch.object(self.editor, 'claude_in_pane', return_value=None), \
                patch.object(self.editor, 'herdr', side_effect=lambda *a: calls.append(a) or {}), \
                patch.object(self.editor, 'dictate') as dictate:
            self.assertEqual(self.editor.overlay(), 0)
        self.assertEqual(calls, [('pane', 'send-keys', 'wH:p9', 'ctrl+alt+v')])
        dictate.assert_not_called()

    def test_claude_pane_gets_only_ctrl_g_after_the_text_is_ready(self):
        calls = []

        def herdr(*args):
            calls.append(args)
            if args[:2] == ('pane', 'send-keys'):
                self.assertEqual(self.editor.take_pending(), b'Hallo')  # Claude's editor takes it
            return {}

        with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': 'wH:p1'}), \
                patch.object(self.editor, 'claude_in_pane', return_value=(os.getpid(), self.root)), \
                patch.object(self.editor, 'herdr', side_effect=herdr), \
                patch.object(self.editor, 'dictate', return_value=b'Hallo'):
            self.assertEqual(self.editor.overlay(), 0)
        self.assertEqual(calls, [('pane', 'send-keys', 'wH:p1', 'ctrl+g')])  # no text, no Enter

    def test_cancelled_dictation_sends_nothing(self):
        with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': 'wH:p1'}), \
                patch.object(self.editor, 'claude_in_pane', return_value=(os.getpid(), self.root)), \
                patch.object(self.editor, 'herdr') as herdr, \
                patch.object(self.editor, 'dictate', return_value=None):
            self.assertEqual(self.editor.overlay(), 0)
        herdr.assert_not_called()

    def test_editor_appends_dictation_to_claudes_draft(self):
        folder = self.root / f'claude-{os.getuid()}'
        folder.mkdir(mode=0o700)
        draft = folder / 'claude-prompt-12345678-1234-1234-1234-123456789abc.md'
        draft.write_bytes(b'vorher')
        draft.chmod(0o600)
        import bridge
        with patch.object(self.editor.sys, 'argv', ['claude-editor', str(draft)]), \
                patch.object(self.editor, 'ConversationView', MagicMock()), \
                patch.object(bridge, 'drop_typeahead') as flush, \
                patch.object(self.editor, 'dictate', return_value=b'Hallo Claude'):
            self.assertEqual(self.editor.main(), 0)
        self.assertEqual(draft.read_bytes(), b'vorher\n\nHallo Claude')
        flush.assert_called_once()

    def test_sessions_started_before_1_7_keep_working(self):
        old_root = self.runtime / 'herdr-voice-claude.old'
        old_root.mkdir(mode=0o700)
        with patch.dict(os.environ, {'HERDR_VOICE_CLAUDE_TMP': str(old_root)}):
            os.environ.pop('WHISPTASTIC_CLAUDE_TMP', None)
            self.assertEqual(self.editor.private_root(self.editor.draft_root_env()), old_root)
        env = {b'VISUAL': str(self.editor.OLD_EDITOR).encode(), b'HERDR_VOICE_CLAUDE_TMP': str(old_root).encode()}
        replies = {('pane', 'get', 'wH:p1'): {'result': {'pane': {'agent_session': {'agent': 'claude'}}}},
                   ('pane', 'process-info', '--pane', 'wH:p1'): {'result': {'process_info': {
                       'foreground_processes': [{'pid': 200}]}}}}
        with patch.object(self.editor, 'herdr', side_effect=lambda *a: replies[a]), \
                patch.object(self.editor, 'process_info', return_value=(1, 'S')), \
                patch.object(self.editor, 'process_env', return_value=env):
            self.assertEqual(self.editor.claude_in_pane('wH:p1'), (200, old_root))

    def test_bad_pane_ids_are_rejected(self):
        for bad in ('wH:p1; rm -rf ~', '--help', ''):
            with patch.dict(os.environ, {'HERDR_ACTIVE_PANE_ID': bad}), \
                    patch.object(self.editor, 'herdr') as herdr:
                self.assertEqual(self.editor.overlay(), 1, bad)
        herdr.assert_not_called()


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
            seen.append(argv)
            raise FileNotFoundError
        with patch.object(self.bridge.subprocess, 'Popen', side_effect=popen), self.assertRaises(FileNotFoundError):
            self.bridge.dictate(0, 'Codex')
        self.assertEqual(seen, [[str(Path.home() / '.local/bin/whisptastic'), '--host', 'Codex']])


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
        flush = patch.object(bridge, 'drop_typeahead')
        flush.start()
        self.addCleanup(flush.stop)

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
                patch.object(self.editor.os, 'execv', side_effect=FileNotFoundError), patch('sys.stderr'):
            self.assertEqual(self.editor.main(), 1)

    def test_other_files_open_in_a_normal_editor(self):
        with patch.object(self.editor.sys, 'argv', ['codex-editor', '/tmp/COMMIT_EDITMSG']), \
                patch.object(self.editor.os, 'execv', side_effect=SystemExit(0)) as execv, \
                patch.object(self.editor, 'dictate') as dictate:
            with self.assertRaises(SystemExit):
                self.editor.main()
        execv.assert_called_once_with('/usr/bin/nano', ['/usr/bin/nano', '--', '/tmp/COMMIT_EDITMSG'])
        dictate.assert_not_called()

    def test_dictation_lands_in_the_codex_draft(self):
        path = self.home / 'editor' / '.tmpAbC123.md'
        path.write_bytes(b'vorher')
        path.chmod(0o600)
        with patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'dictate', return_value=b'Hallo Codex') as dictate:
            self.assertEqual(self.editor.main(), 0)
        self.assertEqual(path.read_bytes(), b'vorher\n\nHallo Codex')
        self.assertEqual(dictate.call_args.args[1], 'Codex')

    def test_failure_leaves_the_draft_and_reports(self):
        path = self.home / 'editor' / '.tmpAbC123.md'
        path.write_bytes(b'vorher')
        path.chmod(0o644)  # readable by others: refused
        with patch.object(self.editor.sys, 'argv', ['codex-editor', str(path)]), \
                patch.object(self.editor, 'dictate') as dictate, patch('sys.stderr'):
            self.assertEqual(self.editor.main(), 1)
        dictate.assert_not_called()
        self.assertEqual(path.read_bytes(), b'vorher')

    def test_whisptastic_accepts_codex_as_host(self):
        self.assertIn('Codex', voice.HOSTS)


def time_now():
    import time
    return time.time()

if __name__ == '__main__':
    unittest.main()
