# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Error sound of the dictation window: three KDE Ocean sounds, shipped unchanged in sounds/ (CC-BY-SA-4.0, see
THIRD_PARTY.md and LICENSES/). The setting "error_sound" picks one of them or none; the file path is only ever
built from this fixed table, never from the settings text. pw-play reads nothing but that bundled file."""
import os
from pathlib import Path
import subprocess

from gi.repository import GLib

FOLDER = Path(__file__).with_name('sounds')
FILES = {'bell': 'bell-window-system.oga', 'error': 'dialog-error.oga', 'serious': 'dialog-error-serious.oga'}
CHOICES = ('off', 'bell', 'error', 'serious')  # order of the drop-down in the settings
DEFAULT = 'serious'
PLAYER = '/usr/bin/pw-play'


def choice(settings):
    """The configured sound, the default for anything that is not one of CHOICES."""
    value = settings.get('error_sound')
    return value if isinstance(value, str) and value in CHOICES else DEFAULT


def path(name):
    """Bundled file of a choice, None for 'off' and anything unknown."""
    file = FILES.get(name) if isinstance(name, str) else None
    return FOLDER / file if file else None


class Player:
    """Plays one sound at a time in the background; a missing pw-play or file stays silent."""

    def __init__(self):
        self.child = None

    def play(self, name):
        file = path(name)
        if file is None or self.child is not None or not os.access(PLAYER, os.X_OK) or not file.is_file():
            return False
        env = {k: os.environ[k] for k in ('XDG_RUNTIME_DIR', 'PIPEWIRE_RUNTIME_DIR') if k in os.environ}
        try:
            child = subprocess.Popen([PLAYER, str(file)], env=env, cwd='/', stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return False
        self.child = child
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, child.pid, self.ended)  # reaped by GLib, never waited for
        return True

    def ended(self, _pid, _status):
        self.child = None
