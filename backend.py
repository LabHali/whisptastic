# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local audio I/O. Audio is nameless; Whisper output paths exist only in private sandbox tmpfs."""
import array
import errno
import json
import math
import fcntl
import os
from pathlib import Path
import re
import resource
import stat
import struct
import subprocess
import sys
import time
import unicodedata

from i18n import STRINGS, t

RATE = 16000
HOLD_SECONDS = 15 * 60  # watchdog for both push-to-talk and hands-free recording
MAX_AUDIO = RATE * 2 * HOLD_SECONDS
MAX_TEXT = 96 * 1024
TRANSCRIBE_SECONDS = 600
STOP_SECONDS = 1.0  # recorder shutdown after EOF on its control pipe (prlimit, bwrap, bash, pw-record)
STALL_SECONDS = 1.5  # no new audio for this long while recording = device lost
FRAME_SAMPLES = RATE // 40  # 25 ms level frames
FRAME_BYTES = FRAME_SAMPLES * 2
HIGHPASS = 1 / (1 + 2 * math.pi * 100 / RATE)  # one-pole high-pass at 100 Hz for the voice level


def db(amplitude):
    """0..1 amplitude to dBFS, floored at -100."""
    return -100.0 if amplitude <= 0.00001 else max(-100.0, 20 * math.log10(amplitude))
HOME = Path.home()


def resolve_engine_paths(home=None):
    """Prefer Whisptastic's own versioned engine and models directories; fall back to legacy ~/.local/src/whisper.cpp."""
    base = Path.home() if home is None else Path(home)
    share = base / '.local/share/whisptastic'
    legacy = base / '.local/src/whisper.cpp'
    own_engine = share / 'engine/current'
    if (own_engine / 'build/bin/parakeet-cli').is_file() or (own_engine / 'build/bin/whisper-cli').is_file():
        whisper = own_engine
    else:
        whisper = legacy
    own_models = share / 'models'
    models = own_models if own_models.is_dir() else legacy / 'models'
    return whisper, models


WHISPER, MODELS = resolve_engine_paths(HOME)
BUILD = WHISPER / 'build/bin'
GPU_BUILD = WHISPER / 'build-vulkan/bin'
RADV_ICD = Path('/usr/share/vulkan/icd.d/radeon_icd.x86_64.json')
BWRAP = '/usr/bin/bwrap'
# x86_64 programs always ask for this loader (ELF interpreter). Where the system libraries really live differs:
# /usr/lib64 (Fedora, openSUSE), /usr/lib/x86_64-linux-gnu (Debian, Ubuntu), /usr/lib (Arch). The loader's real
# location tells which one it is; the default search path of that loader covers it, so no ld.so.cache is needed.
LOADER = '/lib64/ld-linux-x86-64.so.2'


def system_lib_dir(loader=LOADER):
    """Folder of the real loader file. Without one (not x86_64) the sandboxes cannot start: bwrap then fails on
    the missing path, nothing is opened."""
    try:
        return Path(os.path.realpath(loader, strict=True)).parent
    except OSError:
        return Path('/usr/lib64')


LIB_DIR = system_lib_dir()
SYSTEM_LIBS = (
    'ld-linux-x86-64.so.2', 'libstdc++.so.6', 'libm.so.6', 'libgcc_s.so.1',
    'libc.so.6', 'libgomp.so.1',
)
# What bash needs differs per distribution (Fedora, Debian: libtinfo; Arch: readline and ncursesw).
# Mounted when present; bash only runs in the Whisper sandbox to copy the result out.
SHELL_LIBS = ('libtinfo.so.6', 'libreadline.so.8', 'libncursesw.so.6')
WHISPER_LIBS = ('libwhisper.so.1', 'libggml.so.0', 'libggml-cpu.so.0', 'libggml-base.so.0')
# Model catalog (models.json): the only files that can be selected. install.sh installs them only after the
# SHA256 matches. Best measured model first; the GPU is used if present, otherwise the CPU.
CATALOG_FILE = Path(__file__).with_name('models.json')


TEXT_FIELDS = ('variant', 'languages', 'speed', 'note')  # i18n keys shown in the settings window


def valid_entry(entry):
    """True if a catalog entry has every field the app and install.sh use, with the right type."""
    return (isinstance(entry, dict)
            and isinstance(entry.get('id'), str) and re.fullmatch(r'[a-z0-9-]{1,40}', entry['id'])
            and isinstance(entry.get('file'), str) and re.fullmatch(r'ggml-[A-Za-z0-9._-]{1,80}\.bin', entry['file'])
            and entry.get('engine') in ('whisper', 'parakeet')
            and isinstance(entry.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', entry['sha256'])
            and type(entry.get('bytes')) is int and entry['bytes'] > 0
            and isinstance(entry.get('url'), str)
            and re.fullmatch(r'https://huggingface\.co/[A-Za-z0-9._/-]+', entry['url'])
            and entry['url'].endswith('/' + entry['file'])
            and isinstance(entry.get('name'), str) and 0 < len(entry['name']) <= 60
            and all(isinstance(entry.get(k), str) and entry[k] in STRINGS for k in TEXT_FIELDS)
            and (entry.get('wer') is None or (type(entry['wer']) in (int, float) and 0 < entry['wer'] < 100))
            and isinstance(entry.get('default', False), bool))


def load_catalog(path=CATALOG_FILE, strict=False):
    """Validated catalog entries. A broken or duplicate entry is skipped; exactly one default is kept.
    strict=True (install.sh) raises ValueError instead, so an installer never runs on half a catalog."""
    try:
        entries = json.loads(path.read_text(encoding='utf-8'))['models']
        if not isinstance(entries, list):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError):
        if strict:
            raise ValueError(f'{path}: unreadable catalog')
        return []
    catalog, files, ids = [], set(), set()
    for index, entry in enumerate(entries):
        if not valid_entry(entry) or entry['file'] in files or entry['id'] in ids:
            if strict:
                raise ValueError(f'{path}: invalid or duplicate entry #{index + 1}')
            continue
        files.add(entry['file'])
        ids.add(entry['id'])
        catalog.append(dict(entry))
    defaults = [e for e in catalog if e.get('default')]
    if strict and len(defaults) != 1:
        raise ValueError(f'{path}: exactly one default model needed, found {len(defaults)}')
    for extra in defaults[1:]:
        extra['default'] = False
    return catalog


