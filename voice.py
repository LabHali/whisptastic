# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whisptastic: Wayland dictation. A bound harness receives a draft via a private pipe."""
import argparse
import cairo
import math
from collections import deque, namedtuple
import json
import os
from pathlib import Path
import select
import signal
import stat
import sys
import time

from bridge import AGENTS, KEEP_SECONDS, RELAY_REASONS, RELAY_STATES, RelayState, TextEnum, WaitReason
from i18n import t
import dictionary
import i18n
import keytest
import sound
from backend import (Audio, HOLD_SECONDS, RATE, VoiceError, audio_inventory, engine_options, harden_process,
                     lock_runtime, microphone_choices, resolve_microphone, runtime_dir)

os.environ['GDK_BACKEND'] = 'wayland'
os.environ['GTK_IM_MODULE'] = 'simple'
# The launcher preloads gtk4-layer-shell (it must be loaded before libwayland). Only then the floating
# layer is used; the variable is dropped at once so no child process ever inherits it.
LAYER_LIBS = tuple(f'{folder}/libgtk4-layer-shell.so.0' for folder in ('/usr/lib64', '/usr/lib/x86_64-linux-gnu', '/usr/lib'))
LAYER_PRELOADED = any(entry in LAYER_LIBS for entry in os.environ.pop('LD_PRELOAD', '').split(':'))
import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Pango', '1.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gdk, GdkPixbuf, GLib, GLibUnix, GObject, Gtk, Pango

add_unix_signal = getattr(GLibUnix, 'signal_add', GLib.unix_signal_add)

LayerShell = None
if LAYER_PRELOADED:
    try:
        gi.require_version('Gtk4LayerShell', '1.0')
        from gi.repository import Gtk4LayerShell as LayerShell
    except (ValueError, ImportError):
        LayerShell = None

# Wayland app id = desktop file name, so KDE shows the Whisptastic icon and groups windows correctly.
APP_ID = 'whisptastic'
APP_NAME = 'Whisptastic'
GLib.set_prgname(APP_ID)
GLib.set_application_name(APP_NAME)
Gtk.Window.set_default_icon_name(APP_ID)
MARK = Path(__file__).with_name('whisptastic-mark.svg')
MARK_SIZE = (40, 22)  # the mark's viewBox is 232.3 x 129.5

