# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared part of the external-editor adapters (claude-editor, codex-editor, draft-editor) and the terminal relay.

Every harness in AGENTS calls $VISUAL with a draft file and reads it back after the editor exits. relay.py
dictates while the conversation stays on screen, stores the finished text as a pending file and presses the
harness' own editor key. The adapters append that text to the draft and never send anything themselves.
"""
from enum import Enum
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import select
import signal
import stat
import subprocess
import sys
import termios
import time

from backend import MAX_TEXT, VoiceError, clean_text, runtime_dir


class Agent:
    """A terminal harness that takes dictations through its external editor ($VISUAL).

    host: the name Whisptastic shows. key: the bytes that open the external editor, pressed by the relay.
    alone: the agent counts as busy while it has child processes. For keys that do harm in a program the agent
    runs in its terminal (Ctrl+X Ctrl+E runs the line in bash); not for agents with helpers that never end.
    draft: the name of the draft file the harness hands to $VISUAL, None where an own adapter checks it
    (claude-editor, codex-editor). Harnesses with a draft pattern write it into $TMPDIR, which agent-voice
    points at a private folder named FOLDER_PREFIX + name in $XDG_RUNTIME_DIR (see draft-editor).
    question: a question the harness asks in its own input line, matched against the last line it printed. The
    editor key opens that answer there, so the agent counts as busy until the question is answered.
    """

    def __init__(self, host, key, draft=None, alone=False, question=None):
        self.host, self.key, self.draft, self.alone = host, key, draft and re.compile(draft), alone
        self.question = question and re.compile(question)


AGENTS = {
    'claude': Agent('Claude Code', b'\x07'),  # Ctrl+G, measured with Claude Code 2.1.328 (legacy and kitty mode)
    'codex': Agent('Codex', b'\x07'),  # Ctrl+G, measured with codex-cli 0.165.0
    # Ctrl+Alt+G, a binding opencode-voice adds next to the default Ctrl+X E (OPENCODE_CLI_CONFIG_CONTENT). One key,
    # so it never types a letter when a dialog has the focus. Source: OpenCode v2, packages/tui/src/editor.ts
    # writes os.tmpdir()/<Date.now()>.md. Measured with OpenCode 2.4.0.
    'opencode': Agent('OpenCode', b'\x1b\x07', r'[0-9]{13}\.md'),
    # Ctrl+X Ctrl+E, Aider's own binding (aider/io.py), also in its yes/no questions (confirm_ask). aider/editor.py
    # writes tempfile.mkstemp(suffix='.md'). Measured with aider 0.86.2.
    'aider': Agent('Aider', b'\x18\x05', r'tmp[a-z0-9_]{8}\.md', alone=True, question=r'\(Y\)es/\(N\)o'),
    # Ctrl+G opens $VISUAL/$EDITOR (editing.OpenEditor, splitEditorCommand) with Go os.CreateTemp("", "jetski-prompt-*.txt")
    # in $TMPDIR. Inspected in agy 1.5.30 (live hand-over unverified without login).
    'agy': Agent('Antigravity', b'\x07', r'jetski-prompt-[0-9]+\.txt'),
    # Ctrl+G (app.editor.external) opens $VISUAL/$EDITOR (split on spaces) with $TMPDIR/pi-editor-XXXXXX/prompt.md
    # (Node mkdtempSync, 0700 subdir). Measured with pi 1.8.0.
    'pi': Agent('Pi', b'\x07', r'pi-editor-[A-Za-z0-9._-]{6}/prompt\.md'),
}
FOLDER_PREFIX = 'whisptastic-'
OWN_EDITORS = frozenset({'claude-editor', 'codex-editor', 'draft-editor'})  # never the user's editor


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


class TextEnum(str, Enum):
    """String-valued enum compatible with Python 3.8+."""

    def __str__(self):
        return self.value


class RelayState(TextEnum):
    """Handover states sent from relay.py to voice.py --relay on stdin."""
    DELIVERING = 'delivering'
    WAITING = 'waiting'
    LATE = 'late'
    NOT_TAKEN = 'not_taken'
    FAILED = 'failed'
    DONE = 'done'
    AGAIN = 'again'  # a last dictation is on offer (key R)


class WaitReason(TextEnum):
    """Why a pending dictation waits before the relay presses the editor key."""
    BUSY = 'busy'
    EDITOR = 'editor'


RELAY_STATES = tuple(state.value for state in RelayState)
RELAY_REASONS = tuple(reason.value for reason in WaitReason)
ALERT_STATES = frozenset({RelayState.NOT_TAKEN, RelayState.FAILED})


class Dictation:
    """The Whisptastic window of one relay dictation (voice.py --host AGENT --relay).

    The window writes the finished text as one line and stays open; the relay then reports the handover with state
    lines on the window's stdin (see voice.RelayInput). Writes never block: the pipe is non-blocking and every line is
    far below PIPE_BUF, so it arrives whole or not at all. A window that does not take a line counts as gone.
    The window runs in its own session, so Ctrl+Z in the terminal (killpg) never stops it.
    """
    KILL_AFTER = 1.2  # s after close() before a window that ignores SIGTERM is killed (by poll)
    AGAIN = object()  # the window's reply when the user asked for the last dictation again (no text in it)

    def __init__(self):
        self.child = None
        self.fd = None  # write end of the window's stdin, None once closed
        self.kill_at = None
        self.closed = False  # close() came first (Ctrl+Z while the window was still starting)

    def start(self, host, relay=True):
        home = Path.home()
        env = {k: os.environ[k] for k in ('XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'XDG_ACTIVATION_TOKEN')
               if k in os.environ}
        env.update(HOME=str(home), PATH='/usr/bin', LANG='C.UTF-8')
        argv = [str(home / '.local/bin/whisptastic'), '--host', host, *(['--relay'] if relay else [])]
        self.child = subprocess.Popen(argv, env=env, cwd='/', stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, start_new_session=True)
        self.fd = self.child.stdin.fileno()
        os.set_blocking(self.fd, False)
        if self.closed:
            self.close()

    def read_text(self, parent):
        """The cleaned text, AGAIN if the window asked for the last text once more, or None if the dictation was
        cancelled or the harness (pidfd parent) ended."""
        out = self.child.stdout
        try:
            chunks = bytearray()
            deadline = time.monotonic() + 8 * 3600  # paused dictations no longer time out in Whisptastic
            while time.monotonic() < deadline:
                ready, _, _ = select.select([parent, out], [], [], 0.25)
                if parent in ready:
                    return None
                if out not in ready:
                    continue
                block = os.read(out.fileno(), 16384)
                if block:
                    chunks.extend(block)
                    end = chunks.find(b'\n')
                    if end >= 0:
                        return self.parse(chunks[:end])
                    if len(chunks) > MAX_REPLY:
                        raise VoiceError('Dictation too long.')
                    continue
                # EOF without a line end: a window that writes its reply when it closes (no layer shell)
                if self.child.wait(timeout=2) != 0 or not chunks:
                    return None
                return self.parse(chunks)
            return None
        finally:
            out.close()

    @staticmethod
    def parse(raw):
        reply = json.loads(bytes(raw).decode('utf-8'))
        if isinstance(reply, dict) and 'again' in reply:  # exactly {"version": 1, "again": true}, nothing else
            if reply.get('version') == 1 and set(reply) == {'version', 'again'} and reply['again'] is True:
                return Dictation.AGAIN
            raise VoiceError('Invalid reply from the dictation window.')
        if not isinstance(reply, dict) or reply.get('version') != 1 or not isinstance(reply.get('text'), str):
            raise VoiceError('Invalid reply from the dictation window.')
        return clean_text(reply['text'].encode('utf-8'), speech=False).encode('utf-8')

    def send(self, state, reason=None):
        """Tell the window a handover state; False if it cannot take it (closed, gone, not reading)."""
        if self.fd is None:
            return False
        line = json.dumps({'state': state, **({'reason': reason} if reason else {})}).encode('ascii') + b'\n'
        try:
            if os.write(self.fd, line) == len(line):
                return True
        except OSError:  # BrokenPipeError: gone; BlockingIOError: it does not read
            pass
        self.drop_input()
        return False

    def drop_input(self):
        """EOF for the window: it closes itself."""
        if self.fd is not None:
            self.fd = None
            try:
                self.child.stdin.close()
            except OSError:
                pass

    def poll(self):
        """True while the window runs. Reaps it without waiting; kills it once close() gave it KILL_AFTER."""
        if self.child is None:
            return False
        if self.child.poll() is not None:
            self.drop_input()
            return False
        if self.kill_at is not None and time.monotonic() >= self.kill_at:
            self.child.kill()
            self.kill_at = None
        return True

    def close(self):
        """End the window now, without waiting: EOF and SIGTERM, SIGKILL later through poll()."""
        self.closed = True
        self.drop_input()
        if self.child is not None and self.child.poll() is None:
            self.child.terminate()
            if self.kill_at is None:
                self.kill_at = time.monotonic() + self.KILL_AFTER


LIMIT = 1024 * 1024  # larger drafts are left untouched


def open_in_private_folder(folder, name, private_file=True):
    """Open folder/name for reading and writing, only if folder (and any subdirectory in name) belong to this user and
    nobody else may read them, and the file is a plain file with a single name. Neither the file nor any subdirectory
    inside folder may be a symlink (O_NOFOLLOW); folders above folder may be, other programs of the same user are
    trusted anyway.

    private_file=False: the file may have been created with the user's umask (OpenCode, Aider, Pi do not set a
    mode). Nobody else can reach it through the private folder; it is made 0600 before anything is read."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    parts = Path(name).parts
    if not parts or any(p in ('', '.', '..') or '/' in p for p in parts):
        raise VoiceError('Unsafe draft path.')
    a = os.open(folder, flags)
    try:
        for subdir in parts[:-1]:
            info = os.fstat(a)
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise VoiceError('Unsafe draft folder.')
            nxt = os.open(subdir, flags, dir_fd=a)
            os.close(a)
            a = nxt
        info = os.fstat(a)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise VoiceError('Unsafe draft folder.')
        fd = os.open(parts[-1], os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=a)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                or (private_file and info.st_mode & 0o077)):
            os.close(fd)
            raise VoiceError('Unsafe draft file.')
        if info.st_mode & 0o077:
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                os.close(fd)
                raise
        return os.fdopen(fd, 'r+b', buffering=0)
    finally:
        os.close(a)


