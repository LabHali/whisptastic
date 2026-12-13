#!/usr/bin/python3 -EsB
# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Terminal relay for claude-voice, codex-voice and agent-voice: the dictation key works in every terminal.

The agent runs on a private pseudo terminal. Every byte passes through unchanged in both directions, except
the dictation keys: Ctrl+Alt+V and the extra key from the settings (Meta+Space unless changed, see
hotkey.py). They open Whisptastic while the conversation stays on screen, in classic and
fullscreen mode alike, in any terminal or multiplexer. When the text is ready, the relay stores it as a
private pending file and presses the agent's own external-editor key (bridge.AGENTS). The editor
(claude-editor, codex-editor, draft-editor) appends the text to the draft. The relay never types text and never
presses Enter. While the agent does not read keys one by one (its terminal is in line mode, Aider while it
answers), the key would only be echoed and wait in the line: the text waits instead.

Usage: relay.py --agent NAME -- PROGRAM [ARGS...]   (NAME from bridge.AGENTS, e.g. claude)
       relay.py HOST -- PROGRAM [ARGS...]           (before 1.11.0: HOST is the name shown, the key is Ctrl+G)
"""
from enum import StrEnum
import errno
import fcntl
import os
import queue
import re
import secrets
import select
import signal
import subprocess
import sys
import termios
import threading
import time
import tty

from backend import VoiceError, disable_core_dumps
import hotkey
import keytest
from bridge import (AGENTS, ALERT_STATES, FAIL_SECONDS, KEEP_SECONDS, LATE_SECONDS, RELAY_ID, TAKE_SECONDS, TAKING,
                    Dictation, RelayState, WaitReason, editor_lock, pending_dir, pending_path, taking_path,
                    write_pending)
from i18n import t

CTRL_G = AGENTS['claude'].key  # editor key of launchers that still pass a host name instead of --agent
ESCAPE_WAIT = 0.03  # a lone ESC at the end of a read waits this long for the rest of a key sequence
PASTE_START, PASTE_END = b'\x1b[200~', b'\x1b[201~'
CSI = re.compile(rb'\x1b\[([0-9:;]*)([\x40-\x7e])')
PRIVATE_MODE = re.compile(rb'\x1b\[\?([0-9;]*)([hl])')
# Escape sequences in the agent's output: OSC (title, links), CSI (colours, cursor) and two byte ones.
ESCAPES = re.compile(rb'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[ -~]')
SHOWN_TAIL = 4096  # bytes of the agent's output kept to read its last line
# Enter in legacy, kitty (13 and keypad 57414, any modifiers and events) and modifyOtherKeys form, and keypad
# Enter in application mode. Removed from the input while a dictation runs, outside of bracketed pastes.
ENTER = re.compile(rb'\r|\n|\x1b\[(?:13|57414)(?::[0-9]*)*(?:;[0-9:]*)*u|\x1b\[27;[0-9]+;13~|\x1bOM')
# Desktop notification for a handover state when no dictation window can show it any more (closed with ×, crashed).
NOTICES = {(RelayState.WAITING, WaitReason.EDITOR): 'relay.editor_open',
           (RelayState.WAITING, WaitReason.BUSY): 'relay.agent_busy',
           (RelayState.NOT_TAKEN, None): 'relay.not_taken',
           (RelayState.FAILED, None): 'relay.failed'}


def csi_key(params, final, key):
    """'press', 'other' (repeat or release, also swallowed) or None if the CSI sequence is not a dictation key."""
    fields = params.split(b';')
    if final == b'~' and len(fields) == 3 and fields[0] == b'27':
        codes, mods, event = [fields[2]], fields[1], b''
    elif final == b'u' and len(fields) >= 2:
        keys = fields[0].split(b':')  # key : shifted key : base layout key (non-Latin layouts)
        # The base layout key only stands in for a key outside ASCII (Cyrillic, Greek). A Latin layout with moved
        # letters (QWERTZ, AZERTY) reports its own letter in keys[0], and that one counts.
        # length first: Python refuses int() of more than 4300 digits, and no key code has more than 7
        wide = len(keys) > 2 and keys[2] and keys[0].isdigit() and len(keys[0]) <= 7 and int(keys[0]) > 127
        codes = [keys[2]] if wide else [keys[0]]
        mods, _, event = fields[1].partition(b':')
    else:
        return None
    try:
        bits = (int(mods) - 1) & ~(64 | 128)  # caps lock and num lock do not matter
        if not any((int(c), bits) in key.csi for c in codes):
            return None
    except ValueError:
        return None
    return 'press' if event in (b'', b'1') else 'other'


def escape_press(params, final):
    """A plain Esc press in kitty (27u) or modifyOtherKeys (27;1;27~) form; repeat, release and Ctrl/Alt+Esc are not."""
    fields = params.split(b';')
    if final == b'u':
        code = fields[0].split(b':')[0]
        mods, _, event = (fields[1] if len(fields) > 1 else b'').partition(b':')
    elif final == b'~' and len(fields) == 3 and fields[0] == b'27':
        code, mods, event = fields[2], fields[1], b''
    else:
        return False
    try:
        return code == b'27' and (int(mods or b'1') - 1) & ~(64 | 128) == 0 and event in (b'', b'1')
    except ValueError:
        return False


class KeyFilter:
    """Splits terminal input into bytes for the agent and presses of a dictation key (hotkey.Key).

    Key sequences may arrive split over several reads, so an incomplete escape sequence or the beginning of a
    legacy key (Konsole's Super prefix C-x @ s) is held back until it is complete or ESCAPE_WAIT passed.
    Inside a bracketed paste nothing is interpreted.
    """

    def __init__(self, key=None):
        self.key = key or hotkey.Key((hotkey.FIXED,))
        self.held = b''
        self.held_since = 0.0
        self.paste = False
        self.paste_allowed = True  # the relay follows the agent's bracketed paste mode (?2004h/l)
        self.block_enter = False  # while Whisptastic is open: Enter must not send the agent's draft
        self.escapes = 0  # plain Esc presses passed to the agent, counted for the relay (Relay.escaped)

    def deadline(self):
        """When held bytes have to go out, or None."""
        return self.held_since + ESCAPE_WAIT if self.held and not self.paste else None

    def feed(self, data):
        """Returns (bytes for the agent, number of key presses)."""
        before = self.held
        out, presses = self._feed(self.held + data)
        if not self.held:
            self.held_since = 0.0
        elif not (before and self.held == before + data):  # not just the same sequence growing
            self.held_since = time.monotonic()  # a new incomplete sequence gets its own full wait
        return out, presses

    def typed(self, out, chunk):
        """Bytes outside a paste: without Enter while block_enter is set."""
        if not self.block_enter:
            out += chunk
            return
        for n, part in enumerate(ENTER.split(chunk)):
            if n:
                self.taken(out)
            out += part

    @staticmethod
    def taken(out):
        """Bytes were taken out right here. A bare ESC or an Alt+key (ESC and one byte) right before them goes too:
        next to the following bytes it would form a key nobody pressed (ESC O + "M" is keypad Enter, ESC [ + "13u"
        is Enter), and a bare ESC on its own interrupts Claude."""
        while (cut := out.rfind(b'\x1b', max(len(out) - 2, 0))) >= 0:
            del out[cut:]

    def next_special(self, data, i):
        """Index of the next ESC or first byte of a legacy key from i on, or -1."""
        found = [n for n in (data.find(bytes([b]), i) for b in self.key.starts | {0x1b}) if n >= 0]
        return min(found) if found else -1

    def _feed(self, data):
        self.held = b''
        out = bytearray()
        presses = 0
        i = 0
        while i < len(data):
            if self.paste:
                end = data.find(PASTE_END, i)
                if end < 0:
                    # keep a possible partial end marker for the next read
                    keep = next((k for k in range(min(len(PASTE_END) - 1, len(data) - i), 0, -1)
                                 if PASTE_END.startswith(data[len(data) - k:])), 0)
                    out += data[i:len(data) - keep]
                    self.held = data[len(data) - keep:]
                    return bytes(out), presses
                out += data[i:end + len(PASTE_END)]
                i = end + len(PASTE_END)
                self.paste = False
                continue
            esc = self.next_special(data, i)
            if esc < 0:
                self.typed(out, data[i:])
                break
            self.typed(out, data[i:esc])
            rest = data[esc:]
            if rest.startswith(PASTE_START) and self.paste_allowed:
                out += PASTE_START
                i = esc + len(PASTE_START)
                self.paste = True
                continue
            length = self.key.full(rest)
            if length and not (rest[0] == 0x1b and esc > 0 and data[esc - 1] == 0x1b):
                presses += 1
                self.taken(out)
                i = esc + length
                continue
            if self.key.partial(rest) or rest in (b'\x1b', b'\x1bO'):  # ESC O: keypad Enter may follow
                self.held = rest  # wait for the rest or for ESCAPE_WAIT
                break
            if rest[0] != 0x1b:
                self.typed(out, rest[:1])  # a byte a legacy key starts with, here on its own (Ctrl+X)
                i = esc + 1
                continue
            if rest[1:2] == b'\x1b':
                out += b'\x1b'  # ESC pressed twice: the second one may start a sequence
                self.escapes += 1
                i = esc + 1
                continue
            if self.block_enter and (rest[1:2] in (b'\r', b'\n') or rest.startswith(b'\x1bOM')):
                i = esc + (3 if rest[1:2] == b'O' else 2)  # Alt+Enter, keypad Enter: dropped whole, no bare ESC
                self.taken(out)
                continue
            if rest[1:2] != b'[':
                out += rest[:2]  # Alt+key or another escape, passes through
                i = esc + 2
                continue
            match = CSI.match(rest)
            if match is None:
                if re.fullmatch(rb'\x1b\[[0-9:;]*', rest) and len(rest) < 64:
                    self.held = rest  # CSI not complete yet
                    break
                out += rest[:2]
                i = esc + 2
                continue
            kind = csi_key(match.group(1), match.group(2), self.key)
            if kind is None:
                if not (self.block_enter and ENTER.fullmatch(match.group(0))):
                    out += match.group(0)
                    self.escapes += escape_press(match.group(1), match.group(2))
                else:
                    self.taken(out)
            elif kind == 'press':
                presses += 1
                self.taken(out)
            i = esc + match.end()
        return bytes(out), presses

    def flush(self):
        """Held bytes after ESCAPE_WAIT: they were not our key."""
        held, self.held, self.held_since = self.held, b'', 0.0
        self.escapes += held == b'\x1b'
        return held


def notify(text):
    """Desktop notification; the terminal belongs to the agent, nothing is written there. Runs on its own
    thread, so a hanging D-Bus never freezes the terminal."""
    threading.Thread(target=_notify, args=(text,), daemon=True).start()


def _notify(text):
    try:
        subprocess.run(['/usr/bin/notify-send', '--app-name=Whisptastic', 'Whisptastic', text], env={
            k: os.environ[k] for k in ('DBUS_SESSION_BUS_ADDRESS', 'XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'DISPLAY')
            if k in os.environ}, cwd='/', stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def locked(path):
    """Someone holds the flock on path (an open editor)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def remove_stale():
    """Pending texts of relays that were killed (SIGKILL) and are older than KEEP_SECONDS."""
    try:
        for entry in os.scandir(pending_dir()):
            name = entry.name
            temp = name.startswith('.') and RELAY_ID.fullmatch(name[1:].split('.', 1)[0])  # crash in write_pending
            lock = name.endswith('.editor') and RELAY_ID.fullmatch(name[:-len('.editor')])
            claim = name.endswith(TAKING) and RELAY_ID.fullmatch(name[:-len(TAKING)])  # editor died while writing
            age = time.time() - entry.stat(follow_symlinks=False).st_mtime
            if (RELAY_ID.fullmatch(name) or temp or lock or claim) and not 0 <= age <= KEEP_SECONDS:
                if lock and locked(entry.path):
                    continue  # an editor is open right now
                os.unlink(entry.path)
    except (OSError, VoiceError):
        pass


def children(pids):
    """Child processes of the given processes (Linux /proc, all threads)."""
    found = []
    for pid in pids if isinstance(pids, list) else [pids]:
        try:
            tasks = os.listdir(f'/proc/{pid}/task')
        except OSError:
            continue
        for task in tasks:
            try:
                with open(f'/proc/{pid}/task/{task}/children', encoding='ascii') as f:
                    found += [int(n) for n in f.read().split()]
            except (OSError, ValueError):
                continue
    return found


def window_size(fd):
    try:
        return fcntl.ioctl(fd, termios.TIOCGWINSZ, b'\0' * 8)
    except OSError:
        return None


def spawn(argv, attrs, size, close):
    """Start argv on a new pseudo terminal. Returns (pid of the session keeper, master fd).

    Like a shell, a small keeper process leads the new session and runs the agent in its own foreground
    process group. Without it the agent's group would be orphaned and the kernel would drop the agent's
    own SIGTSTP (Ctrl+Z). The keeper mirrors the agent's state: it stops when the agent stops, so the relay
    can hand the terminal back to the user's shell, and exits with the agent's exit status.
    """
    master, slave = os.openpty()
    try:
        termios.tcsetattr(slave, termios.TCSANOW, attrs)  # same erase key, flow control etc. as outside
        if size:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, size)
    except (OSError, termios.error):
        pass
    pid = os.fork()
    if pid == 0:
        code = 127
        try:
            signal.set_wakeup_fd(-1)
            for fd in (master, *close):
                os.close(fd)
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
            for fd in (0, 1, 2):
                os.dup2(slave, fd)
            if slave > 2:
                os.close(slave)
            code = keep_session(argv)
        except BaseException:
            pass
        os._exit(code)
    os.close(slave)
    return pid, master


AGENT_SIGNALS = (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP, signal.SIGTTIN, signal.SIGTTOU, signal.SIGPIPE,
                 signal.SIGXFSZ, signal.SIGCHLD, signal.SIGWINCH, signal.SIGHUP, signal.SIGTERM, signal.SIGCONT,
                 signal.SIGUSR1, signal.SIGUSR2, signal.SIGALRM)
ENDING = (signal.SIGTERM, signal.SIGQUIT, signal.SIGUSR1, signal.SIGUSR2, signal.SIGALRM)


def foreground(group):
    old = signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    try:
        os.tcsetpgrp(0, group)
    except OSError:
        pass
    signal.signal(signal.SIGTTOU, old)


def keep_session(argv):
    """Session keeper (runs in the forked child): start the agent, follow it, return its exit status."""
    for sig in AGENT_SIGNALS:
        signal.signal(sig, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, [])
    agent = os.fork()
    if agent == 0:
        try:
            os.setpgid(0, 0)
            foreground(os.getpgrp())
            os.execv(argv[0], argv)
        except BaseException:
            pass
        os._exit(127)
    try:
        os.setpgid(agent, agent)  # both sides, like a shell: no race with the exec
    except OSError:
        pass
    foreground(agent)

    def forward(sig, _frame):
        try:
            os.killpg(agent, sig)
        except OSError:
            pass
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, forward)
    for sig in (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP, signal.SIGTTIN, signal.SIGTTOU):
        signal.signal(sig, signal.SIG_IGN)
    while True:
        try:
            _, status = os.waitpid(agent, os.WUNTRACED)
        except InterruptedError:
            continue
        except ChildProcessError:
            return 1
        if os.WIFSTOPPED(status):
            os.kill(os.getpid(), signal.SIGSTOP)  # the relay sees this and suspends; its SIGCONT wakes us
            foreground(agent)
            try:
                os.killpg(agent, signal.SIGCONT)
            except OSError:
                pass
            continue
        return os.WEXITSTATUS(status) if os.WIFEXITED(status) else 128 + os.WTERMSIG(status)


