# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""The dictation key: one name per user, how terminals encode it, and which names are safe.

Ctrl+Alt+V always opens Whisptastic. settings.json "dictation_key" adds one more key, Meta+Space when the setting
is missing, none when it is "". A name is written like the keys of Pi and OMP: modifiers in the order ctrl,
shift, alt, super, then a letter, a digit or "space" ("super+space", "ctrl+shift+d").

Terminals send a key in up to three forms, and the relay matches all of them:
- kitty keyboard protocol and xterm formatOtherKeys: CSI code ; mods u
- xterm modifyOtherKeys: CSI 27 ; mods ; code ~
- legacy bytes: Ctrl+letter is a control byte, Alt puts ESC in front, and Konsole puts the Emacs prefix
  C-x @ s in front of a key held with Super (measured with Konsole 26.08: Meta+Space is 18 40 73 20).
mods = 1 + shift 1, alt 2, ctrl 4, super 8.
"""
import os
from pathlib import Path
import re
import subprocess

import i18n

SETTINGS = Path.home() / '.config/whisptastic/settings.json'
FIXED = 'ctrl+alt+v'
DEFAULT = 'super+space'
MODIFIERS = ('ctrl', 'shift', 'alt', 'super')  # Pi's order
BITS = {'shift': 1, 'alt': 2, 'ctrl': 4, 'super': 8}
NAME = re.compile(r'(?:(?:ctrl|shift|alt|super)\+)*(?:[a-z0-9]|space)')
ESC = b'\x1b'
SUPER_PREFIX = b'\x18@s'

# Keys a terminal user needs for themselves, or that the relay uses itself (Ctrl+G hands the text over). Ctrl+X starts
# Konsole's Super prefix and the Ctrl+X chords of Claude Code.
# Also in harness.mjs, a test keeps both lists the same.
BLOCKED = frozenset({
    'ctrl+c', 'ctrl+d', 'ctrl+z', 'ctrl+s', 'ctrl+q', 'ctrl+g', 'ctrl+x',
    # in legacy bytes the same as Tab, Enter, Backspace: the relay would take every Tab or Enter
    'ctrl+i', 'ctrl+j', 'ctrl+m', 'ctrl+h',
})


# Legacy bytes of Tab, Enter and Backspace: with Alt in front they are Alt+Tab, Alt+Enter (a new line in Claude
# Code) and Alt+Backspace, keys people type all the time.
ALT_COLLIDES = frozenset({'ctrl+i', 'ctrl+j', 'ctrl+m', 'ctrl+h'})


def reserved(mods, key):
    """The key is one the terminal or the relay needs, or one whose legacy bytes are the same as such a key: legacy
    terminals drop Shift from Ctrl+Shift+letter (Ctrl+Shift+D sends Ctrl+D, an EOF), and Ctrl+Alt+M is ESC CR.
    Also in harness.mjs."""
    if name_of(mods, key) in BLOCKED or name_of(mods - {'shift'}, key) in BLOCKED | {FIXED}:
        return True
    # Alt puts ESC in front: ESC + Ctrl+C is also Esc and then Ctrl+C in one read (SSH, tmux)
    return 'alt' in mods and name_of(mods - {'alt', 'shift'}, key) in BLOCKED | ALT_COLLIDES


def parse(name):
    """(modifiers, key) for a valid key name, else None."""
    if not isinstance(name, str) or len(name) > 40 or not NAME.fullmatch(name):
        return None
    *mods, key = name.split('+')
    if len(set(mods)) != len(mods) or sorted(mods, key=MODIFIERS.index) != mods:
        return None
    return frozenset(mods), key


def name_of(mods, key):
    return '+'.join([m for m in MODIFIERS if m in mods] + [key])


def problem(name):
    """Why a name cannot be the extra dictation key (an i18n key), or None."""
    parsed = parse(name)
    if parsed is None:
        return 'key.invalid'
    mods, key = parsed
    if not mods & {'ctrl', 'alt', 'super'}:
        return 'key.needs_modifier'
    if name == FIXED:
        return 'key.is_fixed'
    if reserved(mods, key):
        return 'key.reserved'
    return None


def code(key):
    return 32 if key == 'space' else ord(key)


def legacy(mods, key):
    """Legacy bytes for the key, or None when legacy terminals cannot tell it apart from other input."""
    if 'super' in mods:
        rest = legacy(mods - {'super'}, key) if mods - {'super'} else (b' ' if key == 'space' else key.encode())
        return SUPER_PREFIX + rest if rest else None
    if 'shift' in mods:
        return None  # legacy Ctrl+Shift+D is Ctrl+D, Alt+Shift+d an upper-case letter that typing also gives
    if 'ctrl' in mods:
        if key == 'space':
            base = b'\x00'
        elif key.isalpha():
            base = bytes([ord(key) & 0x1f])
        else:
            return None  # Ctrl+digit has no common legacy form
    elif key == 'space':
        base = b' '
    else:
        base = key.encode()
    if 'alt' in mods:
        # ESC + a printable byte is also Esc followed by that key in one read (over SSH, in tmux).
        return ESC + base if base < b' ' else None
    return base if base < b' ' or 'ctrl' in mods else None


class Key:
    """Everything the relay compares: legacy byte strings and (code, mods) of CSI forms."""

    def __init__(self, names):
        self.names = tuple(names)
        self.legacy = []
        self.csi = set()
        for name in self.names:
            mods, key = parse(name)
            self.csi.add((code(key), sum(BITS[m] for m in mods)))
            seq = legacy(mods, key)
            if seq:
                self.legacy.append(seq)
        self.legacy.sort(key=len, reverse=True)
        self.starts = frozenset(seq[0] for seq in self.legacy)

    def full(self, data):
        """Length of the legacy sequence data starts with, or 0."""
        return next((len(seq) for seq in self.legacy if data.startswith(seq)), 0)

    def partial(self, data):
        """data is a proper beginning of a legacy sequence: wait for the rest."""
        return any(len(data) < len(seq) and seq.startswith(data) for seq in self.legacy)


def configured(settings=None):
    """The extra key from settings.json: its name, or None for none."""
    if settings is None:
        settings = read_settings()
    value = settings.get('dictation_key', DEFAULT)
    if value == '':
        return None
    return value if problem(value) is None else DEFAULT


def read_settings():
    return i18n.read_settings(SETTINGS)


def keys(settings=None):
    extra = configured(settings)
    return Key((FIXED,) + ((extra,) if extra else ()))


class Watcher:
    """Re-reads the key when settings.json changes, so a new key applies to running sessions."""

    def __init__(self):
        self.stamp = None
        self.key = keys()
        self.check()

    def check(self):
        try:
            st = os.stat(SETTINGS)
            stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            stamp = None
        if stamp != self.stamp:
            self.stamp = stamp
            self.key = keys()
        return self.key


def label(name):
    """'super+space' -> 'Meta+Space' as people write it on the keyboard."""
    parsed = parse(name)
    if parsed is None:
        return name
    mods, key = parsed
    words = {'ctrl': 'Ctrl', 'shift': 'Shift', 'alt': 'Alt', 'super': 'Meta'}
    return '+'.join([words[m] for m in MODIFIERS if m in mods] + ['Space' if key == 'space' else key.upper()])


# Desktop shortcuts that take the key before any terminal sees it.
QT_MODS = {'shift': 0x02000000, 'ctrl': 0x04000000, 'alt': 0x08000000, 'super': 0x10000000}
GNOME_SCHEMAS = ('org.gnome.desktop.wm.keybindings', 'org.gnome.shell.keybindings', 'org.gnome.mutter.keybindings',
                 'org.gnome.settings-daemon.plugins.media-keys')
GNOME_MODS = {'control': 'ctrl', 'primary': 'ctrl', 'ctrl': 'ctrl', 'shift': 'shift', 'alt': 'alt',
              'mod1': 'alt', 'super': 'super', 'meta': 'super', 'mod4': 'super'}


def run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=2, stdin=subprocess.DEVNULL,
                              env={'PATH': '/usr/bin:/bin', **{k: v for k, v in os.environ.items()
                                   if k in ('DBUS_SESSION_BUS_ADDRESS', 'XDG_RUNTIME_DIR', 'HOME')}}).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def kde_owner(mods, key):
    qt = sum(QT_MODS[m] for m in mods) + (0x20 if key == 'space' else ord(key.upper()))
    out = run(['gdbus', 'call', '--session', '-d', 'org.kde.kglobalaccel', '-o', '/kglobalaccel', '-m',
               'org.kde.KGlobalAccel.globalShortcutsByKey', f'([{qt}],)', '(0,)'])
    match = re.search(r"\('[^']*', '([^']*)', '[^']*', '([^']*)'", out)
    return match and (match[2] or match[1])


def gnome_accels(value):
    """'<Super>space' and the like from a gsettings value like ['<Super>space', 'XF86Keyboard']."""
    for accel in re.findall(r"'([^']*)'", value):
        mods = frozenset(GNOME_MODS.get(m.lower(), '?') for m in re.findall(r'<([^>]+)>', accel))
        key = re.sub(r'<[^>]+>', '', accel).lower()
        yield mods, key


def gnome_owner(mods, key):
    for schema in GNOME_SCHEMAS:
        for line in run(['gsettings', 'list-recursively', schema]).splitlines():
            parts = line.split(' ', 2)
            if len(parts) == 3 and any(m == mods and k == key for m, k in gnome_accels(parts[2])):
                return parts[1]
    return None


def desktop_owner(name):
    """Name of the desktop action that already uses the key, or None (also when nothing can be asked)."""
    parsed = parse(name)
    if parsed is None:
        return None
    mods, key = parsed
    # Only the running desktop counts: gsettings also answers on KDE, with GNOME defaults nobody uses there.
    desktop = os.environ.get('XDG_CURRENT_DESKTOP', '').upper().split(':')
    if 'KDE' in desktop:
        return printable(kde_owner(mods, key))
    if 'GNOME' in desktop or 'UNITY' in desktop:
        return printable(gnome_owner(mods, key))
    return None


def printable(name):
    """A name from the desktop as safe terminal text: no control or format characters (escape sequences, bidi
    overrides), at most 80 characters. None if nothing is left."""
    if not isinstance(name, str):
        return None
    name = ''.join(c for c in name if c.isprintable())[:80].strip()
    return name or None