def fill_draft(draft, produce):
    """Append produce(harness pidfd) to the harness' draft file; a blank line separates it from text that
    is already there. Nothing changes if the dictation is empty, the harness ended meanwhile or the draft
    changed under us. Keys typed into the terminal meanwhile are discarded, so nothing gets sent.
    True if the text was written."""
    initial = draft.read(LIMIT + 1)
    if len(initial) > LIMIT:
        raise VoiceError('Draft too large, left unchanged.')
    parent = os.pidfd_open(os.getppid())
    try:
        text = produce(parent)
        if not text or select.select([parent], [], [], 0)[0]:
            return False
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
        return True
    finally:
        os.close(parent)
        drop_typeahead()


# A reply carries at most MAX_TEXT bytes of text. JSON (ensure_ascii=False) escapes " and \ to two bytes each; control
# characters would take six, but clean_text never lets one through, so a valid reply is never longer than this. The text limit itself is checked after decoding (clean_text).
MAX_REPLY = 2 * MAX_TEXT + 1024
PENDING_DIR = 'whisptastic-pending'  # in $XDG_RUNTIME_DIR, not in the agent's TMPDIR where its tools write
RELAY_ID = re.compile(r'relay-[0-9a-f]{16}')
TAKE_SECONDS = 8  # the editor accepts a pending text only while the relay delivers it, this long after its Ctrl+G
TAKING = '.taking'  # suffix of a text an editor took and is writing into the draft right now
KEEP_SECONDS = 600  # an undelivered text is offered again on the next dictation key for this long
# The dictation window reports a handover that takes this long, first neutrally, then as not taken (with its sound).
# Measured over 10 runs per agent: the editor took the text within 0.30 s (Claude Code, first run) and
# 0.07 s otherwise (Codex, OpenCode, Aider). Both stay below TAKE_SECONDS: a late take still closes the window.
LATE_SECONDS = 2
FAIL_SECONDS = 6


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
    # random part: a leftover of a crashed write under a reused PID must not block the next one
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.{secrets.token_hex(4)}')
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


