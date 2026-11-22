"""Shared part of the external-editor adapters (claude-editor, codex-editor).

Both harnesses call $VISUAL with a draft file and read it back after the editor exits. The adapters
start Whisptastic, append the dictated text to that draft and never send anything themselves.
"""
import json
import os
from pathlib import Path
import select
import stat
import subprocess
import termios
import time

from backend import VoiceError, clean_text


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
                        raise VoiceError('Ungültige Antwort des Diktathelfers.')
                    return clean_text(reply['text'].encode('utf-8')).encode('utf-8')
                chunks.extend(block)
                if len(chunks) > 128 * 1024:
                    raise VoiceError('Diktat zu lang.')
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
            raise VoiceError('Unsicherer Ordner für den Entwurf.')
        fd = os.open(name, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=a)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                or info.st_mode & 0o077):
            os.close(fd)
            raise VoiceError('Unsichere Entwurfsdatei.')
        return os.fdopen(fd, 'r+b', buffering=0)
    finally:
        os.close(a)


def fill_draft(draft, produce):
    """Append produce(harness pidfd) to the harness' draft file; a blank line separates it from text that
    is already there. Nothing changes if the dictation is empty, the harness ended meanwhile or the draft
    changed under us. Keys typed into the terminal meanwhile are discarded, so nothing gets sent."""
    initial = draft.read(LIMIT + 1)
    if len(initial) > LIMIT:
        raise VoiceError('Entwurf zu groß, unverändert gelassen.')
    parent = os.pidfd_open(os.getppid())
    try:
        text = produce(parent)
        if not text or select.select([parent], [], [], 0)[0]:
            return
        draft.seek(0)
        if draft.read(LIMIT + 1) != initial:
            raise VoiceError('Entwurf hat sich geändert.')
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
