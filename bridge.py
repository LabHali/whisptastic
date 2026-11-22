"""Shared part of the external-editor adapters (claude-editor, codex-editor) and the terminal relay.

Both harnesses call $VISUAL with a draft file and read it back after the editor exits. relay.py dictates
while the conversation stays on screen, stores the finished text as a pending file and presses Ctrl+G. The
adapters append that text to the draft and never send anything themselves.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import select
import signal
import stat
import subprocess
import sys
import termios
import time

from backend import VoiceError, clean_text, runtime_dir


def drop_typeahead():
    """Discard keys typed into the harness terminal while Whisptastic ran in the background.

    The harness reads its tty again after the editor exits; a buffered Enter would submit the draft.
    """
    try:
        fd = os.open('/dev/tty', os.O_RDWR | os.O_NOCTTY | os.O_CLOEXEC)
    except OSError:
        return
    try:
        termios.tcflush(fd, termios.TCIFLUSH)
    except termios.error:
        pass
    finally:
        os.close(fd)


def dictate(parent, host):
    """Run Whisptastic for this harness; returns the cleaned text, or None if cancelled or the harness ended."""
    home = Path.home()
    env = {k: os.environ[k] for k in ('XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'XDG_ACTIVATION_TOKEN')
           if k in os.environ}
    env.update(HOME=str(home), PATH='/usr/bin', LANG='C.UTF-8')
    with subprocess.Popen([str(home / '.local/bin/whisptastic'), '--host', host], env=env, cwd='/',
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            chunks = bytearray()
            deadline = time.monotonic() + 8 * 3600  # paused dictations no longer time out in Whisptastic
            while time.monotonic() < deadline:
                ready, _, _ = select.select([parent, child.stdout], [], [], 0.25)
                if parent in ready:
                    return None
                if child.stdout not in ready:
                    continue
                block = os.read(child.stdout.fileno(), 16384)
                if not block:
                    if child.wait(timeout=2) != 0 or not chunks:
                        return None
                    reply = json.loads(chunks.decode('utf-8'))
                    if reply.get('version') != 1 or not isinstance(reply.get('text'), str):
                        raise VoiceError('Invalid reply from the dictation window.')
                    return clean_text(reply['text'].encode('utf-8')).encode('utf-8')
                chunks.extend(block)
                if len(chunks) > 128 * 1024:
                    raise VoiceError('Dictation too long.')
            return None
        finally:
            child.stdin.close()
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=1.2)
                except subprocess.TimeoutExpired:
                    child.kill()


LIMIT = 1024 * 1024  # larger drafts are left untouched


def open_in_private_folder(folder, name):
    """Open folder/name for reading and writing, only if both belong to this user and nobody else may
    read them, and the file is a plain file with a single name. The file itself must not be a symlink
    (O_NOFOLLOW); folders above it may be, other programs of the same user are trusted anyway."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    a = os.open(folder, flags)
    try:
        info = os.fstat(a)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise VoiceError('Unsafe draft folder.')
        fd = os.open(name, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=a)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                or info.st_mode & 0o077):
            os.close(fd)
            raise VoiceError('Unsafe draft file.')
        return os.fdopen(fd, 'r+b', buffering=0)
    finally:
        os.close(a)


def fill_draft(draft, produce):
    """Append produce(harness pidfd) to the harness' draft file; a blank line separates it from text that
    is already there. Nothing changes if the dictation is empty, the harness ended meanwhile or the draft
    changed under us. Keys typed into the terminal meanwhile are discarded, so nothing gets sent."""
    initial = draft.read(LIMIT + 1)
    if len(initial) > LIMIT:
        raise VoiceError('Draft too large, left unchanged.')
    parent = os.pidfd_open(os.getppid())
    try:
        text = produce(parent)
        if not text or select.select([parent], [], [], 0)[0]:
            return
        draft.seek(0)
        if draft.read(LIMIT + 1) != initial:
            raise VoiceError('Draft changed meanwhile.')
        extra = (b'\n\n' if initial and initial.strip() else b'') + text
        try:
            if draft.write(extra) != len(extra):
                raise OSError('short write')
        except OSError:
            draft.truncate(len(initial))
            raise
    finally:
        os.close(parent)
        drop_typeahead()


PENDING_DIR = 'whisptastic-pending'  # in $XDG_RUNTIME_DIR, not in the agent's TMPDIR where its tools write
RELAY_ID = re.compile(r'relay-[0-9a-f]{16}')
TAKE_SECONDS = 8  # the editor accepts a pending text only while the relay delivers it, this long after its Ctrl+G
KEEP_SECONDS = 600  # an undelivered text is offered again on the next dictation key for this long