def taking_path(path):
    return path.with_name(path.name + TAKING)


def take_pending():
    """Text the relay of this agent finished, consumed exactly once and only right after the relay
    pressed Ctrl+G. None if there is none, so the editor opens the user's normal editor instead.
    The text stays claimed (TAKING) until the editor calls taken() or give_back(): the relay reports the
    hand-over done only then, never while the draft is still unwritten."""
    try:
        path = pending_path(os.environ.get('WHISPTASTIC_RELAY', ''))
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (OSError, VoiceError):
        return None
    claim = taking_path(path)
    try:
        info = os.fstat(fd)
        if not 0 <= time.time() - info.st_mtime <= TAKE_SECONDS:
            os.close(fd)
            return None  # not requested just now: the user pressed Ctrl+G, leave it for the relay
        # held until this editor process ends: while it writes the draft, the relay never takes the text back
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.rename(path, claim)  # exactly once: a second editor finds nothing
        now = os.stat(claim, follow_symlinks=False)
    except OSError:
        os.close(fd)
        return None
    if (now.st_dev, now.st_ino) != (info.st_dev, info.st_ino):  # replaced between open and rename: not ours
        try:
            os.rename(claim, path)
        except OSError:
            pass
        os.close(fd)
        return None
    try:
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or info.st_nlink != 1):
            raise ValueError
        reply = json.loads(os.read(fd, MAX_REPLY + 1).decode('utf-8'))
        if reply.get('version') != 1 or not isinstance(reply.get('text'), str):
            raise ValueError
        text = clean_text(reply['text'].encode('utf-8'), speech=False).encode('utf-8')
        if not text:
            raise ValueError
        _claims.append(fd)  # closed (lock released) by taken(), give_back() or the end of this process
        return text
    except (OSError, ValueError, AttributeError, VoiceError):
        _unlink(claim)  # rejected: it never stays behind
        os.close(fd)
        return None


_claims = []


def _release():
    while _claims:
        os.close(_claims.pop())


def taken():
    """The editor wrote the taken text into the draft: the hand-over is done."""
    try:
        _unlink(taking_path(pending_path(os.environ.get('WHISPTASTIC_RELAY', ''))))
    except (OSError, VoiceError):
        pass
    _release()


def _unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def give_back(text):
    """The draft could not take a pending text: store it again, already outside the delivery window, so
    the relay reports "not taken" and the next Ctrl+Alt+V offers it again. The dictation is never lost."""
    try:
        path = pending_path(os.environ.get('WHISPTASTIC_RELAY', ''), create=True)
        write_pending(path, text)
        old = time.time() - TAKE_SECONDS - 1
        os.utime(path, (old, old), follow_symlinks=False)
        _unlink(taking_path(path))
    except (OSError, VoiceError):
        pass
    _release()  # a claim left behind (the write failed) goes back to the relay at its deadline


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


def user_editor(args, own=OWN_EDITORS):
    """Open the editor the user had before a Whisptastic launcher set $VISUAL. Does not return.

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