CATALOG = load_catalog()
ENGINES = {entry['file']: entry['engine'] for entry in CATALOG}
CATALOG_BY_FILE = {entry['file']: entry for entry in CATALOG}
PREFERRED_MODELS = tuple(e['file'] for e in CATALOG if e.get('default')) + tuple(
    e['file'] for e in sorted(CATALOG, key=lambda e: (e.get('wer') is None, e.get('wer') or 0)) if not e.get('default'))


def model_ready(file):
    """A catalog file on disk with exactly the catalog size. install.sh checks the SHA256 before it moves a
    download in place; the size check here also rejects partial copies and same-named files from other
    download scripts at no cost."""
    entry = CATALOG_BY_FILE.get(file)
    try:
        return entry is not None and (MODELS / file).stat().st_size == entry['bytes']
    except OSError:
        return False


def installed_models():
    """Usable catalog files, in catalog order."""
    return [entry['file'] for entry in CATALOG if model_ready(entry['file'])]


DEFAULT_ENGINE = {'model': PREFERRED_MODELS[0] if PREFERRED_MODELS else 'ggml-small.bin', 'threads': 4, 'gpu': True}


def engine_options(settings):
    """Validated model/threads/gpu from user settings; unknown values fall back to defaults."""
    options = dict(DEFAULT_ENGINE)
    options['model'] = next((m for m in PREFERRED_MODELS if model_ready(m)), DEFAULT_ENGINE['model'])
    model = settings.get('model')
    if isinstance(model, str) and model in ENGINES and model_ready(model):
        options['model'] = model
    threads = settings.get('threads')
    if isinstance(threads, int) and not isinstance(threads, bool) and 1 <= threads <= 64:
        options['threads'] = threads
    if isinstance(settings.get('gpu'), bool):
        options['gpu'] = settings['gpu']
    return options


class VoiceError(Exception):
    pass


TMPFS_SEEN = set()  # (path, st_dev) findmnt already confirmed as tmpfs; the relay asks several times a second