def pending_path(relay_id, create=False):
    """Pending text of one relay in a private 0700 folder."""
    if not RELAY_ID.fullmatch(relay_id or ''):
        raise VoiceError('Invalid relay id.')
    return pending_dir(create) / relay_id


def pending_dir(create=False):
    folder = runtime_dir() / PENDING_DIR
    if create:
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
    info = os.lstat(folder)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise VoiceError('Unsafe Whisptastic folder.')
    return folder


def write_pending(path, text):
    """Atomic: a half-written file is never visible (temporary name, then rename)."""
    tmp = path.with_name(f'.{path.name}.{os.getpid()}')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(json.dumps({'version': 1, 'text': text.decode('utf-8')}, ensure_ascii=False).encode('utf-8'))
        os.rename(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def take_pending():
    """Text the relay of this agent finished, consumed exactly once and only right after the relay
    pressed Ctrl+G. None if there is none, so the editor opens the user's normal editor instead."""
    try:
        path = pending_path(os.environ.get('WHISPTASTIC_RELAY', ''))
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (OSError, VoiceError):
        return None
    try:
        info = os.fstat(fd)
        if not 0 <= time.time() - info.st_mtime <= TAKE_SECONDS:
            return None  # not requested just now: the user pressed Ctrl+G, leave it for the relay
        os.unlink(path)  # consumed or rejected: it never stays behind
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or info.st_nlink != 1):
            return None
        reply = json.loads(os.read(fd, 256 * 1024).decode('utf-8'))
        if reply.get('version') != 1 or not isinstance(reply.get('text'), str):
            return None
        return clean_text(reply['text'].encode('utf-8')).encode('utf-8') or None
    except (OSError, ValueError, AttributeError, VoiceError):
        return None
    finally:
        os.close(fd)


def give_back(text):
    """The draft could not take a pending text: store it again, already outside the delivery window, so
    the relay reports "not taken" and the next Ctrl+Alt+V offers it again. The dictation is never lost."""
    try:
        path = pending_path(os.environ.get('WHISPTASTIC_RELAY', ''), create=True)
        write_pending(path, text)
        old = time.time() - TAKE_SECONDS - 1
        os.utime(path, (old, old), follow_symlinks=False)
    except (OSError, VoiceError):
        pass


def editor_lock(relay_id):
    """Path of the lock the user's own editor holds while it is open (see user_editor)."""
    return pending_path(relay_id, create=True).with_suffix('.editor')


def take_editor_lock():
    """Exclusive lock on this relay's editor lock file, or None (no relay, or it cannot be had). Close-on-exec: only
    this process holds it, never a daemon the editor starts (emacs --daemon, a VS Code server)."""
    try:
        fd = os.open(editor_lock(os.environ.get('WHISPTASTIC_RELAY', '')),
                     os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except (OSError, VoiceError):
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.utime(fd)  # a held lock is never too old for remove_stale
        return fd
    except OSError:
        os.close(fd)
        return None


def run_holding(fd, argv):
    """Run the editor as a child and hold the lock until it exits, like git waits for its editor. Ctrl+C and
    Ctrl+\\ belong to the editor, this process only waits and passes the exit status on."""
    pid = os.fork()
    if pid == 0:
        try:
            os.execv(argv[0], argv)
        finally:
            os._exit(127)
    for sig in (signal.SIGINT, signal.SIGQUIT):
        signal.signal(sig, signal.SIG_IGN)
    while True:
        try:
            _, status = os.waitpid(pid, 0)
            break
        except ChildProcessError:
            status = 0
            break
        except InterruptedError:
            continue
    os.close(fd)
    code = os.waitstatus_to_exitcode(status)
    sys.exit(128 - code if code < 0 else code)  # killed by a signal: 128 + n, as a shell reports it


def user_editor(args, own):
    """Open the editor the user had before claude-voice/codex-voice set $VISUAL. Does not return.

    WHISPTASTIC_USER_EDITOR holds the earlier $VISUAL or $EDITOR. Like git, it is run through the shell, so
    "code --wait" works. Without one (or if it points back to Whisptastic): nano, then vi. While it is open, the
    relay's editor lock is held (see take_editor_lock), so the relay never presses Ctrl+G into it.
    """
    editor = os.environ.get('WHISPTASTIC_USER_EDITOR', '').strip()
    if editor and Path(editor.split()[0]).name not in own:
        argv = ['/bin/sh', '-c', editor + ' "$@"', editor, *args]
    else:
        argv = next(([f, '--', *args] for f in ('/usr/bin/nano', '/usr/bin/vi') if os.access(f, os.X_OK)), None)
        if argv is None:
            raise FileNotFoundError('no editor')
    lock = take_editor_lock()
    if lock is None:
        os.execv(argv[0], argv)
    run_holding(lock, argv)