class RelayPhase(StrEnum):
    """High-level lifecycle of one dictation/handover in Relay."""
    IDLE = 'idle'
    DICTATING = 'dictating'
    WAITING = 'waiting'
    DELIVERING = 'delivering'
    LATE = 'late'
    NOT_TAKEN = 'not_taken'
    ALERT = 'alert'


# Phases in which Enter must not submit the agent's draft, a second dictation key is ignored,
# or the main select() loop must poll timers/files.
ENTER_BLOCKED_PHASES = frozenset({RelayPhase.DICTATING, RelayPhase.DELIVERING, RelayPhase.LATE, RelayPhase.NOT_TAKEN})
BUSY_PHASES = frozenset({RelayPhase.DICTATING, RelayPhase.WAITING, RelayPhase.DELIVERING,
                         RelayPhase.LATE, RelayPhase.NOT_TAKEN})
POLL_PHASES = frozenset({RelayPhase.WAITING, RelayPhase.DELIVERING, RelayPhase.LATE, RelayPhase.NOT_TAKEN})


class Relay:
    def __init__(self, host, argv, editor_key=CTRL_G, alone=False, question=None):
        self.host = host
        self.editor_key = editor_key
        self.alone = alone  # busy while the agent has child processes (bridge.Agent.alone)
        self.question = question  # busy while the agent's last line asks this (bridge.Agent.question)
        self.shown = b''  # the end of the agent's output, for question
        self.argv = argv
        self.relay_id = 'relay-' + secrets.token_hex(8)
        self.watcher = hotkey.Watcher()
        self.keys = KeyFilter(self.watcher.key)
        self.protocol = keytest.ProtocolWatch()
        self.keys.paste_allowed = False  # until the agent turns bracketed paste on
        self.modes_tail = b''
        self.to_agent = bytearray()
        self.results = queue.Queue()
        self.dictating = False
        self.offered_again = False
        self.delivery = None  # (pending path, deadline, start) while the agent's editor should take a text
        self.reported = None  # the last delay reported for this delivery: None, 'late' or 'not_taken'
        self.window = None  # the dictation window (bridge.Dictation) that shows the handover, owned by the main loop
        self.dictation = None  # the window the dictation thread works with until its result arrives
        self.last_text = None  # the last dictation, kept for "again" in memory only: never written, logged or sent
        self.closing = []  # closed windows, reaped without waiting
        self.waiting = None  # pending path held back while the user's own editor is open or the agent is busy
        self.waiting_until = 0.0
        self.waiting_reason = None  # 'editor' or 'busy', as last shown in the window
        self.alert = False  # the window shows a red error (not taken, failed): the next plain Esc closes it
        self.attrs = None
        self.master = None  # the agent's pseudo terminal, once started
        self.status = None

    @property
    def phase(self):
        """Current lifecycle phase derived from the relay's active dictation/delivery state."""
        if self.dictating:
            return RelayPhase.DICTATING
        if self.delivery is not None:
            if self.reported == RelayState.NOT_TAKEN:
                return RelayPhase.NOT_TAKEN
            if self.reported == RelayState.LATE:
                return RelayPhase.LATE
            return RelayPhase.DELIVERING
        if self.waiting is not None:
            return RelayPhase.WAITING
        if self.alert:
            return RelayPhase.ALERT
        return RelayPhase.IDLE

    def _sync_enter_block(self):
        self.keys.block_enter = self.phase in ENTER_BLOCKED_PHASES

    # terminal state of the user's terminal
    def raw(self):
        try:
            tty.setraw(0, termios.TCSANOW)
        except termios.error:
            pass

    def restore(self):
        if self.attrs is not None:
            try:
                termios.tcsetattr(0, termios.TCSADRAIN, self.attrs)
            except termios.error:
                pass

    def run(self):
        self.attrs = termios.tcgetattr(0)
        prev_relay = os.environ.get('WHISPTASTIC_RELAY')
        os.environ['WHISPTASTIC_RELAY'] = self.relay_id
        try:
            remove_stale()
            wake_r, wake_w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
            self.wake_w = wake_w
            signal.set_wakeup_fd(wake_w, warn_on_full_buffer=False)
            self.signals = []
            for sig in (signal.SIGCHLD, signal.SIGWINCH, signal.SIGHUP, signal.SIGCONT, signal.SIGTSTP) + ENDING:
                signal.signal(sig, lambda s, _f: self.signals.append(s))
            signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is a byte for the agent; kill -INT is ignored
            self.pid, self.master = spawn(self.argv, self.attrs, window_size(0), (wake_r, wake_w))
            disable_core_dumps()  # after spawn so the agent keeps its own dumpable/core settings
            os.set_blocking(self.master, False)
            try:
                self.raw()
                self.loop(wake_r)
            finally:
                self.restore()
                self.drop_pending()
                self.close_window()
                if self.dictation is not None:
                    self.dictation.close()
        finally:
            if prev_relay is None:
                os.environ.pop('WHISPTASTIC_RELAY', None)
            else:
                os.environ['WHISPTASTIC_RELAY'] = prev_relay
        return self.status

    def loop(self, wake_r):
        alive = True
        user = [0]  # the user's terminal; dropped after EOF or an error, so select does not spin
        while self.status is None:
            due = self.keys.deadline()
            busy = self.phase in POLL_PHASES or bool(self.closing)
            timeout = max(0.0, due - time.monotonic()) if due else (0.25 if busy else None)
            want_write = [self.master] if self.to_agent else []
            try:
                readable, writable, _ = select.select(user + [self.master, wake_r], want_write, [], timeout)
            except InterruptedError:
                readable, writable = [], []
            if wake_r in readable:
                try:
                    while os.read(wake_r, 512):
                        pass
                except BlockingIOError:
                    pass
            if 0 in readable:
                try:
                    data = os.read(0, 65536)
                except OSError:
                    data = b''
                if not data:
                    user = []
                    self.to_agent += self.keys.flush()
                else:
                    self.check_protocol(data)
                    self.keys.key = self.watcher.check()  # a key changed in the settings applies at once
                    out, presses = self.keys.feed(data)
                    self.to_agent += out
                    if presses:
                        self.pressed()
            due = self.keys.deadline()
            if due and time.monotonic() >= due:
                self.to_agent += self.keys.flush()
            if self.keys.escapes:
                self.keys.escapes = 0
                self.escaped()
            if self.master in readable:
                alive = self.from_agent()
            if writable and self.to_agent:
                try:
                    n = os.write(self.master, self.to_agent)
                    del self.to_agent[:n]
                except BlockingIOError:
                    pass
                except OSError:
                    self.to_agent.clear()
            self.handle_signals()
            self.tend_windows()
            self.handle_results()
            self.check_delivery()
            if not alive and self.status is None:
                self.reap(block=True)
        self.drain()
        if self.status > 128:
            # killed by a signal: it could not switch its terminal modes back. Same reset a shell would need.
            try:
                os.write(1, b'\x1b[<u\x1b[?2004l\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l\x1b[?1004l\x1b[?1049l\x1b[?25h')
            except OSError:
                pass

    def drain(self):
        """Last output of the agent (its goodbye, terminal resets) after it exited."""
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            if not select.select([self.master], [], [], 0.05)[0] or not self.from_agent():
                return

    def from_agent(self):
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return True
        except OSError as exc:
            if exc.errno == errno.EIO:  # all programs on the pseudo terminal are gone
                return False
            raise
        if not data:
            return False
        self.protocol.agent_output(data)
        self.follow_paste_mode(data)
        if self.question:
            self.shown = (self.shown + data)[-SHOWN_TAIL:]
        view = memoryview(data)
        while view:
            try:
                n = os.write(1, view)
            except BlockingIOError:
                select.select([], [1], [])
                continue
            except OSError:
                break  # the user's terminal is gone; SIGHUP follows
            view = view[n:]
        return True

    def follow_paste_mode(self, data):
        """A paste start marker only counts while the agent has bracketed paste on. Otherwise a pasted text that
        contains ESC [200~ would put the filter in paste mode for good: no dictation key, no Enter filter."""
        seen = self.modes_tail + data
        for match in PRIVATE_MODE.finditer(seen):
            if match.end() > len(self.modes_tail) and b'2004' in match.group(1).split(b';'):
                self.keys.paste_allowed = match.group(2) == b'h'
                if not self.keys.paste_allowed:
                    self.keys.paste = False
        self.modes_tail = keytest.tail(seen)

    def check_protocol(self, data):
        """One notification per terminal that cannot send the extra key: it would type a space instead."""
        if self.protocol.terminal_input(data) != 'unsupported':
            return
        extra = hotkey.configured()
        if extra and keytest.needs_protocol(extra) and not keytest.already_told(keytest.fingerprint()):
            notify(t('relay.no_protocol', key=keytest.label(extra), fixed=keytest.label(hotkey.FIXED)))

    def handle_signals(self):
        while self.signals:
            sig = self.signals.pop(0)
            if sig == signal.SIGCHLD:
                self.reap(block=False)
                self.tend_windows()
            elif sig == signal.SIGWINCH:
                size = window_size(0)
                if size:
                    try:
                        fcntl.ioctl(self.master, termios.TIOCSWINSZ, size)  # the kernel tells the agent
                    except OSError:
                        pass
            elif sig == signal.SIGHUP:
                self.send(sig)
            elif sig in ENDING:
                self.send(signal.SIGTERM)  # end the agent cleanly, the relay restores the terminal afterwards
            elif sig == signal.SIGTSTP:  # kill -TSTP from outside: stop the agent, the keeper reports it
                try:
                    os.killpg(os.tcgetpgrp(self.master), signal.SIGTSTP)
                except OSError:
                    pass
            elif sig == signal.SIGCONT:
                pass  # handled where the relay stopped itself, see suspend()

    def send(self, sig):
        """To the session keeper, which passes SIGHUP and SIGTERM on to the agent."""
        try:
            os.kill(self.pid, sig)
        except OSError:
            pass

    def reap(self, block):
        while True:
            try:
                pid, status = os.waitpid(self.pid, (0 if block else os.WNOHANG) | os.WUNTRACED)
            except ChildProcessError:
                if self.status is None:
                    self.status = 1
                return
            if pid == 0:
                return
            if os.WIFSTOPPED(status):
                self.suspend()
                if block:
                    continue
                return
            self.status = os.WEXITSTATUS(status) if os.WIFEXITED(status) else 128 + os.WTERMSIG(status)
            return

    def suspend(self):
        """The agent stopped itself (Ctrl+Z): give the terminal back to the shell, resume on fg. The dictation window
        runs in its own session and would stay on screen: it closes, a text not yet taken is offered again."""
        self.close_window()
        if self.dictation is not None:
            self.dictation.close()
        while select.select([self.master], [], [], 0)[0] and self.from_agent():
            pass  # the agent's last output (leave alt screen, key modes) before the shell prompt
        self.restore()
        old = signal.signal(signal.SIGTSTP, signal.SIG_DFL)
        try:
            os.killpg(os.getpgrp(), signal.SIGTSTP)  # stops the launcher and this relay; fg continues both
        except OSError:
            os.kill(os.getpid(), signal.SIGSTOP)
        signal.signal(signal.SIGTSTP, old)
        self.attrs = termios.tcgetattr(0)
        self.raw()
        size = window_size(0)
        if size:
            try:
                fcntl.ioctl(self.master, termios.TIOCSWINSZ, size)
            except OSError:
                pass
        self.send(signal.SIGCONT)

    # dictation
    def pressed(self):
        if self.phase in BUSY_PHASES:
            return  # one dictation at a time; Whisptastic itself allows only one window as well
        try:
            path = pending_path(self.relay_id, create=True)
            fresh = False
            if os.path.lexists(path):
                fresh = 0 <= time.time() - os.lstat(path).st_mtime <= KEEP_SECONDS
                if not fresh:
                    os.unlink(path)  # too old to offer again
        except (OSError, VoiceError):
            notify(t('relay.failed'))
            return
        if fresh and not self.offered_again:
            self.offered_again = True
            self.deliver(path)  # the last text was not taken: offer it again instead of a new dictation
            return
        self.offered_again = False
        self.close_window()  # the error of the last dictation, the new one gets its own window
        self.dictating = True
        self._sync_enter_block()
        self.dictation = Dictation()
        threading.Thread(target=self.dictate, args=(self.dictation,), daemon=True).start()

    def dictate(self, window):
        """Dictation thread: start the window, wait for its text. The window goes back to the main loop with the result."""
        text = error = None
        try:
            agent = os.pidfd_open(self.pid)
            try:
                window.start(self.host)
                if self.last_text is not None:
                    window.send(RelayState.AGAIN)  # the window offers the last dictation once more (key R)
                text = window.read_text(agent)
            finally:
                os.close(agent)
        except Exception:  # noqa: BLE001 - any failure must end the dictation, or the key stays dead
            error = True
        self.results.put((text, error, window))
        try:
            os.write(self.wake_w, b'.')
        except OSError:
            pass

    def handle_results(self):
        while True:
            try:
                text, error, window = self.results.get_nowait()
            except queue.Empty:
                return
            self.dictating = False
            self.dictation = None
            self._sync_enter_block()
            if window.child is not None and window.poll():  # not one that Ctrl+Z closed meanwhile
                self.window = window
            elif window.child is not None:
                self.closing.append(window)
            if error:
                self.report(RelayState.FAILED)
                continue
            if text is Dictation.AGAIN:
                text = self.last_text
                if text is None:
                    self.report(RelayState.FAILED)  # offered by a window that ran before: nothing is left to hand over
                    continue
            if not text or self.status is not None:
                self.close_window()
                continue
            self.last_text = text
            try:
                path = pending_path(self.relay_id, create=True)
                write_pending(path, text)
            except (OSError, VoiceError):
                self.report(RelayState.FAILED)
                continue
            self.deliver(path)

    def report(self, state, reason=None):
        """Show a handover state in the dictation window; a desktop notification if no window can show it."""
        if self.window is not None:
            if self.window.send(state, reason):
                self.alert = state in ALERT_STATES
                return
            self.close_window()  # gone or not reading
        key = NOTICES.get((state, reason))
        if key:
            notify(t(key, keys=keytest.dictation_keys()))

    def close_window(self):
        self.alert = False
        if self.window is not None:
            self.window.close()
            self.closing.append(self.window)
            self.window = None

    def tend_windows(self):
        """Reap ended windows without waiting, kill closed ones that outlive their grace time."""
        if self.window is not None and not self.window.poll():
            self.window, self.alert = None, False  # ended by itself (error timeout, Ctrl+Z): no error shown any more
        self.closing = [window for window in self.closing if window.poll()]

    def editor_open(self):
        """The user's own editor (opened with the editor key, see bridge.take_editor_lock) is still running."""
        try:
            return locked(editor_lock(self.relay_id))
        except (OSError, VoiceError):
            return False

    def agent_busy(self):
        """The editor key would not reach the agent's prompt: its terminal is in line mode (nobody reads keys one
        by one, the key would be echoed and wait in the line, Aider while it answers), it asks a question
        (Agent.question) or it runs a program (Agent.alone)."""
        if self.master is None:
            return False
        try:
            if termios.tcgetattr(self.master)[3] & termios.ICANON:
                return True
        except termios.error:
            return False
        if self.question and self.question.search(self.last_line()):
            return True  # a yes/no question of the agent: the editor key would put the text into the answer
        return self.alone and bool(children(children(self.pid)))  # keeper -> agent -> a program it runs

    def last_line(self):
        """The line the agent printed last, without escape sequences (redraws of the same line included)."""
        return ESCAPES.sub(b'', self.shown.rsplit(b'\n', 1)[-1]).decode('utf-8', 'replace')

    def blocked(self):
        """Why the editor key must not be pressed now: 'editor' (the user's own editor is open, the key would go
        into it, help in nano), 'busy' (see agent_busy) or None."""
        if self.editor_open():
            return WaitReason.EDITOR
        return WaitReason.BUSY if self.agent_busy() else None

    def escaped(self):
        """A plain Esc went to the agent, where it also closes an open dialog. While the window shows a red error it
        closes the window as well; nothing is inserted, the text stays for the next dictation key. Esc never reaches
        the window itself: its keyboard went back to the terminal with the handover."""
        if self.alert:
            self.close_window()

    def deliver(self, path):
        reason = self.blocked()
        if reason:
            if self.waiting is None:
                self.waiting_until = time.monotonic() + KEEP_SECONDS  # an editor that never lets go of the lock
            if reason != self.waiting_reason:
                self.waiting_reason = reason
                self.report(RelayState.WAITING, reason)
            self.waiting = path
            self._sync_enter_block()
            return
        self.waiting = None
        self.waiting_reason = None
        try:
            os.utime(path, follow_symlinks=False)  # opens the short window in which the editor accepts it
        except OSError:
            self.report(RelayState.FAILED)  # the text is gone (removed meanwhile): say so instead of waiting forever
            return
        self.to_agent += self.editor_key
        now = time.monotonic()
        self.delivery = (path, now + TAKE_SECONDS, now)
        self.reported = None
        self._sync_enter_block()
        self.report(RelayState.DELIVERING)

    def check_delivery(self):
        reason = self.blocked() if self.waiting else None
        if self.waiting and not reason:
            self.deliver(self.waiting)
        elif self.waiting:
            if reason != self.waiting_reason:  # the user's editor closed, Aider still answers (or the other way)
                self.waiting_reason = reason
                self.report(RelayState.WAITING, reason)
            path_waiting = self.waiting
            expired = time.monotonic() > self.waiting_until
            if expired:
                self.waiting = None
                self.waiting_reason = None
            try:  # young while it waits (no other relay's cleanup takes it), and outside the take window
                old = time.time() - TAKE_SECONDS - 1
                os.utime(path_waiting, (old, old), follow_symlinks=False)
            except OSError:
                pass
            if expired:
                self.report(RelayState.NOT_TAKEN)  # the next dictation key offers it again
        if not self.delivery:
            return
        path, deadline, start = self.delivery
        now = time.monotonic()
        claim = taking_path(path)  # an editor took it and still writes the draft (bridge.take_pending)
        if not os.path.lexists(path) and not os.path.lexists(claim):
            self.delivery = None
            self._sync_enter_block()
            self.report(RelayState.DONE)
        elif now > deadline and not os.path.lexists(path) and locked(claim):
            pass  # an editor still writes it (slow machine): done or given back once it lets go, never twice
        elif now > deadline:
            self.delivery = None
            self._sync_enter_block()
            try:  # an editor that took it but never confirmed (it died): the text comes back, it is never lost
                if not os.path.lexists(path):
                    os.rename(claim, path)
            except OSError:
                pass
            try:  # close the window: from now on only the next Ctrl+Alt+V offers it, never the user's own editor key
                old = time.time() - TAKE_SECONDS - 1
                os.utime(path, (old, old), follow_symlinks=False)
            except OSError:
                pass
            if self.reported != RelayState.NOT_TAKEN:
                self.report(RelayState.NOT_TAKEN)
        elif now - start >= FAIL_SECONDS and self.reported != RelayState.NOT_TAKEN:
            self.reported = RelayState.NOT_TAKEN
            self.report(RelayState.NOT_TAKEN)  # a late take until the deadline still closes the window
        elif now - start >= LATE_SECONDS and self.reported is None:
            self.reported = RelayState.LATE
            self.report(RelayState.LATE)

    def drop_pending(self):
        self.last_text = None  # the relay ends or the session is over: the last dictation goes with it
        for path in (lambda: pending_path(self.relay_id), lambda: taking_path(pending_path(self.relay_id)),
                     lambda: editor_lock(self.relay_id)):
            try:
                os.unlink(path())
            except (OSError, VoiceError):
                pass


def main(argv):
    agent = AGENTS.get(argv[2]) if len(argv) > 2 and argv[1] == '--agent' else None
    first = 3 if agent else 2
    if (len(argv) < first + 2 or argv[first] != '--' or not argv[first + 1].startswith('/')
            or (argv[1] == '--agent' and agent is None)):
        print('Usage: relay.py --agent NAME -- /path/to/program [ARGS...]', file=sys.stderr)
        return 2
    host, key, alone, question = (agent.host, agent.key, agent.alone, agent.question) if agent else (
        argv[1], CTRL_G, False, None)
    program = argv[first + 1:]
    if not (os.isatty(0) and os.isatty(1)):
        os.execv(program[0], program)  # no terminal (pipe, script): nothing to relay, no dictation key
    try:
        status = Relay(host, program, key, alone, question).run()
    except (OSError, termios.error) as exc:
        print(f'whisptastic relay: {exc}', file=sys.stderr)
        return 1
    return status if status is not None else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