def runtime_dir():
    path = Path(os.environ.get('XDG_RUNTIME_DIR', '/')).resolve()
    try:
        info = path.stat()
    except OSError:
        raise VoiceError(t('error.runtime_check')) from None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise VoiceError(t('error.runtime_missing'))
    if (path, info.st_dev) not in TMPFS_SEEN:
        try:
            fs = subprocess.check_output(['/usr/bin/findmnt', '-n', '-o', 'FSTYPE', '--target', path],
                                         env={}, stderr=subprocess.DEVNULL, text=True, timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            raise VoiceError(t('error.runtime_check')) from None
        if fs != 'tmpfs':
            raise VoiceError(t('error.runtime_missing'))
        TMPFS_SEEN.add((path, info.st_dev))
    return path


def lock_runtime(path):
    fd = os.open(path / 'whisptastic.lock', os.O_CLOEXEC | os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            raise VoiceError(t('error.already_open')) from None
        raise
    return fd


def anonymous_file(path):
    # No named-file fallback: SIGKILL must not leave a recording behind.
    return os.fdopen(os.open(path, os.O_TMPFILE | os.O_RDWR | os.O_CLOEXEC, 0o600), 'w+b', buffering=0)


def box():
    return [BWRAP, '--unshare-all', '--unshare-user', '--disable-userns', '--die-with-parent',
            '--new-session', '--clearenv', '--dev', '/dev', '--chdir', '/', '--setenv', 'LC_ALL', 'C']


# Last mounts of every sandbox. bwrap's --remount-ro / does not reach the --dev /dev tmpfs, which has no size limit:
# without its own remount a hostile engine could fill the RAM with many files below the per-file limit.
SEAL = ['--remount-ro', '/dev', '--remount-ro', '/']


def readonly(src, dest):
    return ['--ro-bind', str(src), str(dest)]


NODE_NAME = re.compile(r'[A-Za-z0-9_.:@-]{1,200}')


KIND_LABELS = {'usb': 'USB', 'bluetooth': 'Bluetooth', 'internal': 'bus.internal', 'other': 'bus.external'}
HEADSET_FORM_FACTORS = ('headset', 'handsfree', 'headphone')
HEADSET_PROFILES = ('headset-head-unit', 'headset-head-unit-msbc', 'headset-head-unit-cvsd', 'handsfree')


class Microphone:
    """One PipeWire capture source, described with the system's own metadata (as KDE shows it)."""

    __slots__ = ('name', 'label', 'kind', 'priority')

    def __init__(self, name, label, kind, priority):
        self.name, self.label, self.kind, self.priority = name, label, kind, priority

    @property
    def title(self):
        kind = KIND_LABELS[self.kind]
        return f'{self.label} · {t(kind) if kind in STRINGS else kind}'

    def __eq__(self, other):
        return isinstance(other, Microphone) and (self.name, self.label, self.kind) == (other.name, other.label, other.kind)

    def __repr__(self):
        return f'Microphone({self.name!r}, {self.kind})'


class AudioInventory:
    """Capture sources, the system default input and notes for Bluetooth devices without an active mic."""

    def __init__(self, microphones=(), default=None, idle_headsets=()):
        self.microphones = list(microphones)
        self.default = default
        self.idle_headsets = list(idle_headsets)

    def find(self, name):
        return next((m for m in self.microphones if m.name == name), None)


def display_text(value, limit=120):
    """Plain, single-line display text: control and bidi-override characters removed (no spoofing)."""
    if not isinstance(value, (str, int)):
        return ''
    text = ''.join(c for c in str(value) if unicodedata.category(c) not in ('Cc', 'Cf', 'Cs', 'Co', 'Cn'))
    return ' '.join(text.split())[:limit]



def _kind(props):
    bus = props.get('device.bus') or ''
    if bus == 'bluetooth' or props.get('device.api') == 'bluez5' or 'api.bluez5.address' in props:
        return 'bluetooth'
    if bus == 'usb':
        return 'usb'
    if bus in ('pci', 'platform', 'isa', 'soundwire') or props.get('device.form-factor') == 'internal':
        return 'internal'
    return 'other'


def parse_inventory(objects):
    """Build an AudioInventory from `pw-dump` JSON. Pure function, no I/O (tested)."""
    if not isinstance(objects, list):
        return AudioInventory()
    devices, nodes, default = {}, [], None
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        kind = str(obj.get('type', ''))
        info = obj.get('info') if isinstance(obj.get('info'), dict) else {}
        props = info.get('props') if isinstance(info.get('props'), dict) else {}
        if kind.endswith(':Device'):
            devices[obj.get('id')] = (props, info.get('params') if isinstance(info.get('params'), dict) else {})
        elif kind.endswith(':Node'):
            nodes.append(props)
        elif kind.endswith(':Metadata') and (obj.get('props') or {}).get('metadata.name') == 'default':
            for entry in obj.get('metadata') or []:
                if isinstance(entry, dict) and entry.get('key') == 'default.audio.source':
                    value = entry.get('value')
                    default = value.get('name') if isinstance(value, dict) else None
    microphones, with_source = [], set()
    for props in nodes:
        name = props.get('node.name')
        if props.get('media.class') != 'Audio/Source' or not isinstance(name, str) or not NODE_NAME.fullmatch(name):
            continue
        device_props = devices.get(props.get('device.id'), ({}, {}))[0]
        merged = {**device_props, **props}
        priority = props.get('priority.session')
        microphones.append(Microphone(name, display_text(props.get('node.description')) or name, _kind(merged),
                                      priority if isinstance(priority, int) else 0))
        with_source.add(props.get('device.id'))
    idle = []
    for device_id, (props, params) in devices.items():
        if device_id in with_source or _kind(props) != 'bluetooth':
            continue
        name = display_text(props.get('device.description')) or t('bus.bluetooth_device')
        profiles = [p for p in params.get('EnumProfile') or [] if isinstance(p, dict)]
        if any(p.get('name') in HEADSET_PROFILES and p.get('available') != 'no' for p in profiles):
            idle.append(t('note.headset_profile', name=name))
        elif props.get('device.form-factor') in HEADSET_FORM_FACTORS:
            # A headset whose system offers no voice profile at all: HFP/HSP is switched off in the
            # Bluetooth/WirePlumber configuration (e.g. bluez5.roles without hfp/hsp).
            idle.append(t('note.headset_blocked', name=name))
    microphones.sort(key=lambda m: m.label.lower())
    return AudioInventory(microphones, default if isinstance(default, str) else None, sorted(idle))


def audio_inventory():
    """Read the local PipeWire graph (metadata only, never audio)."""
    env = {k: os.environ[k] for k in ('XDG_RUNTIME_DIR',) if k in os.environ}
    try:
        raw = subprocess.check_output(['/usr/bin/pw-dump'], env=env, cwd='/', stderr=subprocess.DEVNULL,
                                      timeout=3)
        return parse_inventory(json.loads(raw))
    except (OSError, ValueError, subprocess.SubprocessError):
        return AudioInventory()


def microphone_choices(settings, inventory):
    """(choices, titles) for every microphone picker: 'auto' first, then the connected devices. A saved
    fixed device that is not connected stays listed instead of silently vanishing."""
    current = settings.get('microphone', 'auto')
    choices = ['auto'] + [m.name for m in inventory.microphones]
    try:
        auto, _note = resolve_microphone('auto', inventory)
        auto_title = t('mic.auto', title=auto.title)
    except VoiceError:
        auto_title = t('mic.auto_plain')
    titles = [auto_title] + [m.title for m in inventory.microphones]
    if current not in choices:
        saved = display_text(settings.get('microphone_title'))
        choices.append(current)
        titles.append(t('mic.disconnected', title=saved or t('mic.saved')))
    return choices, titles


def resolve_microphone(choice, inventory):
    """Pick the capture source. Returns (Microphone, note or None).

    'auto' follows the system default input (KDE sound settings / WirePlumber), which already handles
    plugging devices in and out; without one, the source with the highest session priority is used.
    A fixed choice that is not connected falls back to 'auto' with a note instead of failing.
    """
    if not inventory.microphones:
        raise VoiceError(t('error.no_microphone'))
    note = None
    if choice != 'auto':
        chosen = inventory.find(choice)
        if chosen is not None:
            return chosen, None
        note = t('note.fallback')
    default = inventory.find(inventory.default) if inventory.default else None
    return default or max(inventory.microphones, key=lambda m: (m.priority, m.label)), note


def threads_for(threads):
    return str(max(1, min(int(threads), len(os.sched_getaffinity(0)))))


def pick_gpu(candidates):
    """Choose among (render node, sysfs dir) pairs: AMD only (RADV is the bound driver), most VRAM wins,
    so a desktop's discrete card beats the processor's integrated graphics."""
    best = None
    for node, sysfs in candidates:
        try:
            if (sysfs / 'vendor').read_text().strip() != '0x1002':
                continue
            vram = int((sysfs / 'mem_info_vram_total').read_text())
        except (OSError, ValueError):
            continue
        if best is None or vram > best[0]:
            best = (vram, node, sysfs)
    return best[1:] if best else None


def gpu_device():
    """Render node and PCI sysfs dir of the GPU to use, or None (no Vulkan build or no AMD GPU)."""
    if not (GPU_BUILD / 'libggml-vulkan.so.0').is_file():
        return None
    candidates = []
    for node in sorted(Path('/dev/dri').glob('renderD*')):
        try:
            info = node.stat()
            if stat.S_ISCHR(info.st_mode):
                sysfs = Path(f'/sys/dev/char/{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}/device').resolve()
                candidates.append((node, sysfs))
        except OSError:
            continue
    return pick_gpu(candidates)


PCI_IDS = (Path('/usr/share/hwdata/pci.ids'), Path('/usr/share/misc/pci.ids'))
VENDORS = {'0x1002': 'AMD', '0x10de': 'NVIDIA', '0x8086': 'Intel'}


class Hardware:
    """What this computer has, read from /proc and /sys at start-up (no subprocess, no network)."""

    __slots__ = ('cpu', 'cores', 'threads', 'usable_threads', 'gpus', 'gpu_ready', 'vulkan_build')

    def __init__(self, cpu, cores, threads, usable_threads, gpus, gpu_ready, vulkan_build):
        self.cpu, self.cores, self.threads, self.usable_threads = cpu, cores, threads, usable_threads
        self.gpus, self.gpu_ready, self.vulkan_build = gpus, gpu_ready, vulkan_build

    @property
    def gpu(self):
        """Name of the GPU Whisptastic uses, else of the first one found, else None."""
        return self.gpu_ready or (self.gpus[0] if self.gpus else None)


def pci_name(vendor, device, sources=None):
    """Marketing name from the system's pci.ids, e.g. 'Phoenix1 [Radeon 740M / 760M / 780M]'."""
    sources = PCI_IDS if sources is None else sources  # looked up at call time, so tests can swap it
    vendor, device = vendor.lower().removeprefix('0x'), device.lower().removeprefix('0x')
    for path in sources:
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                in_vendor = False
                for line in f:
                    if line.startswith('#') or not line.strip():
                        continue
                    if not line.startswith('\t'):
                        if in_vendor:
                            return None
                        in_vendor = line.startswith(vendor + '  ')
                    elif in_vendor and line.startswith('\t' + device + '  '):
                        return display_text(line.split('  ', 1)[1].strip(), 80)
        except OSError:
            continue
    return None


def gpu_title(sysfs):
    vendor = (sysfs / 'vendor').read_text().strip()
    name = pci_name(vendor, (sysfs / 'device').read_text().strip())
    brand = VENDORS.get(vendor, 'GPU')
    if name and '[' in name and ']' in name:  # 'Phoenix1 [Radeon 740M / 760M / 780M]' -> 'Radeon 740M / 760M / 780M'
        name = name[name.index('[') + 1:name.rindex(']')].strip()
    if not name:
        return brand
    return name if name.startswith(brand) else f'{brand} {name}'  # 'Intel Arc Graphics', not 'Intel Intel …'



def narrow(name, cpu):
    brand, _, models = name.partition(' ')
    models = models.removesuffix(' Graphics')  # pci.ids: 'Radeon 740M / 760M / 780M Graphics'
    options = [m.strip() for m in models.split('/') if m.strip()]
    if len(options) == 1:
        return f'{brand} {options[0]}'  # 'Radeon 780M /' -> 'Radeon 780M'
    if len(options) > 1:
        family = options[0].rsplit(' ', 1)[0]  # 'Radeon'
        for option in options:
            full = option if ' ' in option else f'{family} {option}'
            if full in cpu:
                return f'{brand} {full}'
    return name


def detect_hardware(cpuinfo=Path('/proc/cpuinfo'), drm=Path('/sys/class/drm')):
    cpu, cores, threads = None, set(), 0
    physical = core = None
    try:
        for line in cpuinfo.read_text(errors='replace').splitlines():
            key, _, value = line.partition(':')
            key, value = key.strip(), value.strip()
            if key == 'processor':
                threads += 1
            elif key == 'model name' and cpu is None:
                cpu = display_text(value, 80)
            elif key == 'physical id':
                physical = value
            elif key == 'core id':
                core = value
                cores.add((physical, core))
    except (OSError, ValueError):
        pass
    gpus = []
    for card in sorted(drm.glob('card[0-9]*')):
        if '-' in card.name:
            continue  # connectors like card1-DP-1
        try:
            gpus.append(gpu_title((card / 'device').resolve()))
        except (OSError, ValueError):  # ValueError: undecodable sysfs content
            continue
    ready = gpu_device()
    ready_name = None
    if ready is not None:
        try:
            ready_name = gpu_title(ready[1])
        except (OSError, ValueError):
            ready_name = 'AMD'
    threads = threads or os.cpu_count() or 1
    if cpu:  # 'Radeon 740M / 760M / 780M' share one PCI id; an APU's CPU name says which one it is
        gpus = [narrow(name, cpu) for name in gpus]
        ready_name = ready_name and narrow(ready_name, cpu)
    return Hardware(cpu or t('hw.cpu_unknown'), len(cores) or threads, threads, len(os.sched_getaffinity(0)),
                    gpus, ready_name, (GPU_BUILD / 'libggml-vulkan.so.0').is_file())


_HARDWARE = []


def hardware(refresh=False):
    """Detected once per process (at app start); refresh=True reads again."""
    if refresh or not _HARDWARE:
        _HARDWARE[:] = [detect_hardware()]
    return _HARDWARE[0]


def system_libs():
    """Read-only system library folder at its real path plus the loader at the path every program asks for."""
    return readonly(LIB_DIR, LIB_DIR) + readonly(os.path.realpath(LOADER), LOADER)


def library_path():
    return f'/whisper:/lib64:{LIB_DIR}'


def tool(name):
    """System program by name: /usr/bin first, /bin on systems without the merged /usr."""
    return next((p for p in (Path('/usr/bin') / name, Path('/bin') / name) if p.is_file()), Path('/usr/bin') / name)


def engine_base(libs, gpu=None):
    """gpu: None for CPU, or the (render node, sysfs dir) pair from gpu_device()."""
    args = box()
    if gpu:
        # Vulkan needs Mesa's RADV driver and its system libraries. Only the render node is passed
        # in: no display node (card*), no other devices, still no network, home or sockets.
        node, sysfs = gpu
        args += system_libs()
        args += readonly(RADV_ICD, '/vulkan/radeon_icd.json')
        args += ['--dev-bind', str(node), str(node)]
        args += readonly(Path('/sys/dev/char'), '/sys/dev/char') + readonly(sysfs, sysfs)
        # No shader cache: it would be thrown away after every run anyway and only count against
        # the file size limit.
        args += ['--size', str(ENGINE_FILE_LIMIT), '--tmpfs', '/cache', '--setenv', 'VK_DRIVER_FILES', '/vulkan/radeon_icd.json',
                 '--setenv', 'MESA_SHADER_CACHE_DISABLE', 'true', '--setenv', 'HOME', '/cache']
    else:
        for lib in SYSTEM_LIBS:
            args += readonly(LIB_DIR / lib, '/lib64/' + lib)
        for lib in SHELL_LIBS:
            if (LIB_DIR / lib).is_file():
                args += readonly(LIB_DIR / lib, '/lib64/' + lib)
        # Programs started without the loader's --library-path (bash, cat) look here too. /lib64 is not in the
        # default search path of every distribution's loader (Debian, Ubuntu: /lib/x86_64-linux-gnu).
        args += ['--setenv', 'LD_LIBRARY_PATH', '/lib64']
    build = GPU_BUILD if gpu else BUILD
    for lib in libs + (('libggml-vulkan.so.0',) if gpu else ()):
        args += readonly(build / lib, '/whisper/' + lib)
    return args, build


def device_flags(gpu):
    return [] if gpu else ['-ng']


def parakeet_command(threads=4, model=None, gpu=None):
    # Parakeet detects the language itself and writes only the transcript to stdout.
    args, build = engine_base(WHISPER_LIBS + ('libparakeet.so.1',), gpu)
    args += readonly(build / 'parakeet-cli', '/whisper/parakeet-cli')
    args += readonly(model, '/whisper/model.bin')
    args += [*SEAL, '--', LOADER, '--library-path', library_path(),
             '/whisper/parakeet-cli', '-m', '/whisper/model.bin', '-f', '-', *device_flags(gpu),
             '-t', threads_for(threads)]
    return args


def transcriber_command(language, options):
    model = MODELS / options['model']
    if not model_ready(options["model"]):
        raise VoiceError(t('error.no_model'))
    gpu = gpu_device() if options.get('gpu') else None
    if ENGINES[options['model']] == 'parakeet':
        return parakeet_command(options['threads'], model, gpu)
    return whisper_command(language, options['threads'], model, gpu, options.get('prompt'))


def whisper_command(language, threads=4, model=None, gpu=None, prompt=None):
    args, build = engine_base(WHISPER_LIBS, gpu)
    args += readonly(build / 'whisper-cli', '/whisper/whisper-cli')
    args += readonly(model, '/whisper/model.bin')
    args += readonly(tool('bash'), '/bin/bash') + readonly(tool('cat'), '/bin/cat')
    # whisper-cli 1.9.5 disables -pp for -of -. Keep the result in sandbox tmpfs,
    # discard its realtime stdout and copy out only the validated process result.
    args += ['--size', str(256 * 1024), '--tmpfs', '/result', *SEAL, '--',
             '/bin/bash', '-c', '"$@" >/dev/null && exec /bin/cat /result/text.txt', 'voice-whisper',
             LOADER, '--library-path', library_path(), '/whisper/whisper-cli',
             '-m', '/whisper/model.bin', '-f', '-', '-l', language, *device_flags(gpu),
             '-t', threads_for(threads), '-np', '-sns', '-pp', '-otxt', '-of', '/result/text']
    if prompt:
        args += ['--prompt', prompt]  # one argv entry, no shell: whisper-cli takes the next argument as it is
    return args


# EOF on the control pipe is the only graceful stop. The sandbox has its own wall-clock
# watchdog even if GTK is stuck and the audio graph is producing no samples.
# pw-record writes stdout through stdio: 4096-byte blocks, one every 128 ms at 16 kHz (measured). With
# coreutils' libstdbuf (what `stdbuf -o0` preloads) each PipeWire cycle is written at once, so the level display
# follows the voice three times sooner. Measured with PipeWire 1.6.11, timestamps of each read()
# on the pipe: plain 4096 bytes every 128-130 ms; unbuffered 1310-1366 bytes every ~43 ms; through Audio.frames()
# in this sandbox a median of 41 ms between new frames. --latency=20ms is only a request; the graph quantum wins.
# Without the library: 128 ms blocks.
STDBUF_LIB = next((path for path in (Path('/usr/libexec/coreutils/libstdbuf.so'), LIB_DIR / 'coreutils/libstdbuf.so',
                                      Path('/usr/lib/coreutils/libstdbuf.so')) if path.is_file()),
                  Path('/usr/libexec/coreutils/libstdbuf.so'))
RECORD_CONTROL = r'''
limit=$1; unbuffered=$2; shift 2
if [[ -n $unbuffered ]]; then
    LD_PRELOAD=$unbuffered _STDBUF_O=0 /usr/bin/pw-record "$@" </dev/null &
else
    /usr/bin/pw-record "$@" </dev/null &
fi
rec=$!
IFS= read -r -t "$limit" unused
if (( $? != 1 )); then
    kill -KILL "$rec" 2>/dev/null
    wait "$rec" 2>/dev/null
    exit 124
fi
kill -TERM "$rec" 2>/dev/null || exit 126
wait "$rec"
'''


def recorder_command(path, target):
    # A broader read-only system library mount here keeps PipeWire plugin loading stable.
    # No home, DBus, display, system /etc, physical devices or other Runtime sockets.
    return box() + [*system_libs(),
                    *readonly('/usr/share/pipewire', '/usr/share/pipewire'),
                    *readonly('/usr/bin/pw-record', '/usr/bin/pw-record'),
                    *(readonly(STDBUF_LIB, STDBUF_LIB) if STDBUF_LIB.is_file() else []),
                    *readonly(tool('bash'), '/usr/bin/bash'),
                    *readonly(path / 'pipewire-0', '/run/voice/pipewire-0'),
                    '--setenv', 'XDG_RUNTIME_DIR', '/run/voice',
                    '--setenv', 'PIPEWIRE_RUNTIME_DIR', '/run/voice',
                    *SEAL, '--', '/usr/bin/bash', '-c', RECORD_CONTROL,
                    'voice-capture', str(HOLD_SECONDS + 2), str(STDBUF_LIB) if STDBUF_LIB.is_file() else '',
                    '--remote=pipewire-0',
                    '--media-category=Capture', '--rate=16000', '--channels=1', '--format=s16',
                    '-P', '{ node.dont-reconnect = true node.dont-fallback = true }',
                    '--latency=20ms', '--raw', f'--sample-count={RATE * (HOLD_SECONDS + 2)}',
                    f'--target={target}', '-']


PRLIMIT = '/usr/bin/prlimit'
RECORDER_FILE_LIMIT = MAX_AUDIO + 4 * 1024 * 1024  # 15 min of audio plus margin
ENGINE_FILE_LIMIT = 16 * 1024 * 1024  # transcript, sandbox tmpfs files, Mesa shader cache


def limited(args, max_file_bytes):
    """Cap the size of any file the child writes (also our nameless audio/transcript fds): a broken
    or hostile engine cannot fill the RAM-backed runtime tmpfs. Exceeding it kills the child."""
    return [PRLIMIT, f'--fsize={int(max_file_bytes)}', '--', *args]


def spawn(args, *, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL):
    return subprocess.Popen(args, stdin=stdin, stdout=stdout, stderr=stderr,
                            cwd='/', env={}, start_new_session=True)


def kill(proc):
    if proc.poll() is None:
        proc.kill()  # bubblewrap's --die-with-parent also kills the sandbox process tree
    try:
        proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        raise VoiceError(t('error.stuck')) from None


def wave_header(size):
    return struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', 36 + size, b'WAVE', b'fmt ',
                       16, 1, 1, RATE, RATE * 2, 2, 16, b'data', size)


# Loudness check before recognition: RMS of 100 ms windows (16 bit mono at RATE). Below QUIET_RMS (-50 dBFS,
# about the noise of a quiet room through a laptop microphone) the take holds no speech Whisper could use.
WINDOW_BYTES = RATE // 10 * 2
QUIET_RMS = 32768 * 10 ** (-50 / 20)


def window_rms(block):
    samples = array.array('h')
    samples.frombytes(block[:len(block) // 2 * 2])
    if sys.byteorder != 'little':
        samples.byteswap()
    return math.sqrt(math.sumprod(samples, samples) / len(samples)) if samples else 0.0


def clean_text(raw, words=None, speech=True):
    """Validated transcript. words (dictionary.Dictionary) replaces heard phrases before the command check, so a
    replacement can never turn the text into a /command for the agent. speech=False for a text that was already
    cleaned once (hand-over to an agent): only symbols are fine there, a dictionary may have written them (% or /)."""
    if len(raw) > MAX_TEXT:
        raise VoiceError(t('error.too_big'))
    try:
        text = raw.decode('utf-8', errors='strict')
    except UnicodeError:
        raise VoiceError(t('error.utf8')) from None
    text = text.replace('\r\n', '\n')
    if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') and c not in '\n\t' for c in text):
        raise VoiceError(t('error.control'))
    text = ' '.join(text.split())
    # Whisper may produce just textual non-speech annotations even without spoken words.
    if not text or (speech and not any(c.isalnum() for c in re.sub(r'\[[^\]]*\]|\([^)]*\)|<[^>]*>', '', text))):
        raise VoiceError(t('error.no_speech'))
    if words is not None:
        text = ' '.join(words.apply(text).split())
    # The first characters the agents read as a command (/ command, ! shell, # memory). A leading \ is none in the
    # sources of Aider (io.py get_input) and OpenCode (prompt.tsx); Claude Code uses \ only before Enter (new line).
    if text.startswith(('/', '!', '#')):
        text = t('prefix.dictation') + text
    if len(text.encode('utf-8')) > MAX_TEXT:  # the finished text, prefix included: the hand-over checks it again
        raise VoiceError(t('error.too_big'))
    return text


PROGRESS = re.compile(rb'whisper_print_progress_callback: progress = {1,3}([0-9]{1,3})%')


class ProgressReader:
    def __init__(self):
        self.pending = b''
        self.value = None

    def feed(self, data):
        lines = (self.pending + data).split(b'\n')
        self.pending = lines.pop()[-128:]
        for line in lines:
            match = PROGRESS.fullmatch(line)
            if match:
                value = int(match[1])
                if 0 <= value <= 100:
                    self.value = max(self.value or 0, value)
        return self.value


class Audio:
    def __init__(self, path):
        self.path = path
        self.wav = anonymous_file(path)
        self.wav.write(wave_header(0))
        self.out = None
        self.proc = None
        self.control = None
        self.diagnostics = None
        self.progress_reader = ProgressReader()
        self.segments = 0
        self.offset = 44
        self.level_end = 0
        self.hp_state = (None, 0.0)  # high-pass filter memory (last input, last output)
        self.seen_size = 44
        self.grew_at = 0.0
        self.attempt = None
        self.closed_size = 0
        self.first_data_at = None

    def start(self, target):
        assert self.proc is None and self.out is None
        if not NODE_NAME.fullmatch(target):
            raise VoiceError(t('error.bad_microphone'))
        if self.size >= MAX_AUDIO:
            raise VoiceError(t('error.max_reached', minutes=HOLD_SECONDS // 60))
        self.offset = self.wav.tell()
        self.level_end, self.hp_state = self.offset, (None, 0.0)
        self.started = time.monotonic()
        self.grew_at = self.started
        self.seen_size = self.offset
        self.first_data_at = None
        try:
            self.diagnostics = anonymous_file(self.path)
            self.proc = spawn(limited(recorder_command(self.path, target), RECORDER_FILE_LIMIT), stdin=subprocess.PIPE,
                              stdout=self.wav, stderr=self.diagnostics)
            self.control = self.proc.stdin
        except BaseException:
            self.close_process()
            raise

    @property
    def size(self):
        if self.wav.closed:
            return self.closed_size  # the preview still shows the length after the transcript closed the file
        return os.fstat(self.wav.fileno()).st_size - 44

    @property
    def size_since_start(self):
        return self.wav.tell() - self.offset

    def frames(self, max_seconds=1.0):
        """(peak dBFS, voice RMS dBFS) for every complete 25 ms frame recorded since the last call.

        pw-record writes in 4096-byte blocks (128 ms, measured), so a fixed 50 ms poll saw no new audio in
        22 of 38 ticks and the meter dropped to silence between blocks. Reading every new frame keeps the
        level continuous; the caller paces them out evenly. The RMS runs through a 100 Hz high-pass, so desk
        rumble and handling noise do not count as voice. Returns None when not recording."""
        if self.proc is None or self.wav.closed:
            return None
        start = max(self.level_end, self.offset, 44)
        end = os.fstat(self.wav.fileno()).st_size
        end -= (end - start) % FRAME_BYTES
        if end - start > max_seconds * RATE * 2:  # long backlog (GUI was busy): only the newest second
            start = end - int(max_seconds * RATE / FRAME_SAMPLES) * FRAME_BYTES
            self.hp_state = (None, 0.0)
        if end <= start:
            return []
        self.level_end = end
        samples = array.array('h', os.pread(self.wav.fileno(), end - start, start))
        x_prev, y_prev = self.hp_state
        if x_prev is None:
            x_prev = samples[0] if samples else 0  # start on the signal, so a DC offset is no first-frame jump
        result = []
        for i in range(0, len(samples), FRAME_SAMPLES):
            frame = samples[i:i + FRAME_SAMPLES]
            peak = max(abs(min(frame)), max(frame)) / 32768
            energy = 0.0
            for value in frame:
                y_prev = HIGHPASS * (y_prev + value - x_prev)
                x_prev = value
                energy += y_prev * y_prev
            rms = math.sqrt(energy / len(frame)) / 32768
            result.append((db(peak), db(rms)))
        self.hp_state = (x_prev, y_prev)
        return result

    def check_capture(self):
        size = os.fstat(self.wav.fileno()).st_size
        now = time.monotonic()
        if size > self.seen_size:
            self.seen_size, self.grew_at = size, now
            if self.first_data_at is None:
                self.first_data_at = now  # slow devices (Bluetooth) need up to seconds for the first samples
        elif size > self.offset and now - self.grew_at > STALL_SECONDS:
            raise VoiceError(t('error.stalled'))
        if self.proc.poll() is not None:
            raise VoiceError(t('error.recorder_ended'))
        if time.monotonic() - self.started >= HOLD_SECONDS:
            raise VoiceError(t('error.safety_stop', minutes=HOLD_SECONDS // 60))
        if self.size > MAX_AUDIO:
            raise VoiceError(t('error.over_limit', minutes=HOLD_SECONDS // 60))

    def stop(self):
        proc = self.proc
        try:
            self.check_capture()
            elapsed = time.monotonic() - self.started
            if elapsed < 0.25 and not self.size_since_start:
                self.close_process()  # do not start recording after an early key release
                self.wav.truncate(self.offset)
                self.wav.seek(self.offset)
                return False
            captured_for = time.monotonic() - (self.first_data_at or self.started)
            self.control.close()
            try:
                code = proc.wait(timeout=STOP_SECONDS)
            except subprocess.TimeoutExpired:
                kill(proc)  # slow shutdown under load: the samples written so far are still valid
                code = 0
                if (self.wav.tell() - self.offset) % 2:  # cut inside a sample: drop the half sample
                    self.wav.truncate(self.wav.tell() - 1)
                    self.wav.seek(0, os.SEEK_END)
            added = self.wav.tell() - self.offset
            self.diagnostics.seek(0)
            diagnostic = self.diagnostics.read(16384).lower()
            failed = any(s in diagnostic for s in (b'[e]', b'error', b'failed'))
            if not failed and added == 0 and elapsed < 0.25 and code in (1, 143):
                return False
            # pw-cat 1.6.11 sets exit status 1 on intentional termination unless drained.
            if (failed or code not in (0, 1) or added <= 0 or added % 2
                    or added / (RATE * 2) + 0.45 < captured_for):
                raise VoiceError(t('error.incomplete'))
            self.segments += 1
            return True
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise VoiceError(t('error.stop_failed')) from exc
        finally:
            self.close_process()

    def abort_segment(self):
        """Drop only the segment being recorded (device lost, recorder error); keep earlier ones."""
        self.close_process()
        self.wav.truncate(self.offset)
        self.wav.seek(self.offset)

    def transcribe(self, language, options=None, words=None):
        """words: dictionary.Dictionary, its hint goes to Whisper and its replacements onto the transcript."""
        assert self.proc is None and self.out is None
        if self.size > MAX_AUDIO or not self.size or not self.segments:
            raise VoiceError(t('error.invalid_audio'))
        self.wav.seek(44)
        loudest = 0
        for block in iter(lambda: self.wav.read(WINDOW_BYTES), b''):
            loudest = max(loudest, window_rms(block))
            if loudest >= QUIET_RMS:
                break  # loud enough: the rest does not change anything
        if not loudest:
            raise VoiceError(t('error.silent'))
        os.pwrite(self.wav.fileno(), wave_header(self.size), 0)
        options = dict(options or DEFAULT_ENGINE)
        options.pop('prompt', None)
        # Whisper tends to write a prompt out as the transcript when it hears almost nothing: no hint then.
        if words is not None and loudest >= QUIET_RMS:
            options['prompt'] = words.prompt()
        self.words = words
        self.attempt = (language, options)
        self.run_engine()

    def run_engine(self):
        language, options = self.attempt
        self.out = anonymous_file(self.path)
        self.progress_reader = ProgressReader()
        # A read-only view of the recording with its own offset: the engine can never change the audio a CPU retry
        # transcribes again.
        recording = os.open(f'/proc/self/fd/{self.wav.fileno()}', os.O_RDONLY | os.O_CLOEXEC)
        self.wav.seek(0, os.SEEK_END)  # a later take is appended at the end, never over the recording
        try:
            self.proc = spawn(limited(transcriber_command(language, options), ENGINE_FILE_LIMIT), stdin=recording,
                              stdout=self.out, stderr=subprocess.PIPE)
        finally:
            os.close(recording)
        os.set_blocking(self.proc.stderr.fileno(), False)
        self.started = time.monotonic()
        # The recording stays open until a validated transcript exists, so a failed GPU run can be
        # repeated on the CPU instead of losing the dictation.

    def progress(self):
        try:
            chunk = os.read(self.proc.stderr.fileno(), 8192)
        except BlockingIOError:
            chunk = b''
        return self.progress_reader.feed(chunk)

    def transcript(self):
        code = self.proc.poll()
        if code is None:
            if time.monotonic() - self.started >= TRANSCRIBE_SECONDS:
                raise VoiceError(t('error.timeout'))
            return None
        if code:
            language, options = self.attempt or (None, {})
            if options.get('gpu'):
                # Graphics driver or Vulkan failed (e.g. after a Mesa update): retry once on the CPU.
                self.close_process()
                self.out.close()
                self.out = None
                self.attempt = (language, {**options, 'gpu': False})
                self.run_engine()
                return None
            raise VoiceError(t('error.engine'))
        self.out.seek(0)
        text = clean_text(self.out.read(MAX_TEXT + 1), getattr(self, 'words', None))
        self.close()
        return text

    def close_process(self):
        try:
            if self.proc is not None:
                proc, self.proc = self.proc, None
                try:
                    kill(proc)
                finally:
                    if proc.stderr is not None:
                        proc.stderr.close()
        finally:
            if self.control is not None:
                self.control.close()
                self.control = None
            if self.diagnostics is not None:
                self.diagnostics.close()
                self.diagnostics = None

    def close(self):
        try:
            self.close_process()
        finally:
            if not self.wav.closed:
                self.closed_size = os.fstat(self.wav.fileno()).st_size - 44
            self.wav.close()
            if self.out is not None:
                self.out.close()


def disable_core_dumps():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # Not dumpable: with ptrace_scope=0, other programs of the same user could otherwise read
    # Whisptastic's memory and its nameless audio files via /proc/PID/fd.
    import ctypes
    if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE = 4
        raise OSError(ctypes.get_errno(), 'prctl(PR_SET_DUMPABLE) failed')


def harden_process():
    os.umask(0o077)
    disable_core_dumps()
    os.chdir('/')