CLIPBOARD_SECONDS = 45
ENTER = (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
MODIFIERS = (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK |
             Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.SHIFT_MASK)
RESET = (Gdk.KEY_BackSpace,)
ACTIVATION_GRACE = 0.4  # s after the window first gets focus in which keys are ignored
RIGHT_CTRL_HOLD_MS = 250  # < 250 ms is a tap (hands-free toggle), >= 250 ms is hold-to-talk
RIGHT_CTRL_HOLD_SECONDS = RIGHT_CTRL_HOLD_MS / 1000.0
RESET_CONFIRM_SECONDS = 30  # from this much audio on, Backspace must be pressed twice
RESET_CONFIRM_WINDOW = 2.5  # s to press Backspace the second time
LIMIT_WARNING = 60  # s before the total limit a warning appears
# tap: Space starts, Space stops and transcribes. pause: Space toggles recording, only Enter
# transcribes. hold: push-to-talk.
MODES = {'pause': 'mode.pause', 'tap': 'mode.tap', 'hold': 'mode.hold'}  # i18n keys
DEFAULT_MODE = 'pause'
SPACE_HINT = {'tap': 'hint.tap', 'pause': 'hint.pause', 'hold': 'hint.hold'}  # i18n keys
VIEWS = ('studio', 'pill')  # shown as Standard / Mini; settings.json "start_view" picks one, P toggles
PLACEMENTS = ('top', 'center', 'bottom', 'last')  # settings.json "placement"; last = where it was dragged to
DEFAULT_PLACEMENT = 'last'  # the behaviour before the setting existed
DRAG_THRESHOLD = 4  # px; less is a click with a shaky hand and moves nothing
LAYER_BOTTOM = 28  # px between the floating layer and the bottom screen edge
LAYER_EDGE = 8  # px the layer keeps from the left and right screen edges
PLACE_RETRY_MS = 16  # first placement retries about once per frame ...
PLACE_TRIES = 30  # ... for at most ~0.5 s, then the layer shows anyway
DEFAULT_POSITION = 0.5  # horizontal centre of the layer as a share of the monitor width
# Opacity until placed. Not 0: KWin reports the monitor (wl_surface.enter) only once a surface shows something,
# and without a monitor Whisptastic cannot place itself; with several screens it then stayed bottom left.
# 1 % is not visible; placing took 0.4-0.5 s from start in the live test. If no monitor is known after PLACE_TRIES,
# the layer shows where it is, and the next enter-monitor event places it.
HIDDEN_OPACITY = 0.01
WAVE_BARS = 128  # 25 ms per point: the last ~3 s of speech
WAVE_FRAME = 0.02  # s between redraws (~50 fps cap)
WAVE_NOISE = -55.0  # dBFS start guess; typical USB condenser mics: about -50 (low gain) to -38 (high gain)
NOISE_WINDOW = 120  # 3 s of 25 ms frames; quietest 10 % = room noise, loudest 10 % = full height
WAVE_GATE = 4.0  # dB above the tracked noise that still shows as flat
MUTED_DB = -72.0  # a muted mic delivers about -84 dBFS; a real room is near -50
MUTED_TICKS = 80  # 2 s of 25 ms frames
WAVE_MIN_SPAN = 14.0  # dB from flat to full height at least, so noise never fills the meter
WAVE_CURVE = 0.7  # < 1 lifts quiet syllables so soft speech moves the wave visibly
# 5-token palette (rgb 0..1) mirroring voice.css (--bg, --surface, --ink, --accent, --signal).
# Zero gradients: waveform, live dot, and settings level bars draw solely from these 5 tokens.
PALETTE = {
    'dark': {
        'bg': (0.067, 0.075, 0.090),
        'surface': (0.106, 0.122, 0.149),
        'ink': (0.933, 0.945, 0.965),
        'accent': (0.176, 0.643, 0.973),
        'signal': (0.898, 0.282, 0.365),
    },
    'light': {
        'bg': (0.973, 0.976, 0.984),
        'surface': (0.922, 0.937, 0.957),
        'ink': (0.078, 0.094, 0.125),
        'accent': (0.039, 0.400, 0.761),
        'signal': (0.784, 0.157, 0.243),
    },
}
# Live dot colours per theme, mapped strictly onto the 5-token palette.
DOT = {
    mode: {
        'rec': p['signal'],
        'accent': p['accent'],
        'ok': p['accent'],
        'idle': p['ink'],
        'warn': p['signal'],
    }
    for mode, p in PALETTE.items()
}
class WindowState(TextEnum):
    """Lifecycle states of VoiceWindow."""
    PAUSE = 'pause'
    RECORD = 'record'
    TRANSCRIBE = 'transcribe'
    HANDED = 'handed'
    PREVIEW = 'preview'
    ERROR = 'error'
    CLOSED = 'closed'


class DotMode(TextEnum):
    """Visual modes of the live indicator dot."""
    IDLE = 'idle'
    PAUSED = 'paused'
    CONNECTING = 'connecting'
    LIVE = 'live'
    PROCESSING = 'processing'
    DONE = 'done'
    FAILED = 'failed'
    ALERT = 'alert'


WINDOW_TRANSITIONS = {
    WindowState.PAUSE: frozenset({
        WindowState.PAUSE, WindowState.RECORD, WindowState.TRANSCRIBE,
        WindowState.HANDED, WindowState.ERROR, WindowState.CLOSED,
    }),
    WindowState.RECORD: frozenset({WindowState.PAUSE, WindowState.ERROR, WindowState.CLOSED}),
    WindowState.TRANSCRIBE: frozenset({
        WindowState.PAUSE, WindowState.HANDED, WindowState.PREVIEW,
        WindowState.ERROR, WindowState.CLOSED,
    }),
    WindowState.HANDED: frozenset({WindowState.HANDED, WindowState.ERROR, WindowState.CLOSED}),
    WindowState.PREVIEW: frozenset({WindowState.ERROR, WindowState.CLOSED}),
    WindowState.ERROR: frozenset({WindowState.PAUSE, WindowState.ERROR, WindowState.CLOSED}),
    WindowState.CLOSED: frozenset({WindowState.CLOSED}),
}
CLOSE_CONFIRM_STATES = frozenset({WindowState.RECORD, WindowState.PAUSE, WindowState.TRANSCRIBE})
RESET_BLOCKED_STATES = frozenset({WindowState.PREVIEW, WindowState.CLOSED, WindowState.HANDED})
RECORD_OR_PAUSE = frozenset({WindowState.RECORD, WindowState.PAUSE})
KEY_IGNORED_STATES = frozenset({WindowState.TRANSCRIBE, WindowState.ERROR, WindowState.CLOSED})

DOT_COLOUR = {
    DotMode.IDLE: 'idle', DotMode.PAUSED: 'idle', DotMode.CONNECTING: 'rec', DotMode.LIVE: 'rec',
    DotMode.PROCESSING: 'accent', DotMode.DONE: 'ok', DotMode.FAILED: 'warn', DotMode.ALERT: 'rec',
}
DOT_PULSE = 1.6  # s per ring of the live indicator
SETTINGS = Path.home() / '.config/whisptastic/settings.json'
ALERT_SECONDS = 30  # a handover error stays this long after the text went to the relay, unless closed with ×


# Settings that must be text. A hand-edited list or number there falls back to the default instead of
# breaking the start (a list cannot even be looked up in a dict).
TEXT_SETTINGS = ('space_mode', 'placement', 'start_view', 'microphone', 'microphone_title', 'model', 'ui_language',
                 'error_sound')


def load_settings():
    data = i18n.read_settings(SETTINGS)
    return {key: value for key, value in data.items() if key not in TEXT_SETTINGS or isinstance(value, str)}


def spoken_symbols(settings):
    """Spoken symbols on or off. Only true/false count, as for gpu: another type, written by hand, keeps the default."""
    value = settings.get('spoken_symbols')
    return value if isinstance(value, bool) else True


def right_ctrl_dictation(settings):
    """Right Ctrl dictation in the active window. Only true/false count; anything else keeps the default."""
    value = settings.get('right_ctrl_dictation')
    return value if isinstance(value, bool) else True


def dictation_words():
    """The dictionary for a take: the user's file plus the built-in spoken symbols unless switched off."""
    return dictionary.load(symbols=spoken_symbols(load_settings()))


def save_settings(**changes):
    data = load_settings()
    data.update(changes)
    try:
        SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # a fresh private file under an unused name: never through a planted file or link, never readable by others
        tmp = SETTINGS.with_name(f'.{SETTINGS.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, SETTINGS)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except OSError:
        pass  # a preference must never break dictation


def label(text='', style='', wrap=False):
    widget = Gtk.Label(label=text, xalign=0, wrap=wrap)
    if style:
        widget.add_css_class(style)
    return widget


def theme():
    """'dark' or 'light' as the desktop reports it (portal colour scheme, GTK 4.20+)."""
    settings = Gtk.Settings.get_default()
    try:
        return 'dark' if settings.props.gtk_interface_color_scheme == Gtk.InterfaceColorScheme.DARK else 'light'
    except AttributeError:
        return 'dark' if settings is not None and settings.props.gtk_application_prefer_dark_theme else 'light'


STYLE = []  # the one CSS provider; kept alive for the property binding


def install_style(display):
    """Load voice.css once. A CssProvider resolves @media (prefers-color-scheme) from its own property,
    which does not follow the desktop by itself: bind it to the portal-backed GTK setting."""
    if STYLE:
        return
    provider = Gtk.CssProvider()
    settings = Gtk.Settings.get_default()
    if hasattr(provider.props, 'prefers_color_scheme') and hasattr(settings.props, 'gtk_interface_color_scheme'):
        settings.bind_property('gtk-interface-color-scheme', provider, 'prefers-color-scheme',
                               GObject.BindingFlags.SYNC_CREATE)
    provider.load_from_path(str(Path(__file__).with_name('voice.css')))
    # Own symbolic icons live in icons/ (only there, so no other file of the app can shadow a theme icon).
    Gtk.IconTheme.get_for_display(display).add_search_path(str(Path(__file__).with_name('icons')))
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    STYLE.append(provider)


def frame(window):
    """Client-side decoration without a title bar: .voice-surface draws the rounded card itself."""
    window.set_titlebar(Gtk.Box(css_classes=['voice-no-titlebar']))


CONTROLS = (Gtk.Button, Gtk.DropDown, Gtk.Switch, Gtk.SpinButton, Gtk.MenuButton, Gtk.TextView)


def point_at_controls(widget):
    """Clickable controls show the pointing hand; only the free surface shows the grab hand."""
    if isinstance(widget, CONTROLS):
        widget.set_cursor_from_name('text' if isinstance(widget, Gtk.TextView) else 'pointer')
        return
    child = widget.get_first_child()
    while child is not None:
        point_at_controls(child)
        child = child.get_next_sibling()


def icon_button(icon, tooltip, on_click, *styles):
    button = Gtk.Button(icon_name=icon, focusable=False, valign=Gtk.Align.CENTER,
                        css_classes=['voice-icon', *styles])
    button.set_tooltip_text(tooltip)
    button.update_property([Gtk.AccessibleProperty.LABEL], [tooltip.split(' (')[0]])
    button.connect('clicked', lambda *_: on_click())
    return button


def close_button(on_close):
    return icon_button('window-close-symbolic', t('tip.close'), on_close, 'voice-close')


def brand():
    """Mark + lower-case wordmark, as in the brand board."""
    box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
    if MARK.is_file():
        cache = {}

        def draw(area, cr, width, height):
            # Rendered at device pixels, so the mark stays sharp on scaled (HiDPI) screens.
            scale = area.get_scale_factor()
            if cache.get('scale') != scale:
                try:
                    cache['pixbuf'] = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(MARK), width * scale, height * scale, True)
                except GLib.Error:
                    cache['pixbuf'] = None
                cache['scale'] = scale
            pixbuf = cache['pixbuf']
            if pixbuf is None:
                return
            cr.scale(1 / scale, 1 / scale)
            cr.translate((width * scale - pixbuf.get_width()) / 2, (height * scale - pixbuf.get_height()) / 2)
            Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
            cr.paint()

        mark = Gtk.DrawingArea(content_width=MARK_SIZE[0], content_height=MARK_SIZE[1], valign=Gtk.Align.CENTER)
        mark.set_draw_func(draw)
        mark.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        box.append(mark)
    box.append(label('whisptastic', 'voice-wordmark'))
    return box


def key_hint(key, action):
    group = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
    group.append(label(key, 'voice-key'))
    text = label(action, 'voice-hint')
    group.append(text)
    return group, text


def share(value, default):
    """A saved 0..1 share from settings.json, or the default for anything else."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1:
        return float(value)
    return default


def drag_margin(committed, dx, span, width, edge=LAYER_EDGE):
    """New left margin while dragging, kept fully on screen."""
    if span - width - 2 * edge <= 0:
        return max(0, (span - width) // 2)  # same rule as layer_margin
    return int(round(max(edge, min(span - width - edge, committed + dx))))


def clamp_margin(value, span, size, edge=LAYER_EDGE):
    """Margin along one axis that keeps the layer fully inside `span`."""
    if span - size - 2 * edge <= 0:
        return max(0, (span - size) // 2)
    return int(round(max(edge, min(span - size - edge, value))))


def layer_margin(center, span, width, edge=LAYER_EDGE):
    """Left margin that puts the layer's centre at `center` (share of the monitor width), fully on screen."""
    if span - width - 2 * edge <= 0:
        return max(0, (span - width) // 2)
    return int(round(min(max(center * span - width / 2, edge), span - width - edge)))



def placed_margin(placement, position, lift, area, size):
    """(left, bottom) margins for a placement: top/bottom centre with LAYER_BOTTOM to the screen edge,
    last = the stored centre share and lift (bottom margin as share of the free height)."""
    width, height = area
    if placement == 'top':
        return layer_margin(0.5, width, size[0]), clamp_margin(height - size[1] - LAYER_BOTTOM, height, size[1])
    if placement == 'center':
        return layer_margin(0.5, width, size[0]), clamp_margin((height - size[1]) / 2, height, size[1])
    if placement == 'bottom':
        return layer_margin(0.5, width, size[0]), clamp_margin(LAYER_BOTTOM, height, size[1])
    bottom = LAYER_BOTTOM if lift is None else lift * height
    return layer_margin(position, width, size[0]), clamp_margin(bottom, height, size[1])

def clock(seconds):
    seconds = int(max(0, seconds))
    return f'{seconds // 60:02d}:{seconds % 60:02d}'


class FramePacer:
    """Plays 25 ms level frames out at their real rate. Audio arrives in bursts (about 43 ms unbuffered,
    128 ms through stdio) and is polled by a timer; releasing it evenly with a buffer of the largest recent poll
    plus one frame turns that into a steady 40 frames per second, with no more delay than bursts and polling force."""
    FRAME = 0.025
    PREBUFFER = 6  # most frames buffered: 150 ms, one 128 ms block plus margin
    MIN_PREBUFFER = 3  # 75 ms: one late timer tick must not run the buffer dry
    BURSTS = 20  # the largest of the last 20 polls (frames per add) sets the buffer
    MAX_QUEUE = 16  # more than 400 ms behind: drop the oldest frames and catch up
    SILENCE_AFTER = 0.3  # s without any audio: fall to silence instead of freezing

    def __init__(self):
        self.queue = deque()
        self.primed = False
        self.clock = 0.0
        self.last_in = 0.0
        self.bursts = deque(maxlen=self.BURSTS)

    def add(self, frames, now):
        if frames:
            self.queue.extend(frames)
            self.last_in = now
            self.bursts.append(len(frames))

    def prebuffer(self):
        return max(self.MIN_PREBUFFER, min(self.PREBUFFER, max(self.bursts, default=0) + 1))

    def take(self, now):
        if not self.primed:
            if self.queue and now - self.last_in > self.SILENCE_AFTER:
                self.queue.clear()  # input stopped mid-buffer: drop the rest, the meter must fall, not freeze
            if len(self.queue) >= self.prebuffer():
                self.primed, self.clock = True, now
            elif not self.queue and now - self.last_in > self.SILENCE_AFTER and now - self.clock >= self.FRAME:
                self.clock = now
                return [(-100.0, -100.0)]
            return []
        due = int((now - self.clock) / self.FRAME + 1e-6)  # 1e-6: 0.025 / 0.025 must not floor to 0
        if due <= 0:
            return []
        self.clock += due * self.FRAME
        while len(self.queue) > self.MAX_QUEUE:
            self.queue.popleft()
        out = [self.queue.popleft() for _ in range(min(due, len(self.queue)))]
        if len(out) < due:
            self.primed = False  # underrun: buffer again instead of stuttering
            self.clock = now
        return out


class LevelMeter:
    """Rolling microphone level: room noise is tracked and hidden, the recent speech peak fills the bar."""

    def __init__(self):
        self.levels = deque([0.0] * WAVE_BARS, maxlen=WAVE_BARS)
        self.pushed_at = 0.0
        self.areas = []
        self.drawn = {}  # area -> last redraw; an area is in here only while its tick callback runs
        self.reset()

    def reset(self):
        self.levels.extend([0.0] * WAVE_BARS)
        self.noise = WAVE_NOISE
        self.history = deque(maxlen=NOISE_WINDOW)
        self.peak = WAVE_NOISE + WAVE_GATE + WAVE_MIN_SPAN

    def push(self, db):
        """Add one 25 ms peak (dBFS) and return the displayed height 0..1."""
        self.history.append(db)
        ordered = sorted(self.history)
        if len(ordered) >= 20:
            # Quietest 10 % = room noise (gaps between words), loudest 10 % = a typical loud syllable.
            # Using the 90th percentile instead of the maximum lets normal speech reach full height.
            self.noise = ordered[len(ordered) // 10]
            ceiling = ordered[len(ordered) * 9 // 10]
        else:
            # First 0.5 s: too short for percentiles; the quietest frame so far is the best noise guess.
            self.noise = ordered[0]
            ceiling = ordered[-1]
        low = self.noise + WAVE_GATE
        self.peak = max(ceiling, low + WAVE_MIN_SPAN)
        value = max(0.0, min(1.0, (db - low) / (self.peak - low))) ** WAVE_CURVE
        previous = self.levels[-1]
        value = value if value >= previous else previous * 0.35 + value * 0.65  # quick, soft fall
        self.levels.append(value)
        self.pushed_at = time.monotonic()
        self.animate()
        return value

    def draw(self, _area, cr, width, height):
        """Flat, gradient-free mirrored acoustic bar meter driven strictly by measured loudness.

        Newest levels sit on the right; silence stays a quiet centre hairline, speech lifts crisp
        discrete bars drawn solely from the 5-token palette.
        """
        middle = height / 2
        palette = PALETTE[theme()]
        ink = palette['ink']
        accent = palette['accent']

        # Subtle centre hairline: visible baseline while silent (flat solid rgba, no gradient).
        cr.set_source_rgba(*ink, 0.14)
        cr.rectangle(0, middle - 0.5, width, 1)
        cr.fill()

        envelope = list(self.levels)
        pitch = 6.0 if width >= 240 else 5.0
        bar_w = 3.0 if width >= 240 else 2.5
        count = max(12, int((width + (pitch - bar_w)) // pitch))
        # Map the rolling 128-sample history cleanly across `count` bars (newest on right).
        span = len(envelope)
        max_half = max(2.0, height / 2 - 2.0)
        offset_x = (width - (count * pitch - (pitch - bar_w))) / 2
        radius = bar_w / 2

        for i in range(count):
            start = int(i * span / count)
            end = max(start + 1, int((i + 1) * span / count))
            level = max(envelope[start:end])
            if level <= 0.01:
                continue
            half_h = max(radius, level * max_half)
            x = offset_x + i * pitch
            y = middle - half_h
            h = half_h * 2
            # Calm flat accent fill; slightly softer on the oldest trailing bars so new speech leads.
            age = (i + 1) / count
            alpha = 0.38 + 0.62 * min(1.0, age / 0.35)
            cr.set_source_rgba(*accent, alpha)
            cr.new_sub_path()
            cr.arc(x + radius, y + radius, radius, math.pi, 2 * math.pi)
            cr.arc(x + radius, y + h - radius, radius, 0, math.pi)
            cr.close_path()
            cr.fill()

    def widget(self, height=64):
        area = Gtk.DrawingArea(content_height=height, hexpand=True, css_classes=['voice-wave'])
        area.set_draw_func(self.draw)
        area.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.level')])
        self.areas.append(area)
        return area

    def animate(self):
        """Run a frame-clock callback only while sound arrives, so an idle window never wakes up."""
        for area in self.areas:
            if area not in self.drawn:
                self.drawn[area] = 0.0
                area.add_tick_callback(self.frame)

    def frame(self, area, _clock):
        # Redraw at most ~50 times per second (also on 144 Hz screens); stop 0.5 s after the last sample.
        now = time.monotonic()
        if now - self.pushed_at >= 0.5:
            del self.drawn[area]
            area.queue_draw()
            return GLib.SOURCE_REMOVE
        if now - self.drawn[area] >= WAVE_FRAME:
            self.drawn[area] = now
            area.queue_draw()
        return GLib.SOURCE_CONTINUE


class ConfirmState(TextEnum):
    """Two-step confirmation guard for destructive actions (Esc/close, Backspace/reset)."""
    IDLE = 'idle'
    ARMED = 'armed'


class ConfirmGuard:
    """Requires a second trigger within `window` seconds when `required` is True.

    Transitions: IDLE --(required)--> ARMED(at=now) --(within window)--> IDLE (confirmed)
                 ARMED --(expired)--> IDLE (re-arms on next required trigger)
                 ARMED --(disarm)--> IDLE
    """

    def __init__(self, window=RESET_CONFIRM_WINDOW):
        self.window = window
        self._armed_at = None

    @property
    def armed_at(self):
        return 0.0 if self._armed_at is None else self._armed_at

    @armed_at.setter
    def armed_at(self, value):
        self._armed_at = None if not value else value

    def is_armed(self, now):
        return self._armed_at is not None and now - self._armed_at <= self.window

    def state(self, now):
        return ConfirmState.ARMED if self.is_armed(now) else ConfirmState.IDLE

    def disarm(self):
        self._armed_at = None

    def step(self, now, required):
        """Return True when the action may proceed, False when the first press just armed the guard."""
        if required and not self.is_armed(now):
            self._armed_at = now
            return False
        self._armed_at = None
        return True


class RightCtrlGesture:
    """Window-local Right Ctrl dictation state: tap (<250 ms) toggles hands-free; hold (>=250 ms) transcribes on release."""

    def __init__(self):
        self.keycode = None
        self.token = 0
        self.pressed_at = 0.0
        self.hold_started = False
        self.stopping_toggle = False
        self.timer_id = None
        self.tapped_recording = False
        self.limit_stopped = False

    @property
    def active(self):
        return self.keycode is not None

    def matches(self, token):
        return self.keycode is not None and self.token == token

    def cancel_timer(self):
        if self.timer_id is not None:
            timer_id, self.timer_id = self.timer_id, None
            try:
                GLib.source_remove(timer_id)
            except (ValueError, GLib.Error):
                pass

    def begin_hold(self, keycode, now):
        self.cancel_timer()
        self.token += 1
        self.keycode = keycode
        self.pressed_at = now
        self.hold_started = False
        self.stopping_toggle = False
        return self.token

    def begin_stop(self, keycode):
        self.cancel_timer()
        self.token += 1
        self.keycode = keycode
        self.pressed_at = 0.0
        self.hold_started = False
        self.stopping_toggle = True

    def clear_press(self):
        self.cancel_timer()
        self.token += 1
        self.keycode = None
        self.pressed_at = 0.0
        self.hold_started = False
        self.stopping_toggle = False

    def reset_all(self):
        self.clear_press()
        self.tapped_recording = False
        self.limit_stopped = False


class VoiceWindow:
    again_offered = False  # the relay holds a last dictation that this window may ask for (key R)
    right_ctrl_enabled = True

    @property
    def right_ctrl(self):
        gesture = self.__dict__.get('_right_ctrl')
        if gesture is None:
            gesture = RightCtrlGesture()
            self._right_ctrl = gesture
        return gesture

    @property
    def close_guard(self):
        guard = self.__dict__.get('_close_guard')
        if guard is None:
            guard = ConfirmGuard()
            self._close_guard = guard
        return guard

    @property
    def reset_guard(self):
        guard = self.__dict__.get('_reset_guard')
        if guard is None:
            guard = ConfirmGuard()
            self._reset_guard = guard
        return guard

    @property
    def close_armed_at(self):
        return self.close_guard.armed_at

    @close_armed_at.setter
    def close_armed_at(self, value):
        self.close_guard.armed_at = value

    @property
    def reset_armed_at(self):
        return self.reset_guard.armed_at

    @reset_armed_at.setter
    def reset_armed_at(self, value):
        self.reset_guard.armed_at = value

    def __init__(self, args):
        self.args = args
        self.loop = GLib.MainLoop()
        self.window = Gtk.Window(title=APP_NAME, resizable=False, css_classes=['voice-window'])
        frame(self.window)
        install_style(self.window.get_display())
        self.window.connect('close-request', self.close_request)
        self.window.connect('notify::is-active', self.focus_changed)
        self.active_once = False
        self.activated_at = 0.0
        self._close_guard = ConfirmGuard()
        self._reset_guard = ConfirmGuard()
        self._right_ctrl = RightCtrlGesture()
        self.held = set()
        self.pending_action = None
        self.space_mode = 'tap'
        self.record_key = None
        self.audio = None
        self.runtime = None
        self.quiet_ticks = 0
        self.recording_hint = ''
        self.microphone_note = None
        self.capture_live = False
        self.lock = None
        self.clip = None
        self.payload = None
        self.ready_at = None
        self.last_progress = None
        self.last_pulse = 0.0
        self.exit_code = 1
        self.state = WindowState.PAUSE
        self.in_fd, self.out_fd = 0, 1  # the private pipes of a bound harness (--host)
        self.relay_input = RelayInput()
        self.handed = False  # --relay: the text went to the relay, the window only shows the handover now
        self.relay_state = None
        self.recorded = 0.0  # length of the handed-over recording, shown while the handover runs
        self.sounded = None  # the error state the sound already played for
        self.player = sound.Player()
        self.deadline = None  # ready can wait with the microphone off
        self.dot_mode = DotMode.IDLE
        self.dots = []
        self.dot_ticks = set()
        self.warned = set()  # warnings that already pulled the pill back to the studio
        self.view = 'studio'
        self.layered = False
        self.margin = None  # (left, bottom) margins of the floating layer, None until placed
        self.span = None  # width of the monitor the layer sits on
        self.placed_size = None
        self.free_height = None  # height between the panels, measured once by a probe layer
        self.committed = None  # margin of the last committed frame, the base for drag offsets
        self.place_tries = 0
        self.shown_at = None  # input is ignored until the window is really visible
        self.layout_hooked = False
        self.frame_hook = None
        self.drag_start = None
        self.drag_offset = None
        settings = load_settings()
        self.right_ctrl_enabled = right_ctrl_dictation(settings)
        self.position = share(settings.get('position'), DEFAULT_POSITION)
        self.lift = share(settings.get('lift'), None)  # bottom margin as share of the free height
        self.placement = settings.get('placement', DEFAULT_PLACEMENT)
        if self.placement not in PLACEMENTS:
            self.placement = DEFAULT_PLACEMENT

        self.shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-surface'])
        self.views = Gtk.Stack(hhomogeneous=False, vhomogeneous=False, interpolate_size=False)
        self.shell.append(self.views)
        self.views.add_named(self.build_studio(), 'studio')
        self.views.add_named(self.build_pill(), 'pill')
        self.setup_layer()
        if self.layered:
            self.window.set_child(self.shell)
            drag = Gtk.GestureDrag()
            drag.connect('drag-begin', self.drag_begin)
            drag.connect('drag-update', self.drag_update)
            drag.connect('drag-end', self.drag_end)
            self.shell.add_controller(drag)
            press = Gtk.GestureClick()  # the hand closes on press, before any movement
            press.connect('pressed', self.grab_pressed)
            press.connect('released', self.grab_released)
            press.connect('stopped', self.grab_released)
            self.shell.add_controller(press)
            self.shell.set_cursor_from_name('grab')
            point_at_controls(self.shell)  # the hand only where dragging works
        else:
            self.window.set_child(Gtk.WindowHandle(child=self.shell))

        self.space_mode = settings.get('space_mode', DEFAULT_MODE)
        if self.space_mode not in MODES:
            self.space_mode = DEFAULT_MODE
        self.mode_buttons[self.space_mode].set_active(True)
        self.retranslate()
        self.present_state(t('state.ready'), '', '')
        if settings.get('start_view') == 'pill':
            self.toggle_view('pill')
        for mode, button in self.mode_buttons.items():
            button.connect('toggled', self.on_space_mode, mode)
        Gtk.Settings.get_default().connect('notify::gtk-interface-color-scheme', self.theme_changed)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.press)
        keys.connect('key-released', self.release)
        self.window.add_controller(keys)

    def _transition(self, target):
        """Move to `target` if allowed by WINDOW_TRANSITIONS."""
        current = WindowState(self.state)
        target = WindowState(target)
        if target not in WINDOW_TRANSITIONS[current]:
            raise RuntimeError(f'invalid window transition: {current} -> {target}')
        self.state = target

    # ---- layout ---------------------------------------------------------------------------------

    def live_dot(self):
        """Live indicator; colour and ease-out pulse follow self.dot_mode."""
        area = Gtk.DrawingArea(content_width=20, content_height=20, valign=Gtk.Align.CENTER)
        area.set_draw_func(self.draw_dot)
        area.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.dots.append(area)
        return area

    def draw_dot(self, _area, cr, width, height):
        colour_key = DOT_COLOUR.get(self.dot_mode, 'idle')
        r, g, b = DOT[theme()][colour_key]
        cx, cy = width / 2, height / 2
        if self.dot_mode == 'live':
            phase = (time.monotonic() % DOT_PULSE) / DOT_PULSE
            eased = 1.0 - (1.0 - phase) ** 2
            cr.set_source_rgba(r, g, b, 0.55 * (1.0 - eased))
            cr.set_line_width(1.5)
            cr.arc(cx, cy, 4.5 + eased * 4.5, 0, 2 * math.pi)
            cr.stroke()
        alpha = 0.36 if colour_key == 'idle' else 0.55 if self.dot_mode == 'connecting' else 1.0
        cr.set_source_rgba(r, g, b, alpha)
        cr.arc(cx, cy, 4.5, 0, 2 * math.pi)
        cr.fill()

    def set_dot(self, mode):
        self.dot_mode = mode
        for dot in self.dots:
            dot.queue_draw()
            if mode == 'live' and dot not in self.dot_ticks:
                self.dot_ticks.add(dot)  # the pulse needs frames only while live
                dot.add_tick_callback(self.pulse)

    def pulse(self, dot, _clock):
        if self.dot_mode != 'live':
            self.dot_ticks.discard(dot)
            return GLib.SOURCE_REMOVE
        dot.queue_draw()
        return GLib.SOURCE_CONTINUE

    def build_studio(self):
        studio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Gtk.Box(spacing=8, css_classes=['voice-header'])
        header.append(brand())
        header.append(Gtk.Box(hexpand=True))
        chip = Gtk.Box(spacing=8)
        chip.append(Gtk.Image(icon_name='audio-input-microphone-symbolic'))
        self.mic_label = label('', '')
        self.mic_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.mic_label.set_max_width_chars(20)
        chip.append(self.mic_label)
        chip.append(Gtk.Image(icon_name='pan-down-symbolic', css_classes=['voice-chip-arrow']))
        self.mic_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=['voice-mic-list'])
        self.mic_list.connect('row-activated', self.mic_picked)
        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=['voice-mic-menu'])
        menu.append(label(t('menu.microphone'), 'voice-menu-title'))
        menu.append(self.mic_list)
        more = Gtk.Button(label=t('menu.mic_settings'), css_classes=['voice-menu-more'])
        more.connect('clicked', self.mic_settings_clicked)
        menu.append(more)
        self.mic_popover = Gtk.Popover(child=menu, has_arrow=False, css_classes=['voice-mic-popover'])
        self.mic_popover.connect('show', self._on_mic_menu_show)
        self.mic_chip = Gtk.MenuButton(child=chip, popover=self.mic_popover, focusable=False,
                                       valign=Gtk.Align.CENTER, css_classes=['voice-chip'])
        header.append(self.mic_chip)
        # The relay's last dictation, once more (key R): only while --relay on the floating layer offers it and nothing
        # is recorded yet, see refresh_again(). Lives in the header: the footer has no room without a wider window.
        self.again_button = icon_button('document-revert-symbolic', t('tip.again'), self.use_again)
        self.again_button.set_visible(False)
        header.append(self.again_button)
        # Picture-in-picture, the usual mini-player symbol (Spotube, Cider). A bare chevron next to the
        # microphone menu read as a second drop-down.
        self.compact_button = icon_button('whisptastic-mini-symbolic', t('tip.compact'), self.toggle_view)
        header.append(self.compact_button)
        self.settings_button = icon_button('emblem-system-symbolic', t('tip.settings'), self.open_settings)
        header.append(self.settings_button)
        self.close_button = close_button(self.close_request)
        header.append(self.close_button)
        studio.append(header)

        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=['voice-body'])
        for edge, size in (('top', 16), ('bottom', 16), ('start', 20), ('end', 20)):
            getattr(self.box, f'set_margin_{edge}')(size)
        self.stateful = [studio]  # widgets that carry the recording/processing/... state class
        top = Gtk.Box(spacing=8)
        top.append(self.live_dot())
        self.kicker = label(style='voice-kicker')
        self.kicker.set_valign(Gtk.Align.CENTER)
        self.kicker.set_hexpand(True)
        top.append(self.kicker)
        modes = Gtk.Box(css_classes=['voice-modes'], valign=Gtk.Align.CENTER)
        modes.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.modes')])
        self.mode_buttons = {}
        for mode, text in MODES.items():
            button = Gtk.ToggleButton(label=t(text), focusable=False)
            if self.mode_buttons:
                button.set_group(next(iter(self.mode_buttons.values())))
            self.mode_buttons[mode] = button
            modes.append(button)
        modes.set_tooltip_text(t('tip.modes'))
        self.mode_selector = modes
        top.append(modes)
        self.box.append(top)

        timer_row = Gtk.Box(spacing=16)
        timer = Gtk.Box(spacing=8, valign=Gtk.Align.BASELINE_FILL)
        self.elapsed = label('00:00', 'voice-timer')
        self.elapsed.set_valign(Gtk.Align.BASELINE_FILL)
        self.limit = label(f'/ {clock(HOLD_SECONDS)}', 'voice-timer-limit')
        self.limit.set_valign(Gtk.Align.BASELINE_FILL)
        timer.append(self.elapsed)
        timer.append(self.limit)
        timer_row.append(timer)
        message = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                          valign=Gtk.Align.CENTER, halign=Gtk.Align.END)
        self.status = label(style='voice-state')
        self.detail = label(style='voice-detail', wrap=True)
        for text in (self.status, self.detail):
            text.set_xalign(1)
            text.set_justify(Gtk.Justification.RIGHT)
            text.set_max_width_chars(34)
            message.append(text)
        timer_row.append(message)
        self.box.append(timer_row)

        self.meter = LevelMeter()
        self.pacer = FramePacer()
        self.wave = self.meter.widget(64)
        self.progress = Gtk.ProgressBar(hexpand=True, pulse_step=0.14, valign=Gtk.Align.CENTER)
        self.progress.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.progress')])
        self.wave_stack = Gtk.Stack(margin_top=4)
        self.wave_stack.add_named(self.wave, 'wave')
        self.wave_stack.add_named(self.progress, 'progress')
        self.box.append(self.wave_stack)
        studio.append(self.box)

        self.controls = Gtk.Box(spacing=16, css_classes=['voice-footer'])
        hints = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER)
        primary_hints = Gtk.Box(spacing=16)
        space, self.space_hint = key_hint('Space', '')
        primary_hints.append(space)
        new, self.new_hint = key_hint('⌫', t('key.new'))
        primary_hints.append(new)
        discard, self.discard_hint = key_hint('Esc', t('key.discard'))
        primary_hints.append(discard)
        hints.append(primary_hints)
        self.right_ctrl_hint_box, self.right_ctrl_hint = key_hint(t('key.right_ctrl'), t('hint.right_ctrl'))
        self.right_ctrl_key_label = self.right_ctrl_hint_box.get_first_child()
        hints.append(self.right_ctrl_hint_box)
        self.controls.append(hints)
        self.controls.append(Gtk.Box(hexpand=True))
        # Same two round actions as the pill: record/pause and the accent check mark for "Fertig".
        actions = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.studio_record = icon_button('media-record-symbolic', t('tip.record'),
                                         self.click_record, 'voice-round')
        actions.append(self.studio_record)
        self.done_button = icon_button('object-select-symbolic', t('tip.done'), self.click_done,
                                       'voice-round', 'voice-go')
        actions.append(self.done_button)
        self.controls.append(actions)
        studio.append(self.controls)
        return studio

    def build_pill(self):
        pill = Gtk.Box(spacing=8, css_classes=['voice-pill'])
        self.stateful.append(pill)
        pill.append(self.live_dot())
        self.pill_timer = label('00:00', 'voice-pill-timer')
        self.pill_timer.set_valign(Gtk.Align.CENTER)
        self.elapsed.bind_property('label', self.pill_timer, 'label', 0)
        pill.append(self.pill_timer)
        self.pill_wave = self.meter.widget(32)
        self.pill_wave.set_size_request(108, -1)
        self.pill_wave.set_valign(Gtk.Align.CENTER)
        pill.append(self.pill_wave)
        self.record_button = icon_button('media-playback-pause-symbolic', t('tip.record'),
                                         self.click_record, 'voice-round')
        pill.append(self.record_button)
        self.pill_done = icon_button('object-select-symbolic', t('tip.done'), self.click_done,
                                     'voice-round', 'voice-go')
        pill.append(self.pill_done)
        self.studio_button = icon_button('whisptastic-expand-symbolic', t('tip.studio'), self.toggle_view,
                                         'voice-flat')
        pill.append(self.studio_button)
        return pill

    # ---- floating layer -------------------------------------------------------------------------

    def setup_layer(self):
        """Float above the chat on the overlay layer, anchored bottom-left and placed by margins, so it
        can sit anywhere. Without gtk4-layer-shell Whisptastic falls back to a normal window."""
        if LayerShell is None or not LayerShell.is_supported():
            return
        w, edge = self.window, LayerShell.Edge
        LayerShell.init_for_window(w)
        LayerShell.set_namespace(w, APP_ID)
        LayerShell.set_layer(w, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(w, edge.BOTTOM, True)
        LayerShell.set_anchor(w, edge.LEFT, True)
        LayerShell.set_margin(w, edge.BOTTOM, LAYER_BOTTOM)
        LayerShell.set_exclusive_zone(w, 0)  # never pushes other windows away
        LayerShell.set_keyboard_mode(w, LayerShell.KeyboardMode.ON_DEMAND)
        self.layered = True
        # Invisible until placed, so it never flashes at the left edge before moving to its spot.
        self.window.set_opacity(HIDDEN_OPACITY)
        self.window.connect('map', self.mapped)
        self.measure_free_height()

    def measure_free_height(self):
        """Height between the panels (the compositor knows it, GTK does not): a 1 px, input-less,
        invisible layer stretched from top to bottom reports it, then disappears."""
        probe = Gtk.Window(decorated=False, css_classes=['voice-probe'])
        LayerShell.init_for_window(probe)
        LayerShell.set_namespace(probe, f'{APP_ID}-probe')
        LayerShell.set_layer(probe, LayerShell.Layer.BACKGROUND)
        for side in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT):
            LayerShell.set_anchor(probe, side, True)
        LayerShell.set_exclusive_zone(probe, 0)
        LayerShell.set_keyboard_mode(probe, LayerShell.KeyboardMode.NONE)
        probe.set_child(Gtk.Box(width_request=1, height_request=1))
        probe.set_opacity(0)
        probe.set_can_target(False)

        def measured(*_):
            surface = probe.get_surface()
            if surface is None:
                return False  # destroyed by the 2 s guard: stop polling
            height = surface.get_height()
            if height > 1:
                self.free_height = height
                probe.destroy()
                self.place()
                return False
            return self.state != 'closed'

        probe.connect('map', lambda *_: GLib.timeout_add(PLACE_RETRY_MS, measured))
        probe.present()
        GLib.timeout_add(2000, lambda: probe.destroy() or False)  # never left behind

    def mapped(self, *_):
        # Re-place in the same frame the size changes (studio/pill, preview), not one tick later.
        if not self.layout_hooked:
            surface = self.window.get_surface()
            surface.connect('layout', lambda *_: self.keep_placed())
            # The monitor becomes known only now (see HIDDEN_OPACITY), or changes: place for that monitor.
            surface.connect('enter-monitor', lambda *_: self.drag_offset is None and self.place())
            self.layout_hooked = True
        self.shown_at = None  # shown again (e.g. after the settings): keys need the grace period again
        self.place_tries = 0
        GLib.timeout_add(PLACE_RETRY_MS, self.place_first)

    def place_first(self):
        """Place, then show. Never stays invisible: after PLACE_TRIES it shows wherever it is."""
        if self.state == 'closed':
            return False
        self.place_tries += 1
        if not self.place() and self.place_tries < PLACE_TRIES:
            return True  # size or monitor not known yet: try again shortly
        self.show_now()
        return False

    def show_now(self):
        self.window.set_opacity(1)
        if self.shown_at is None:
            self.shown_at = time.monotonic()

    def input_ready(self):
        """Input counts only once the window is visible and the activation grace has passed."""
        return self.shown_at is not None and time.monotonic() - self.shown_at >= ACTIVATION_GRACE

    def area(self):
        """(width, height) the layer may use: monitor width, height between the panels."""
        surface = self.window.get_surface()
        monitor = self.window.get_display().get_monitor_at_surface(surface) if surface else None
        if monitor is None:
            return None
        geometry = monitor.get_geometry()
        return geometry.width, min(self.free_height or geometry.height, geometry.height)

    def place(self):
        """Apply the stored position for the current size. False if not measurable yet."""
        if not self.layered:
            return True
        area = self.area()
        size = self.layer_size()
        if area is None or size[0] <= 1:
            return False
        self.span = area
        self.placed_size = size
        # Top and centre need the free height (panels excluded); until it is measured, bottom is the safe spot.
        placement = 'bottom' if self.placement in ('top', 'center') and not self.free_height else self.placement
        self.set_margin(placed_margin(placement, self.position, self.lift, area, size))
        return True

    def layer_size(self):
        """Size of the layer surface, shadow included (that is what the margins position)."""
        surface = self.window.get_surface()
        return (surface.get_width(), surface.get_height()) if surface is not None else (0, 0)

    def keep_placed(self):
        """After a size change (studio/pill, preview) keep the spot where the user put it."""
        if (self.layered and self.margin is not None and self.drag_offset is None
                and self.layer_size() != self.placed_size):
            self.place()

    def set_margin(self, margin):
        if margin != self.margin:
            self.margin = margin
            LayerShell.set_margin(self.window, LayerShell.Edge.LEFT, margin[0])
            LayerShell.set_margin(self.window, LayerShell.Edge.BOTTOM, margin[1])

    def set_grab_cursor(self, name):
        """The surface moves along with the pointer, so GTK sees no motion and would keep the old
        cursor; set it on the surface directly as well."""
        self.shell.set_cursor_from_name(name)
        surface = self.window.get_surface()
        if surface is not None:
            surface.set_cursor(Gdk.Cursor.new_from_name(name, None))

    def grab_pressed(self, *_):
        self.set_grab_cursor('grabbing')

    def grab_released(self, *_):
        if self.drag_offset is None:
            self.set_grab_cursor('grab')

    def drag_begin(self, _gesture, _x, _y):
        self.drag_offset = (0.0, 0.0)
        self.committed = self.margin
        self.drag_start = self.margin
        clock = self.window.get_frame_clock()
        if clock is not None and self.frame_hook is None:
            self.frame_hook = (clock, clock.connect('after-paint', self.frame_painted))
        self.set_grab_cursor('grabbing')

    def frame_painted(self, _clock):
        self.committed = self.margin  # this frame committed the margin; later events see the new spot

    def drag_update(self, _gesture, dx, dy):
        """dx/dy are measured inside the surface, which moves along with the pointer: offset = pointer
        travel minus surface travel. So the surface belongs at (its committed position + offset)."""
        if self.committed is None or self.span is None:
            return
        self.drag_offset = (dx, dy)
        width, height = self.layer_size()
        self.set_margin((drag_margin(self.committed[0], dx, self.span[0], width),
                         clamp_margin(self.committed[1] - dy, self.span[1], height)))

    def drag_end(self, *_):
        self.drag_offset = None
        if self.frame_hook is not None:
            clock, handler = self.frame_hook
            clock.disconnect(handler)
            self.frame_hook = None
        self.set_grab_cursor('grab')
        if (self.margin is None or not self.span or self.drag_start is None
                or max(abs(a - b) for a, b in zip(self.margin, self.drag_start)) <= DRAG_THRESHOLD):
            if self.drag_start is not None and self.margin != self.drag_start:
                self.set_margin(self.drag_start)  # a click with a shaky hand: back to where it was
            return  # a plain click moves nothing and writes nothing
        width, _height = self.layer_size()
        self.position = round((self.margin[0] + width / 2) / self.span[0], 4)
        self.lift = round(self.margin[1] / self.span[1], 4)
        # Dragging away from a fixed spot means "keep it where I put it": Oben/Unten become Letzte Position.
        self.placement = 'last'
        save_settings(position=self.position, lift=self.lift, placement=self.placement)

    def toggle_view(self, view=None):
        view = view or VIEWS[1 - VIEWS.index(self.view)]
        if view == self.view or (view == 'pill' and self.state == 'preview'):
            return
        self.view = view
        self.views.set_visible_child_name(view)
        for widget in (self.window, self.shell):
            widget.remove_css_class('pill') if view == 'studio' else widget.add_css_class('pill')
        # keep_placed() runs on the surface's next layout and moves the centre back.

    def theme_changed(self, *_):
        for widget in (self.wave, self.pill_wave, *self.dots):
            widget.queue_draw()

    # ---- state ----------------------------------------------------------------------------------

    def present_state(self, category, title, detail, style=None, seconds=0):
        for widget in self.stateful:
            for name in ('recording', 'processing', 'finished', 'failed', 'alert'):
                widget.remove_css_class(name)
            if style:
                widget.add_css_class(style)
        self.kicker.set_text(category.upper())
        self.elapsed.set_text(clock(seconds))
        self.limit.set_visible(style in ('recording', None, 'failed') and self.state != 'error')
        self.status.set_text(title)
        self.detail.set_text(detail)
        self.wave_stack.set_visible_child_name('progress' if style == 'processing' else 'wave')
        has_audio = self.audio is not None and self.audio.segments > 0
        for wave in (self.wave, self.pill_wave):
            wave.set_opacity({'recording': 1.0, 'failed': 0.2, 'alert': 0.2}.get(style, 0.45))
        self.set_dot({'recording': DotMode.LIVE if self.capture_live else DotMode.CONNECTING,
                      'processing': DotMode.PROCESSING, 'finished': DotMode.DONE,
                      'failed': DotMode.FAILED, 'alert': DotMode.ALERT}.get(
                          style, DotMode.PAUSED if has_audio else DotMode.IDLE))
        idle = self.state == WindowState.PAUSE and self.pending_action is None
        self.mode_selector.set_sensitive(idle)
        self.settings_button.set_sensitive(self.state == WindowState.PAUSE)
        self.mic_chip.set_sensitive(self.state == WindowState.PAUSE)  # the device is fixed while a segment records
        can_finish = self.state == WindowState.RECORD or (self.state == WindowState.PAUSE and has_audio)
        for button in (self.done_button, self.pill_done):
            button.set_sensitive(can_finish)
        for button in (self.record_button, self.studio_record):
            button.set_sensitive(self.state in RECORD_OR_PAUSE and self.audio is not None)
            button.set_icon_name('media-playback-pause-symbolic' if self.state == WindowState.RECORD
                                 else 'media-record-symbolic')
            # The red dot means "start recording", as in every recorder; pausing stays neutral.
            (button.remove_css_class if self.state == WindowState.RECORD else button.add_css_class)('voice-rec')
        if style == 'failed' and self.view == 'pill':
            self.toggle_view('studio')  # details only fit the studio
        # Visible in the taskbar of the fallback window too, so background recording is never unnoticed.
        self.window.set_title(t('app.recording_title') if style == 'recording' else APP_NAME)
        self.refresh_again()

    def retranslate(self):
        """Apply the interface language to every fixed text (state texts follow with the next state)."""
        for mode, button in self.mode_buttons.items():
            button.set_label(t(MODES[mode]))
        self.mode_selector.set_tooltip_text(t('tip.modes'))
        self.space_hint.set_text(t(SPACE_HINT[self.space_mode]))
        self.new_hint.set_text(t('key.new'))
        self.discard_hint.set_text(t('key.discard'))
        self.again_button.set_tooltip_text(t('tip.again'))
        self.again_button.update_property([Gtk.AccessibleProperty.LABEL], [t('tip.again').split(' (')[0]])
        self.mode_selector.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.modes')])
        self.progress.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.progress')])
        for wave in (self.wave, self.pill_wave):
            wave.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.level')])
        for button, key in ((self.compact_button, 'tip.compact'), (self.settings_button, 'tip.settings'),
                            (self.done_button, 'tip.done'), (self.pill_done, 'tip.done'),
                            (self.studio_button, 'tip.studio'), (self.close_button, 'tip.close')):
            button.set_tooltip_text(t(key))
            button.update_property([Gtk.AccessibleProperty.LABEL], [t(key).split(' (')[0]])
        self.refresh_right_ctrl_hints()

    def refresh_right_ctrl_hints(self):
        """Show or hide the Right Ctrl hints in Standard and Mini views."""
        if hasattr(self, 'right_ctrl_key_label'):
            self.right_ctrl_key_label.set_text(t('key.right_ctrl'))
            self.right_ctrl_hint.set_text(t('hint.right_ctrl'))
            self.right_ctrl_hint_box.set_visible(self.right_ctrl_enabled)
        record_tip = t('tip.record_rctrl' if self.right_ctrl_enabled else 'tip.record')
        for button in (getattr(self, 'studio_record', None), getattr(self, 'record_button', None)):
            if button is not None:
                button.set_tooltip_text(record_tip)
                button.update_property([Gtk.AccessibleProperty.LABEL], [record_tip.split(' (')[0]])

    def set_right_ctrl_enabled(self, enabled):
        self.right_ctrl_enabled = bool(enabled)
        if not self.right_ctrl_enabled:
            self._cancel_right_ctrl_press(pause_hold=False)
            self.right_ctrl.tapped_recording = False
            self.right_ctrl.limit_stopped = False
        self.refresh_right_ctrl_hints()

    def set_language(self, code):
        """Settings changed the interface language: switch now, without restarting."""
        i18n.set_language(code)
        self.retranslate()
        if self.state == 'pause':
            if self.audio is not None and self.audio.segments:
                count = self.audio.segments
                segments = t('detail.segments.1') if count == 1 else t('detail.segments.n', count=count)
                self.present_state(t('state.paused'), '', segments, seconds=self.total_seconds())
            else:
                self.present_state(t('state.ready'), '', '')
        try:
            self.microphone()
        except VoiceError:
            pass

    def warn(self, text, kind):
        """Unusual situations need words: show them, and leave the pill once per kind and recording
        (confirmations always leave the pill so the question is visible)."""
        self.detail.set_text(text)
        if text and self.view == 'pill' and (kind in ('close', 'reset') or kind not in self.warned):
            if kind not in ('close', 'reset'):
                self.warned.add(kind)
            self.toggle_view('studio')

    def on_space_mode(self, button, mode):
        if not button.get_active():
            return
        self.space_mode = mode
        self.space_hint.set_text(t(SPACE_HINT[mode]))
        save_settings(space_mode=mode)

    def next_mode(self):
        order = list(MODES)
        self.mode_buttons[order[(order.index(self.space_mode) + 1) % len(order)]].set_active(True)

    def click_record(self):
        """Pill button: same as Space in the pause mode (start, pause, continue)."""
        if self.pending_action is not None or self.audio is None or not self.input_ready():
            return
        self.right_ctrl.clear_press()
        self.right_ctrl.tapped_recording = False
        try:
            if self.state == 'record':
                self.pause()
            elif self.state == 'pause':
                self.start_recording(None, Gdk.KEY_space)
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.recover(exc)

    def click_done(self):
        """Fertig button: same as Enter (stop if needed, then transcribe)."""
        if self.pending_action is not None or self.audio is None or not self.input_ready():
            return
        self.right_ctrl.clear_press()
        self.right_ctrl.tapped_recording = False
        try:
            if self.state == 'record':
                self.pause()
            if self.state == 'pause' and self.audio.segments:
                self.transcribe()
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.recover(exc)

    def check_muted(self, db):
        """Warn (once per recording) when the microphone delivers near-digital silence."""
        self.quiet_ticks = self.quiet_ticks + 1 if db < MUTED_DB else 0
        if self.quiet_ticks == MUTED_TICKS and not self.close_pending():
            self.warn(t('warn.muted'), 'muted')
        elif self.quiet_ticks == 0 and self.detail.get_text() == t('warn.muted'):
            self.detail.set_text(self.recording_hint)

    def close_audio(self):
        if self.audio is not None:
            audio, self.audio = self.audio, None
            audio.close()

    def finish(self, code=1):
        self.right_ctrl.reset_all()
        self.exit_code = code
        self._transition(WindowState.CLOSED)
        self.loop.quit()

    def request_close(self):
        """Esc and the close button: like Backspace, a long recording or a running transcription is not thrown away
        by one stray press. From RESET_CONFIRM_SECONDS of audio on, the second press within RESET_CONFIRM_WINDOW closes."""
        required = (self.audio is not None and self.state in CLOSE_CONFIRM_STATES
                    and self.total_seconds() >= RESET_CONFIRM_SECONDS)
        if not self.close_guard.step(time.monotonic(), required):
            self.warn(t('warn.close', length=clock(self.total_seconds())), 'close')
            return
        self.finish()

    def close_pending(self):
        """The "discard?" question is still on screen: progress texts must not paint over it."""
        return self.close_guard.is_armed(time.monotonic())

    def close_request(self, *_):
        self.request_close()
        return True

    def terminate(self, *_):
        """SIGHUP, SIGINT, SIGTERM: the session ends, nobody is there to answer a question."""
        self.finish()
        return True

    def _cancel_right_ctrl_press(self, pause_hold=False):
        was_hold = (self.right_ctrl.active and self.right_ctrl.hold_started
                    and not self.right_ctrl.stopping_toggle)
        self.right_ctrl.clear_press()
        if pause_hold and was_hold and self.state == WindowState.RECORD:
            self.pause()
        elif self.state == WindowState.PAUSE and self.pending_action is None:
            self.mode_selector.set_sensitive(True)

    def _right_ctrl_hold_timeout(self, token):
        gesture = self.right_ctrl
        if not gesture.matches(token) or gesture.hold_started or gesture.stopping_toggle:
            return False
        gesture.timer_id = None
        if (not self.right_ctrl_enabled or gesture.keycode not in self.held
                or not self.window.is_active() or not self.window.get_visible()
                or self.menu_open() or self.pending_action is not None
                or self.state != WindowState.PAUSE or self.audio is None or self.audio.segments != 0):
            gesture.clear_press()
            if self.state == WindowState.PAUSE and self.pending_action is None:
                self.mode_selector.set_sensitive(True)
            return False
        gesture.hold_started = True
        try:
            self.start_recording(gesture.keycode, Gdk.KEY_Control_R)
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            gesture.clear_press()
            self.recover(exc)
        return False

    def focus_changed(self, *_):
        if self.window.is_active():
            if not self.active_once:
                self.activated_at = time.monotonic()
            self.active_once = True
            return
        # Push-to-talk and Right Ctrl dictation stop on focus loss without auto-transcribing,
        # so the microphone never stays open unseen. Space tap/pause modes keep recording on purpose.
        was_rctrl_tap = self.right_ctrl.tapped_recording
        self.right_ctrl.reset_all()
        try:
            if self.state == 'record' and (self.record_key is not None or self.space_mode == 'hold' or was_rctrl_tap):
                self.pause()
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.fail(exc)
        # Transcription keeps running in the background. Forget held keys and half-finished key
        # actions instead of waiting for releases that will never arrive here.
        self.held.clear()
        if self.pending_action is not None:
            self.pending_action = None
            self.mode_selector.set_sensitive(self.state == 'pause')
        elif self.state == 'pause':
            self.mode_selector.set_sensitive(True)

    def fail(self, exc):
        self.right_ctrl.reset_all()
        self._transition(WindowState.ERROR)
        try:
            self.close_audio()
        except VoiceError:
            self.finish()
            return
        self.deadline = time.monotonic() + 30
        self.play_error()
        detail = str(exc) if isinstance(exc, VoiceError) else t('error.generic')
        self.present_state(t('state.error'), t('status.nothing_inserted'), f"{detail}\n{t('detail.restart')}", 'failed',
                           seconds=self.total_seconds())

    def play_error(self):
        self.player.play(sound.choice(load_settings()))

    def total_seconds(self):
        return self.audio.size / (RATE * 2) if self.audio is not None else 0.0

    def recover(self, exc):
        """A failing segment costs only that segment: earlier segments stay and can be transcribed."""
        if (self.audio is None or not self.audio.segments or self.state not in RECORD_OR_PAUSE
                or not isinstance(exc, (VoiceError, OSError))):
            self.fail(exc)
            return
        try:
            self.audio.abort_segment()
        except Exception as again:  # noqa: BLE001
            self.fail(again)
            return
        self.record_key = None
        self.pending_action = None
        self.right_ctrl.reset_all()
        self._transition(WindowState.PAUSE)
        reason = str(exc) if isinstance(exc, VoiceError) else t('error.recording')
        self.present_state(t('state.paused'), t('status.segment_lost'), t('detail.kept', reason=reason),
                           'failed', seconds=self.total_seconds())

    def request_reset(self):
        """Backspace: discard at once for short takes, ask for a second press once there is real work."""
        required = self.audio is not None and self.total_seconds() >= RESET_CONFIRM_SECONDS
        if not self.reset_guard.step(time.monotonic(), required):
            self.warn(t('warn.reset', length=clock(self.total_seconds())), 'reset')
            return
        self.reset()

    def reset(self):
        """Discard all audio (and a running transcription) and return to a fresh, idle window."""
        if self.state in RESET_BLOCKED_STATES or self.runtime is None:
            return
        self.pending_action = None
        self.record_key = None
        self.right_ctrl.reset_all()
        self.close_guard.disarm()
        self.payload = None
        self.last_progress = None
        self.meter.reset()
        try:
            self.close_audio()
            self.audio = Audio(self.runtime)
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.fail(exc)
            return
        self._transition(WindowState.PAUSE)
        self.deadline = None
        self.present_state(t('state.ready'), '', '')

    def menu_open(self):
        popover = getattr(self, 'mic_popover', None)
        return popover is not None and popover.get_visible()

    def press(self, _keys, key, code, mods):
        if self.menu_open():
            if self.right_ctrl.active:
                try:
                    self._cancel_right_ctrl_press(pause_hold=True)
                except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
                    self.recover(exc)
            # The window controller runs in the capture phase, before the menu. Keys belong to the open
            # menu: Esc only closes it, Space/Enter must never start or finish a recording behind it.
            if key == Gdk.KEY_Escape:
                self.held.add(code)
                self.mic_popover.popdown()
                return True
            return False
        if key == Gdk.KEY_Escape:
            if code in self.held:
                return True  # held Esc never confirms its own discard question
            if self.right_ctrl.active:
                self._cancel_right_ctrl_press(pause_hold=False)
            self.held.add(code)
            self.request_close()
            return True
        if self.state == 'preview':
            return code in self.held or key in ENTER  # selection and Ctrl+C stay available
        if code in self.held:
            return True  # autorepeat never starts/stops another segment
        if time.monotonic() - self.activated_at < ACTIVATION_GRACE or not self.input_ready():
            return True  # keys still typed into the terminal while the window appeared
        if self.right_ctrl.active and code != self.right_ctrl.keycode:
            # Another key pressed with Right Ctrl (e.g. Ctrl+C/V) ends the gesture without auto-transcribing.
            try:
                self._cancel_right_ctrl_press(pause_hold=True)
            except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
                self.recover(exc)
        self.held.add(code)
        if not self.window.is_active() or mods & MODIFIERS:
            return True
        if key in RESET:
            self.request_reset()
            return True
        if key == Gdk.KEY_p and self.state != 'closed':
            self.toggle_view()
            return True
        if key == Gdk.KEY_r and self.again_ready():
            self.use_again()
            return True
        if self.state in KEY_IGNORED_STATES or self.audio is None:
            return True
        try:
            if self.pending_action is not None:
                return True
            if key == Gdk.KEY_Control_R:
                if (not self.right_ctrl_enabled or not self.window.get_visible()
                        or self.right_ctrl.active or len(self.held) != 1):
                    return True
                if self.right_ctrl.limit_stopped:
                    self.right_ctrl.limit_stopped = False
                    self.right_ctrl.begin_stop(code)
                elif self.right_ctrl.tapped_recording and self.state == WindowState.RECORD:
                    self.right_ctrl.begin_stop(code)
                elif self.state == WindowState.PAUSE and self.audio.segments == 0:
                    token = self.right_ctrl.begin_hold(code, time.monotonic())
                    self.right_ctrl.timer_id = GLib.timeout_add(
                        RIGHT_CTRL_HOLD_MS, self._right_ctrl_hold_timeout, token)
                    self.mode_selector.set_sensitive(False)
                return True
            if key == Gdk.KEY_m and self.state == 'pause':
                self.next_mode()
            elif key == Gdk.KEY_s and self.state == 'pause':
                self.open_settings()
            elif key == Gdk.KEY_space and self.space_mode == 'hold' and self.state == 'pause':
                self.start_recording(code)
            elif key == Gdk.KEY_space and self.space_mode == 'hold' and self.state == 'record':
                self.pause()  # started by the pill button: Space stops it
            elif key in ENTER or (key == Gdk.KEY_space and self.space_mode in ('tap', 'pause')):
                # Stop on key-down; start or transcribe on the matching key-up.
                was_recording = self.state == 'record'
                if was_recording:
                    action = 'none' if key == Gdk.KEY_space and self.space_mode == 'pause' else 'transcribe'
                elif key in ENTER and self.audio.segments:
                    action = 'transcribe'
                elif self.state == 'pause' and self.record_key is None:
                    action = 'start'
                else:
                    return True
                if action == 'start':
                    # Start on key-down (Space and Enter): the recorder needs ~0.2 s, waiting for the
                    # release would cut the first syllable. The release is swallowed via the pending action.
                    self.start_recording(None, key)
                    action = 'none'
                self.pending_action = (code, action, key)
                if was_recording:
                    self.pause()
                self.mode_selector.set_sensitive(False)
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.recover(exc)
        return True

    def release(self, _keys, _key, code, _mods):
        if self.menu_open() and code not in self.held:
            return
        down = code in self.held
        self.held.discard(code)
        if not self.window.is_active() or not down:
            return
        try:
            if self.right_ctrl.active and code == self.right_ctrl.keycode:
                ended_hold = self.right_ctrl.hold_started
                stopping_toggle = self.right_ctrl.stopping_toggle
                pressed_at = self.right_ctrl.pressed_at
                self.right_ctrl.clear_press()
                if stopping_toggle:
                    if self.right_ctrl.tapped_recording and self.state == WindowState.RECORD:
                        self.right_ctrl.tapped_recording = False
                        self.pause()
                        if self.state == WindowState.PAUSE and self.audio is not None and self.audio.segments:
                            self.transcribe()
                    return
                if ended_hold:
                    if self.state == WindowState.RECORD and self.record_key == code:
                        self.pause()
                        if self.state == WindowState.PAUSE and self.audio is not None and self.audio.segments:
                            self.transcribe()
                    elif self.state == WindowState.PAUSE and self.pending_action is None:
                        self.mode_selector.set_sensitive(True)
                else:
                    elapsed = time.monotonic() - pressed_at
                    if (elapsed < RIGHT_CTRL_HOLD_SECONDS and self.right_ctrl_enabled
                            and self.window.get_visible() and not self.menu_open()
                            and self.pending_action is None and self.state == WindowState.PAUSE
                            and self.audio is not None and self.audio.segments == 0):
                        self.right_ctrl.tapped_recording = True
                        self.start_recording(None, Gdk.KEY_Control_R)
                    elif self.state == WindowState.PAUSE and self.pending_action is None:
                        self.mode_selector.set_sensitive(True)
            elif code == self.record_key and self.state == 'record':
                self.pause()
            elif self.pending_action is not None and code == self.pending_action[0]:
                _, action, key = self.pending_action
                self.pending_action = None
                if self.state == 'pause':
                    if action == 'start':
                        self.start_recording(None, key)
                    elif action == 'transcribe' and self.audio.segments:
                        self.transcribe()
                    else:
                        self.mode_selector.set_sensitive(True)
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            self.recover(exc)

    def microphone(self):
        """Node to record from, resolved fresh each time so connecting or removing a device just works."""
        mic, note = resolve_microphone(load_settings().get('microphone', 'auto'), audio_inventory())
        self.mic_label.set_text(mic.title)
        self.mic_chip.set_tooltip_text('\n'.join([t('tip.microphone', title=mic.title), *([note] if note else []),
                                                  t('tip.microphone_pick')]))
        self.microphone_note = f'{note}: {mic.title}' if note else None
        return mic.name

    def _on_mic_menu_show(self, *_):
        if self.right_ctrl.active:
            try:
                self._cancel_right_ctrl_press(pause_hold=True)
            except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
                self.recover(exc)
        self.fill_mic_menu()

    def fill_mic_menu(self):
        """Fresh device list each time the menu opens; the saved choice carries a check mark."""
        settings = load_settings()
        self.mic_inventory = audio_inventory()  # one PipeWire query per menu, reused when a row is picked
        choices, titles = microphone_choices(settings, self.mic_inventory)
        current = settings.get('microphone', 'auto')
        self.mic_list.remove_all()
        self.mic_choices = choices
        for choice, title in zip(choices, titles):
            line = Gtk.Box(spacing=8)
            mark = Gtk.Image(icon_name='object-select-symbolic', css_classes=['voice-check'])
            mark.set_opacity(1.0 if choice == current else 0.0)  # keeps every title on the same edge
            line.append(mark)
            text = label(title)
            text.set_ellipsize(Pango.EllipsizeMode.END)
            text.set_max_width_chars(40)
            line.append(text)
            self.mic_list.append(Gtk.ListBoxRow(child=line))

    def mic_picked(self, _list, row):
        """Switch the microphone from the main window. Only between recordings: a running segment keeps
        the device it started with."""
        self.mic_popover.popdown()
        if self.state != 'pause':
            self.detail.set_text(t('detail.mic_locked'))
            return
        choice = self.mic_choices[row.get_index()]
        mic = self.mic_inventory.find(choice)
        save_settings(microphone=choice, **({'microphone_title': mic.title} if mic else {}))
        try:
            self.microphone()
        except VoiceError as exc:
            self.detail.set_text(str(exc))

    def mic_settings_clicked(self, *_):
        self.mic_popover.popdown()
        self.open_settings()

    def open_settings(self):
        if self.state != 'pause' or self.pending_action is not None or self.runtime is None:
            return
        self.right_ctrl.clear_press()
        from settings_window import SettingsWindow
        SettingsWindow(self).present()
        if self.layered:
            # The settings are a normal window; the overlay layer would cover it, so it steps aside.
            self.window.set_visible(False)

    def start_recording(self, keycode, start_key=None):
        self.audio.start(self.microphone())
        self.record_key = keycode
        self.close_guard.disarm()
        self._transition(WindowState.RECORD)
        self.quiet_ticks = 0
        self.pacer = FramePacer()
        # The footer shows the keys; the message area only speaks up when something is unusual.
        self.recording_hint = self.microphone_note or ''  # recording from another mic must be obvious
        self.capture_live = False
        self.warned.clear()
        self.present_state(t('state.recording'), '', '', 'recording', seconds=self.total_seconds())
        self.warn(self.recording_hint, 'microphone')

    def pause(self):
        recorded = self.audio.stop()
        self.record_key = None
        self.right_ctrl.tapped_recording = False
        self.close_guard.disarm()
        self._transition(WindowState.PAUSE)
        self.deadline = None  # recorded audio is never discarded by a timeout; Esc or Backspace does that
        count = self.audio.segments
        segments = t('detail.segments.1') if count == 1 else t('detail.segments.n', count=count)
        self.present_state(t('state.paused'), '', segments, seconds=self.total_seconds())
        if not recorded:
            self.warn(t('warn.short'), 'short')

    def transcribe(self):
        self.audio.transcribe(self.args.language, engine_options(load_settings()), dictation_words())
        self.close_guard.disarm()
        self._transition(WindowState.TRANSCRIBE)
        self.present_state(t('state.processing'), t('status.transcribing'), t('detail.local'), 'processing',
                           seconds=self.total_seconds())
        self.progress.set_fraction(0)
        self.progress.pulse()

    def update_progress(self):
        value = self.audio.progress()
        now = time.monotonic()
        if value is None:
            if now - self.last_pulse >= 0.17:
                self.progress.pulse()
                self.last_pulse = now
        elif value != self.last_progress:
            self.last_progress = value
            self.progress.set_fraction(value / 100)
            if not self.close_pending():
                self.detail.set_text(t('detail.percent', value=value))

    def parent_alive(self):
        if not self.args.host:
            return True
        if getattr(self.args, 'relay', False):
            return self.read_relay()
        # EOF (or any data) revokes the private pipe, including on harness SIGKILL.
        return not select.select([self.in_fd], [], [], 0)[0]

    def read_relay(self):
        """--relay: EOF means the relay is gone (also on SIGKILL). State lines only count once the text was handed
        over; before that the window ignores them."""
        for _ in range(4):  # a flooding relay never blocks the window
            if not select.select([self.in_fd], [], [], 0)[0]:
                return True
            try:
                data = os.read(self.in_fd, RelayInput.BUFFER)
            except BlockingIOError:
                return True
            except OSError:
                return False
            if not data:
                return False
            for state, reason in self.relay_input.feed(data):
                if state == RelayState.AGAIN:
                    self.again_offered = True  # the relay holds the last dictation: key R may ask for it
                    self.refresh_again()
                elif self.handed and self.state == 'handed':
                    self.show_relay(state, reason)
        return True

    def again_ready(self):
        """The last dictation of the relay can be asked for: offered by the relay, floating layer (the handover needs
        it), nothing recorded in this window yet."""
        return bool(self.again_offered and getattr(self.args, 'relay', False) and self.layered
                    and self.state == 'pause' and self.pending_action is None and not self.handed
                    and self.audio is not None and self.audio.segments == 0)

    def refresh_again(self):
        self.again_button.set_visible(self.again_ready())

    def use_again(self):
        """Key R or the button: the relay hands its last dictation to the agent again, exactly like a new one."""
        if not self.again_ready():
            return
        try:
            self.hand_over(again=True)
        except Exception as exc:  # noqa: BLE001 - a lost pipe or a failing hand-over ends in the error view
            self.fail(exc)

    def hand_over(self, again=False):
        """--relay with the floating layer: the text goes to the relay now and the window stays until the relay reports
        the end of the handover. The keyboard goes back to the terminal (closing a dialog, Ctrl+Alt+V), the microphone
        is closed and the lock is free for the next dictation. again: no text, only the request for the relay's last one."""
        reply = {'version': 1, 'again': True} if again else {'version': 1, 'text': self.payload}
        line = memoryview(json.dumps(reply, ensure_ascii=False).encode('utf-8') + b'\n')
        while line:
            line = line[os.write(self.out_fd, line):]
        self.handed = True
        # The text is out: from here on a failure only costs looks, never a wrong "nothing inserted".
        try:
            self.recorded = self.total_seconds()
            self._transition(WindowState.HANDED)
            self.deadline = None
            try:
                self.close_audio()
            except VoiceError:
                pass  # the text is out already; the recording file is nameless and goes with this process
            if self.lock is not None:
                lock, self.lock = self.lock, None
                os.close(lock)
            LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.NONE)
            for view in self.stateful:  # the width stays when the key hints go: no jump while the handover runs
                view.set_size_request(view.get_width() or -1, -1)
            for widget in (self.controls, self.mode_selector, self.mic_chip, self.settings_button, self.record_button,
                           self.pill_done):
                widget.set_visible(False)
            self.close_button.set_tooltip_text(t('tip.close').split(' (')[0])  # Esc goes to the terminal now
            # KWin (measured with 6.8.3) keeps an active layer focused when it gives up the keyboard. Shown anew
            # without keyboard interactivity it never gets the focus, and the window before it gets it back, like
            # after the settings (mapped() places it again where it was).
            self.window.set_visible(False)
            self.window.set_visible(True)
        except Exception:  # noqa: BLE001
            self._transition(WindowState.HANDED)
            self.deadline = None
        self.show_relay(RelayState.DELIVERING, None)

    def show_relay(self, state, reason):
        if state == RelayState.DONE:
            self.finish(0)
            return
        view = relay_view(state, reason, self.args.host)
        self.relay_state = state
        self.present_state(view.kicker, view.title, view.detail, view.style, seconds=self.recorded)
        if (view.style == 'alert' or state == RelayState.WAITING) and self.view == 'pill':
            self.toggle_view('studio')  # the explanation only fits the studio
        self.deadline = time.monotonic() + ALERT_SECONDS if view.style == 'alert' else None
        if view.sound and self.sounded != state:
            self.play_error()
        self.sounded = state if view.sound else None

    def result_due(self):
        """The text still has to go out when the window closes (no --relay handover happened)."""
        return self.exit_code == 0 and self.payload is not None and not self.handed

    def tick(self):
        if not self.parent_alive():
            self.finish()
            return False
        self.keep_placed()
        try:
            if self.state == 'record':
                total = self.total_seconds()
                if total >= HOLD_SECONDS - 0.5:
                    # Limit reached: stop the microphone but keep everything for transcription.
                    was_rctrl_tap = self.right_ctrl.tapped_recording
                    self.right_ctrl.clear_press()
                    self.pause()
                    if was_rctrl_tap:
                        self.right_ctrl.limit_stopped = True
                    self.present_state(t('state.paused'), t('status.limit'),
                                       t('detail.limit', minutes=HOLD_SECONDS // 60),
                                       seconds=self.total_seconds())
                    return True
                self.audio.check_capture()
                elapsed = time.monotonic() - self.audio.started
                if elapsed >= 1.5 and not self.audio.size_since_start:
                    raise VoiceError(t('error.no_signal'))
                self.elapsed.set_text(clock(total))
                if total >= HOLD_SECONDS - LIMIT_WARNING and self.capture_live and not self.close_pending():
                    self.warn(t('warn.limit', left=clock(HOLD_SECONDS - total)), 'limit')
                if not self.capture_live and self.audio.size_since_start:
                    self.capture_live = True  # first PCM arrived: speech is captured from now on
                    self.status.set_text('')
                    if not self.close_pending():
                        self.detail.set_text(self.recording_hint)
                    self.set_dot('live')
                frames = self.audio.frames()
                if frames is not None:
                    now = time.monotonic()
                    self.pacer.add(frames, now)
                    for peak, _voice in self.pacer.take(now):
                        self.meter.push(peak)
                        self.check_muted(peak)
                    self.wave.queue_draw()
            elif self.state == 'transcribe':
                if self.payload is None:
                    self.update_progress()
                    self.payload = self.audio.transcript()
                    if self.payload is not None:
                        self.ready_at = time.monotonic()
                if self.payload is not None:
                    if not self.parent_alive():
                        self.finish()
                    elif self.window.is_active() and self.held:
                        # Do not return keyboard focus while Enter could repeat into the harness.
                        self.progress.set_fraction(1)
                        if not self.close_pending():
                            self.detail.set_text(t('detail.release'))
                        if time.monotonic() - self.ready_at > 10:
                            raise VoiceError(t('error.no_release'))
                    elif self.args.host and getattr(self.args, 'relay', False) and self.layered:
                        self.hand_over()
                    elif self.args.host:
                        self.finish(0)
                    else:
                        self.show_preview(self.payload)
            elif self.state == 'handed' and self.deadline is None:
                now = time.monotonic()
                if now - self.last_pulse >= 0.17:
                    self.progress.pulse()
                    self.last_pulse = now
            elif self.deadline is not None and time.monotonic() >= self.deadline:
                self.finish()
        except Exception as exc:  # noqa: BLE001 - any failure must stop audio, never leave the mic on
            if self.state == 'record':
                self.recover(exc)
            else:
                self.fail(exc)
        return self.state != 'closed'

    def show_preview(self, text):
        self._transition(WindowState.PREVIEW)
        self.deadline = time.monotonic() + 300
        self.present_state(t('state.done'), t('status.ready'), '', 'finished', self.total_seconds())
        self.toggle_view('studio')
        self.controls.set_visible(False)
        self.mode_selector.set_visible(False)
        self.wave_stack.set_visible(False)
        for widget in (self.mic_chip, self.settings_button, self.compact_button):
            widget.set_visible(False)
        self.detail.set_text(t('detail.copy_hint'))
        scroll = Gtk.ScrolledWindow(min_content_height=160, max_content_height=260,
                                    propagate_natural_height=True, margin_top=4, css_classes=['voice-preview'])
        scroll.set_size_request(440, -1)
        view = Gtk.TextView(editable=False, cursor_visible=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        view.set_left_margin(12)
        view.set_right_margin(12)
        view.set_top_margin(12)
        view.set_bottom_margin(12)
        view.get_buffer().set_text(text)
        view.connect('copy-clipboard', self.copy_selection, text)
        scroll.set_child(view)
        self.box.append(scroll)
        button = Gtk.Button(label=t('button.copy', seconds=CLIPBOARD_SECONDS), css_classes=['voice-primary'], margin_top=8)
        button.set_tooltip_text(t('tip.copy', seconds=CLIPBOARD_SECONDS))
        button.connect('clicked', lambda *_: self.copy(text))
        self.box.append(button)
        point_at_controls(self.box)
        view.grab_focus()

    def copy_selection(self, view, text):
        view.stop_emission_by_name('copy-clipboard')
        buffer = view.get_buffer()
        bounds = buffer.get_selection_bounds()
        self.copy(buffer.get_text(*bounds, False) if bounds else text)

    def copy(self, text):
        utf8 = text.encode('utf-8')
        providers = [Gdk.ContentProvider.new_for_bytes(mime, GLib.Bytes.new(data)) for mime, data in (
            ('text/plain;charset=utf-8', utf8), ('text/plain', utf8), ('x-kde-passwordManagerHint', b'secret'))]
        provider = Gdk.ContentProvider.new_union(providers)
        clipboard = self.window.get_clipboard()
        if clipboard.set_content(provider):
            self.clip = provider
            self.deadline = time.monotonic() + CLIPBOARD_SECONDS
            self.detail.set_text(t('detail.copied'))
        else:
            self.detail.set_text(t('detail.copy_failed'))

    def run(self):
        GLib.timeout_add(50, self.tick)
        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            add_unix_signal(GLib.PRIORITY_HIGH, sig, self.terminate)
        try:
            try:
                path = runtime_dir()
                self.lock = lock_runtime(path)
                self.runtime = path
                self.audio = Audio(path)
                self.present_state(t('state.ready'), '', '')
                try:
                    self.microphone()  # show which microphone "auto" picks before recording
                except VoiceError as exc:
                    self.detail.set_text(str(exc))
            except (OSError, VoiceError) as exc:
                self.fail(exc)
            self.window.present()
            if not self.layered:
                self.show_now()
            self.loop.run()
        finally:
            try:
                self.close_audio()
                if self.clip is not None:
                    clipboard = self.window.get_clipboard()
                    if clipboard.get_content() == self.clip:
                        clipboard.set_content(None)
            finally:
                self.window.destroy()
                if self.lock is not None:
                    os.close(self.lock)
        if self.result_due() and self.parent_alive():
            print(json.dumps({'version': 1, 'text': self.payload}, ensure_ascii=False), flush=True)
        return self.exit_code


RelayView = namedtuple('RelayView', 'kicker title detail style sound')


def relay_state(line):
    """(RelayState, WaitReason | None) of one line from the relay, None for anything else."""
    try:
        data = json.loads(line.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get('state'), str) or data['state'] not in RELAY_STATES:
        return None
    state = RelayState(data['state'])
    if state != RelayState.WAITING:
        return state, None
    reason = data.get('reason')
    return state, WaitReason(reason) if isinstance(reason, str) and reason in RELAY_REASONS else WaitReason.BUSY


class RelayInput:
    """State lines the relay writes to stdin with --relay: one JSON object per line. A line longer than LINE bytes is
    dropped whole, even when it arrives in pieces, so the buffer never holds more than one read of BUFFER bytes."""
    LINE = 256
    BUFFER = 4096

    def __init__(self):
        self.buffer = bytearray()
        self.skipping = False  # inside a line that is already too long

    def feed(self, data):
        self.buffer += data
        found = []
        while (end := self.buffer.find(b'\n')) >= 0:
            line = bytes(self.buffer[:end])
            del self.buffer[:end + 1]
            if self.skipping:
                self.skipping = False
            elif len(line) <= self.LINE and (item := relay_state(line)):
                found.append(item)
        if len(self.buffer) > self.LINE:
            self.buffer.clear()
            self.skipping = True
        return found


def relay_view(state, reason, host):
    """What the window shows for a relay state. host is the agent name from --host, never from relay data."""
    if state == RelayState.WAITING:
        return RelayView(t('window.kicker.waiting'), t('window.waiting', agent=host),
                         t(f'window.waiting.{reason}', agent=host), 'processing', False)
    if state == RelayState.NOT_TAKEN:
        name = next((name for name, agent in AGENTS.items() if agent.host == host), '')
        key = f'window.not_taken.{name}' if f'window.not_taken.{name}' in i18n.STRINGS else 'window.not_taken.detail'
        detail = t(key, agent=host, minutes=KEEP_SECONDS // 60, keys=keytest.dictation_keys())
        return RelayView(t('state.error'), t('window.not_taken'), f"{detail}\n{t('window.closes')}", 'alert', True)
    if state == RelayState.FAILED:
        return RelayView(t('state.error'), t('window.failed'),
                         f"{t('window.failed.detail')}\n{t('window.closes')}", 'alert', True)
    detail = t('window.late', agent=host) if state == RelayState.LATE else t('window.delivering.detail', agent=host)
    return RelayView(t('window.kicker.handover'), t('window.delivering'), detail, 'processing', False)


# harnesses with an adapter that takes the text as a draft: Pi and OMP (harness.mjs) and the terminal agents
AGENT_HOSTS = tuple(agent.host for agent in AGENTS.values())  # behind the terminal relay
HOSTS = tuple(dict.fromkeys(('Pi', 'OMP', *AGENT_HOSTS)))


def main():
    harden_process()
    parser = argparse.ArgumentParser(description=t('app.description'))
    parser.add_argument('--language', default='auto', choices=('de', 'en', 'auto'))
    parser.add_argument('--host', choices=HOSTS, help=argparse.SUPPRESS)
    parser.add_argument('--pi', dest='host', action='store_const', const='Pi', help=argparse.SUPPRESS)
    # the terminal relay (relay.py): text line at once, then state lines on stdin until the handover ends
    parser.add_argument('--relay', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.relay and args.host not in AGENT_HOSTS:
        return 2
    if args.host and not all(stat.S_ISFIFO(os.fstat(fd).st_mode) or stat.S_ISSOCK(os.fstat(fd).st_mode)
                             for fd in (0, 1)):
        return 2
    if Gdk.Display.get_default() is None:
        print(t('error.no_display'), file=sys.stderr)
        return 2
    try:
        return VoiceWindow(args).run()
    except (VoiceError, OSError):
        return 2


if __name__ == '__main__':
    sys.exit(main())
