# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whisptastic settings: microphone choice with a local live test, recognition model, GPU, threads, Space mode,
the extra dictation key and the personal dictionary.

The microphone test uses the same network-less recorder sandbox as dictation. Its audio lives only in
a nameless O_TMPFILE in the private tmpfs and is dropped when the test stops or the window closes.
"""
import math
import threading
import time

from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from i18n import t
import i18n
from bridge import FAIL_SECONDS
from backend import (Audio, CATALOG_BY_FILE, hardware, VoiceError, engine_options, installed_models,
                     audio_inventory, microphone_choices, resolve_microphone)
import dictionary
import hotkey
import keytest
import sound
import voice

TEST_SECONDS = 30
DEVICE_POLL_MS = 2000  # re-read the PipeWire device list (metadata only) while settings are open
INFO_WIDTH = 320  # model info card: fixed width, so lines wrap the same for every model


DROPDOWN_WIDTH = 256  # the right column has the same width in every row (4 px grid)
CONTROL_GAP = 8  # between a field and its buttons in the right column
ICON_BUTTON = 32  # play and i buttons: 32 px square (voice.css .voice-icon)
SPACE_SUB = {'pause': 'sub.pause', 'tap': 'sub.tap', 'hold': 'sub.hold'}  # i18n keys
METER_SEGMENTS = 36  # narrow segments: 3 px bar, 2 px gap, so the level moves in fine steps
TEST_BUTTON_WIDTH = 64
SCROLL_HEIGHT = 640  # settings content above this scrolls, so the window stays compact
METER_SMOOTH = 0.5  # per display frame: glides between the 25 ms level frames instead of stepping


def ellipsized_factory():
    """DropDown button factory: long names end in … instead of widening the column. The label asks for little
    width of its own (a few characters), so the column width decides in every theme and font, and the label
    fills whatever the column gives it."""
    factory = Gtk.SignalListItemFactory()
    factory.connect('setup', lambda _f, item: item.set_child(
        Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, width_chars=4, max_width_chars=4)))
    factory.connect('bind', lambda _f, item: item.get_child().set_text(item.get_item().get_string()))
    return factory


def gpu_subtitle(hw):
    """What the system has and whether Whisptastic can use it, in one line."""
    if hw.gpu_ready:
        return t('sub.gpu_on', gpu=hw.gpu_ready)
    if not hw.gpus:
        return t('sub.gpu_none')
    amd = next((name for name in hw.gpus if name.startswith('AMD')), None)
    if amd and not hw.vulkan_build:
        return t('sub.gpu_no_build', gpu=amd)
    return t('sub.gpu_unsupported', gpu=amd or hw.gpus[0])


def number(value, digits=1):
    """Locale-style number: 9.6 in English, 9,6 in German."""
    text = f'{value:,.{digits}f}'
    return text.translate(str.maketrans(',.', '.,')) if i18n.language() == 'de' else text


def model_label(file):
    """Short drop-down text; the full name stands in the row subtitle and the info card. Models of the
    recommended family need no family name ("Compact"), others get it ("Whisper Turbo")."""
    entry = CATALOG_BY_FILE[file]
    default_family = next((e['name'].split()[0] for e in CATALOG_BY_FILE.values() if e.get('default')), '')
    family = entry['name'].split()[0]
    label = t(entry['variant']) if family == default_family else f"{family} {t(entry['variant'])}"
    return f"{label} ({t('model.recommended')})" if entry.get('default') else label


def group(box, title):
    box.append(voice.label(title, 'voice-group-title'))
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-group'])
    rows.set_overflow(Gtk.Overflow.HIDDEN)  # a hovered expander row keeps the card's round corners
    box.append(rows)
    return rows


def row(rows, title, subtitle, *widgets):
    """System-settings row: title and short subtitle left, controls in the right column. The column has one width
    in every row: the first control fills what its buttons (play, i) leave. A switch or number field keeps its own
    size at the right end, and without an i button an empty slot takes its place, so all switches line up."""
    line = Gtk.Box(spacing=16, css_classes=['voice-row'])
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
    text.append(voice.label(title, 'voice-row-title'))
    sub = voice.label(subtitle, 'voice-row-sub', wrap=True)
    sub.set_max_width_chars(34)
    text.append(sub)
    line.append(text)
    if widgets:
        column = Gtk.Box(spacing=CONTROL_GAP, valign=Gtk.Align.CENTER, hexpand=False)  # set: no expand from main
        column.set_size_request(DROPDOWN_WIDTH, -1)
        main, *buttons = widgets
        compact = isinstance(main, (Gtk.Switch, Gtk.SpinButton))
        main.set_hexpand(True)
        main.set_halign(Gtk.Align.END if compact else Gtk.Align.FILL)
        for widget in widgets:
            widget.set_valign(Gtk.Align.CENTER)
            column.append(widget)
        if compact and not buttons:
            slot = Gtk.Box()
            slot.set_size_request(ICON_BUTTON, -1)
            column.append(slot)
        line.append(column)
    rows.append(line)
    return line, sub


def expander(rows, title):
    """A row that opens and closes the rows below it, as libadwaita's ExpanderRow: title and a summary left, a
    chevron where the i buttons stand. Closed on every open; returns (body, summary) to fill and keep current."""
    head = Gtk.Button(css_classes=['voice-row', 'voice-expander'])
    line = Gtk.Box(spacing=16)
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
    text.append(voice.label(title, 'voice-row-title'))
    summary = voice.label('', 'voice-row-sub', wrap=True)
    summary.set_max_width_chars(34)
    text.append(summary)
    line.append(text)
    chevron = Gtk.Image(icon_name='go-next-symbolic', css_classes=['voice-chevron'])
    chevron.set_valign(Gtk.Align.CENTER)
    head.set_cursor_from_name('pointer')
    line.append(chevron)
    head.set_child(line)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-expander-body'])
    revealer = Gtk.Revealer(child=body, transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                            transition_duration=180)
    head.update_property([Gtk.AccessibleProperty.LABEL], [title])
    # Screen readers hear the summary too, kept current whenever it changes.
    summary.connect('notify::label', lambda label, _p: head.update_property(
        [Gtk.AccessibleProperty.DESCRIPTION], [label.get_label()]))
    # EXPANDED is 'boolean or undefined': GTK reads it as an int (-1 undefined), a Python bool warns.
    head.update_state([Gtk.AccessibleState.EXPANDED], [0])

    def toggle(_button):
        opened = not revealer.get_reveal_child()
        revealer.set_reveal_child(opened)
        chevron.set_from_icon_name('go-down-symbolic' if opened else 'go-next-symbolic')
        head.update_state([Gtk.AccessibleState.EXPANDED], [int(opened)])

    head.connect('clicked', toggle)
    rows.append(head)
    rows.append(revealer)
    return body, summary


def info_button(tooltip):
    """i button with the info card popover, as next to the model. Returns (button, card)."""
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=['voice-info-card'])
    card.set_size_request(INFO_WIDTH, -1)
    popover = Gtk.Popover(child=card, css_classes=['voice-info'], has_arrow=False)
    glyph = Gtk.Label(label='i', css_classes=['voice-info-glyph'], halign=Gtk.Align.CENTER, hexpand=True, xalign=0.5)
    button = Gtk.MenuButton(child=glyph, popover=popover, css_classes=['voice-icon'])
    button.set_tooltip_text(tooltip)
    return button, card


def field_button(text):
    """A button in the right column that looks like the drop-downs there: same text colour, size and alignment."""
    button = Gtk.Button(label=text, css_classes=['voice-field'])
    button.get_child().set_xalign(0)
    return button


def fill_info(card, title, note, facts=(), foot=None):
    """Info card content: title, one-line advice, the facts as an aligned label/value grid, an optional foot."""
    while (child := card.get_first_child()) is not None:
        card.remove(child)
    for text, style in ((title, 'voice-info-title'), (note, 'voice-info-note')):
        widget = voice.label(text, style, wrap=True)
        widget.set_max_width_chars(40)  # a wrapping label asks for its full length otherwise
        card.append(widget)
    if facts:
        grid = Gtk.Grid(column_spacing=16, row_spacing=8, css_classes=['voice-info-facts'])
        for index, (key, value) in enumerate(facts):
            name = voice.label(key, 'voice-info-key')
            name.set_valign(Gtk.Align.START)
            grid.attach(name, 0, index, 1, 1)
            text = voice.label(value, 'voice-info-value', wrap=True)
            text.set_max_width_chars(28)
            text.set_hexpand(True)
            grid.attach(text, 1, index, 1, 1)
        card.append(grid)
    if foot:
        widget = voice.label(foot, 'voice-info-foot', wrap=True)
        widget.set_max_width_chars(40)
        card.append(widget)


class VoiceMeter:
    """Absolute level for the microphone test: what the bar shows is what the microphone delivers.

    Fixed dB scale (no auto gain), voice RMS after a 100 Hz high-pass, a noise gate a few dB above the
    measured room noise, and meter ballistics (fast rise, slow fall) so speech reads as one smooth motion."""
    FLOOR_DB = -60.0  # empty bar
    TOP_DB = -9.0  # full bar: loud speech close to the microphone
    GATE_DB = 6.0  # dB above room noise that still counts as silence
    RISE = 0.7  # per 25 ms frame: reaches a syllable within ~50 ms
    FALL = 0.22  # per 25 ms frame: falls within ~200 ms, quick but no flicker between words
    HOLD_FRAMES = 32  # peak marker stays 0.8 s
    NOISE_RISE = 0.05  # dB per 25 ms frame the room-noise estimate may climb

    def __init__(self):
        self.reset()

    def reset(self):
        self.level = 0.0
        self.peak = 0.0
        self.hold = 0
        self.history = []
        self.noise = self.FLOOR_DB

    def push(self, voice_db):
        """One 25 ms frame (voice RMS dBFS); returns the shown level 0..1."""
        self.history = (self.history + [voice_db])[-120:]  # 3 s
        ordered = sorted(self.history)
        if len(ordered) < 20:
            self.noise = ordered[0]  # first 0.5 s: the quietest frame is the best room-noise guess
        else:
            quiet = ordered[len(ordered) // 10]
            # Falls at once, rises only 2 dB/s: three seconds of speech without a pause must not turn into
            # "room noise" and empty the bar.
            self.noise = quiet if quiet < self.noise else min(quiet, self.noise + self.NOISE_RISE)
        target = 0.0
        if voice_db >= max(self.noise + self.GATE_DB, self.FLOOR_DB):
            target = min(1.0, (voice_db - self.FLOOR_DB) / (self.TOP_DB - self.FLOOR_DB))
        self.level += (target - self.level) * (self.RISE if target > self.level else self.FALL)
        if self.level >= self.peak:
            self.peak, self.hold = self.level, self.HOLD_FRAMES
        elif self.hold:
            self.hold -= 1
        else:
            self.peak = max(self.level, self.peak - 0.03)
        return self.level


CLIP_DB = -0.5  # only real clipping counts; normal plosives (p, t, k) peak a few dB below


QUIET_DB = -45.0  # voice RMS below this at its loudest: too quiet for reliable recognition


def verdict(peak_db, voice_db, noise_db):
    """Traffic light (text, colour) for the last 1.5 s: loudest sample peak (clipping, mute) and loudest
    voice RMS (speech present, loud enough), both compared on the same scale the bar shows."""
    if peak_db < voice.MUTED_DB:
        return t('test.muted'), 'red'
    if voice_db < noise_db + VoiceMeter.GATE_DB:
        return t('test.speak'), 'idle'
    if peak_db >= CLIP_DB:
        return t('test.clipping'), 'red'
    if voice_db < QUIET_DB:
        return t('test.quiet'), 'amber'
    return t('test.good'), 'green'


MODIFIER_KEYS = {getattr(Gdk, f'KEY_{name}') for name in (
    'Control_L', 'Control_R', 'Shift_L', 'Shift_R', 'Alt_L', 'Alt_R', 'Meta_L', 'Meta_R', 'Super_L', 'Super_R',
    'ISO_Level3_Shift', 'Hyper_L', 'Hyper_R', 'Caps_Lock', 'Num_Lock')}
KEY_MODS = (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK
            | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK)


def key_name(keys, keyval, code, mods):
    """hotkey name for a key press, e.g. 'super+space', from the key's unshifted symbol, or None."""
    names = set()
    if mods & Gdk.ModifierType.CONTROL_MASK:
        names.add('ctrl')
    if mods & Gdk.ModifierType.SHIFT_MASK:
        names.add('shift')
    if mods & Gdk.ModifierType.ALT_MASK:
        names.add('alt')
    if mods & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK):
        names.add('super')
    base = keyval
    try:
        group = keys.get_group() if keys.get_current_event() is not None else 0
        found = keys.get_widget().get_display().translate_key(code, 0, group)
        if found and found[0]:
            base = found[1]
    except (AttributeError, TypeError):
        pass
    char = chr(Gdk.keyval_to_unicode(Gdk.keyval_to_lower(base)) or 0)
    key = 'space' if char == ' ' else char if char.isascii() and char.isalnum() else None
    return hotkey.name_of(names, key.lower()) if key else None


def key_label(name):
    """Key name as it is printed on the keyboard, in the interface language; 'none' for no extra key."""
    return keytest.label(name) if name else t('key.none')


class DictionaryWindow:
    """Add and remove dictionary entries. Every change re-reads the file first, so edits made in an editor in
    the meantime stay; comments and invalid lines are kept as they are."""

    def __init__(self, settings):
        self.settings = settings
        self.window = Gtk.Window(title=t('dict.title'), modal=True, transient_for=settings.window,
                                 resizable=False, css_classes=['voice-window'])
        voice.frame(self.window)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key)
        self.window.add_controller(keys)
        self.window.connect('notify::is-active', lambda *_: self.window.is_active() and self.reload())
        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-surface'])
        surface.set_size_request(520, -1)
        self.window.set_child(Gtk.WindowHandle(child=surface))
        header = Gtk.Box(spacing=8, css_classes=['voice-header'])
        title = voice.label(t('dict.title'), 'voice-dialog-title')
        title.set_hexpand(True)
        header.append(title)
        header.append(voice.close_button(self.close))
        surface.append(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for edge, size in (('top', 16), ('bottom', 20), ('start', 20), ('end', 20)):
            getattr(box, f'set_margin_{edge}')(size)
        surface.append(box)
        explain = voice.label(t('dict.explain'), 'voice-row-sub', wrap=True)
        explain.set_max_width_chars(68)
        explain.set_margin_bottom(16)
        box.append(explain)

        rows = group(box, t('dict.add_title'))
        self.heard = Gtk.Entry(placeholder_text=t('dict.heard'), max_length=dictionary.MAX_SIDE, hexpand=True)
        self.word = Gtk.Entry(placeholder_text=t('dict.word'), max_length=dictionary.MAX_SIDE, hexpand=True)
        self.heard.connect('activate', lambda *_: self.word.grab_focus())
        self.word.connect('activate', lambda *_: self.add())
        arrow = voice.label('→', 'voice-arrow')
        add = Gtk.Button(label=t('dict.add'), css_classes=['voice-primary'])
        add.connect('clicked', lambda *_: self.add())
        line = Gtk.Box(spacing=8, css_classes=['voice-row'])
        for widget in (self.heard, arrow, self.word, add):
            widget.set_valign(Gtk.Align.CENTER)
            line.append(widget)
        rows.append(line)

        box.append(voice.label(t('dict.entries'), 'voice-group-title'))
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-group'])
        self.scroll = Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True, max_content_height=280)
        box.append(self.scroll)
        footer = Gtk.Box(spacing=12, margin_top=16)
        self.status = voice.label('', 'voice-row-sub', wrap=True)
        self.status.set_hexpand(True)
        footer.append(self.status)
        open_file = Gtk.Button(label=t('dict.open_file'))
        open_file.connect('clicked', lambda *_: self.open_file())
        footer.append(open_file)
        box.append(footer)
        self.words = dictionary.Dictionary()
        self.reload()

    def present(self):
        self.window.present()
        voice.point_at_controls(self.window)
        self.heard.grab_focus()

    def key(self, _keys, key, _code, _mods):
        if key == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def reload(self, words=None, status=None):
        if words is None:
            try:
                words = dictionary.Dictionary(dictionary.read())
            except dictionary.DictionaryError as exc:
                words, status = dictionary.Dictionary(), t(exc.args[0])
        self.words = words
        while (child := self.list.get_first_child()) is not None:
            self.list.remove(child)
        if not words.entries:
            empty = Gtk.Box(css_classes=['voice-row'])
            empty.append(voice.label(t('dict.empty'), 'voice-row-sub'))
            self.list.append(empty)
        for index, heard, word in words.entries:
            line = Gtk.Box(spacing=12, css_classes=['voice-row'])
            text = voice.label(f'{heard}  →  {word}' if heard else word, 'voice-row-title')
            text.set_ellipsize(Pango.EllipsizeMode.END)
            text.set_hexpand(True)
            line.append(text)
            if heard is None:
                line.append(voice.label(t('dict.hint_only'), 'voice-row-sub'))
            line.append(voice.icon_button('user-trash-symbolic', t('dict.remove'),
                                          lambda i=index: self.remove(i)))
            self.list.append(line)
        if status is None:
            status = t('dict.invalid_lines', lines=', '.join(map(str, words.invalid[:5]))) if words.invalid else ''
        self.status.set_text(status)
        voice.point_at_controls(self.list)
        self.settings.show_dictionary_summary(words)

    def add(self):
        try:
            words = dictionary.add(self.heard.get_text(), self.word.get_text())
        except dictionary.DictionaryError as exc:
            self.status.set_text(t(exc.args[0]))
            return
        except OSError:
            self.status.set_text(t('dict.unwritable'))
            return
        self.heard.set_text('')
        self.word.set_text('')
        self.heard.grab_focus()
        self.reload(words)

    def remove(self, index):
        try:
            words = dictionary.remove(index, self.words.lines[index])
        except (dictionary.DictionaryError, OSError):
            words = None
        if words is None:
            self.reload(status=t('dict.changed'))  # changed outside meanwhile: show the file as it is now
            return
        self.reload(words)

    def open_file(self):
        try:
            dictionary.ensure()
        except (dictionary.DictionaryError, OSError):
            self.status.set_text(t('dict.unwritable'))
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(dictionary.PATH)))
        launcher.launch(self.window, None, self.opened)

    def opened(self, launcher, result):
        try:
            launcher.launch_finish(result)
        except GLib.Error:
            self.status.set_text(t('dict.no_editor', path=str(dictionary.PATH)))

    def close(self, *_):
        self.window.destroy()
        return True


class SettingsWindow:
    def __init__(self, main):
        self.main = main
        self.settings = voice.load_settings()
        self.audio = None
        self.test_started = 0.0
        self.peaks = []
        self.level = 0.0
        self.light = 'idle'
        self.meter = VoiceMeter()
        self.pacer = voice.FramePacer()
        layered = getattr(main, 'layered', False)
        # A layer surface cannot be a dialog parent; then the main layer hides while settings are open.
        self.window = Gtk.Window(title=t('settings.window'), modal=not layered,
                                 transient_for=None if layered else main.window,
                                 resizable=False, css_classes=['voice-window'])
        voice.frame(self.window)
        self.window.connect('close-request', self.close)
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self.key)
        self.window.add_controller(keys)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-surface'])
        surface.set_size_request(560, -1)
        self.window.set_child(Gtk.WindowHandle(child=surface))
        header = Gtk.Box(spacing=8, css_classes=['voice-header'])
        title = voice.label(t('settings.title'), 'voice-dialog-title')
        title.set_hexpand(True)
        header.append(title)
        header.append(voice.close_button(self.close))
        surface.append(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        for edge, size in (('top', 16), ('bottom', 20), ('start', 20), ('end', 20)):
            getattr(box, f'set_margin_{edge}')(size)
        scroll = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, propagate_natural_width=False,
                                    min_content_width=560, max_content_width=560,
                                    max_content_height=SCROLL_HEIGHT)
        surface.append(scroll)

        # Input
        rows = group(box, t('group.input'))
        self.inventory = audio_inventory()
        self.mic_choices = []
        self.mic_model = Gtk.StringList()
        self.mic = Gtk.DropDown(model=self.mic_model)
        self.mic.set_factory(ellipsized_factory())
        plain = Gtk.SignalListItemFactory()  # the open list shows full names
        plain.connect('setup', lambda _f, item: item.set_child(Gtk.Label(xalign=0)))
        plain.connect('bind', lambda _f, item: item.get_child().set_text(item.get_item().get_string()))
        self.mic.set_list_factory(plain)
        self.updating_mics = False
        self.fill_microphones()
        self.mic.connect('notify::selected', self.mic_changed)
        _line, self.mic_now = row(rows, t('row.microphone'), '', self.mic)
        self.bars = Gtk.DrawingArea(content_height=14, valign=Gtk.Align.CENTER)
        self.shown_level = 0.0  # what the meter draws; follows self.level every display frame
        self.animating = None  # tick callback id while the drawn level glides; none at rest (no idle frames)
        self.bars.set_draw_func(self.draw_bars)
        self.bars.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.level')])
        self.test_button = Gtk.ToggleButton(label=t('test.start'), css_classes=['voice-test'])
        self.test_button.set_size_request(TEST_BUTTON_WIDTH, -1)
        self.test_button.connect('toggled', self.test_toggled)
        _line, self.verdict = row(rows, t('row.level'), t('test.idle'), self.bars, self.test_button)

        # Recognition
        rows = group(box, t('group.recognition'))
        options = engine_options(self.settings)
        self.models = installed_models()
        labels = [model_label(m) for m in self.models]
        if not self.models:
            labels = [t('model.none')]
        self.model = Gtk.DropDown(model=Gtk.StringList.new(labels))
        self.model.set_factory(ellipsized_factory())
        self.model.set_sensitive(bool(self.models))
        if options['model'] in self.models:
            self.model.set_selected(self.models.index(options['model']))
        self.model.connect('notify::selected', self.model_changed)
        self.info, self.info_card = info_button(t('model.info_tip'))
        _line, self.model_sub = row(rows, t('row.model'), '', self.model, self.info)
        self.show_model_info()
        hw = hardware(refresh=True)  # re-read on every open: a new card or driver shows up at once
        gpu_ok = hw.gpu_ready is not None
        self.gpu = Gtk.Switch(active=options['gpu'] and gpu_ok, sensitive=gpu_ok)
        self.gpu.update_property([Gtk.AccessibleProperty.LABEL], [t('row.gpu')])
        self.gpu.connect('notify::active', self.gpu_changed)
        self.hw = hw
        hardware_rows, self.hardware_sub = expander(rows, t('row.hardware'))
        row(hardware_rows, t('row.gpu'), gpu_subtitle(hw), self.gpu)
        self.threads = Gtk.SpinButton.new_with_range(1, hw.usable_threads, 1)
        self.threads.set_value(min(options['threads'], hw.usable_threads))
        self.threads.set_tooltip_text(t('sub.cores', threads=hw.usable_threads))
        self.threads.update_property([Gtk.AccessibleProperty.LABEL], [t('sub.cores', threads=hw.usable_threads)])
        self.threads.connect('value-changed', self.threads_changed)
        cpu = hw.cpu.split(' w/ ')[0]  # 'AMD Ryzen 7 7840U w/ Radeon 780M': the GPU has its own row
        row(hardware_rows, t('row.cpu'), f"{cpu}\n{t('sub.cpu', cores=hw.cores, threads=hw.threads)}", self.threads)
        self.threads.set_visible(not self.gpu.get_active())  # thread count only matters without the GPU
        self.show_hardware()

        # Controls
        rows = group(box, t('group.controls'))
        self.mode_keys = list(voice.MODES)
        self.mode = Gtk.DropDown.new_from_strings([t(key) for key in voice.MODES.values()])
        self.mode.set_selected(self.mode_keys.index(main.space_mode))
        self.mode.connect('notify::selected', self.mode_changed)
        _line, self.mode_sub = row(rows, t('row.space'), t(SPACE_SUB[main.space_mode]), self.mode)
        self.right_ctrl = Gtk.Switch(active=voice.right_ctrl_dictation(self.settings))
        self.right_ctrl.update_property([Gtk.AccessibleProperty.LABEL], [t('row.right_ctrl')])
        self.right_ctrl.connect('notify::active', self.right_ctrl_changed)
        self.right_ctrl_info, self.right_ctrl_card = info_button(t('info.right_ctrl.tip'))
        fill_info(self.right_ctrl_card, t('row.right_ctrl'), t('info.right_ctrl.note'),
                  [(t(f'info.right_ctrl.{k}'), t(f'info.right_ctrl.{k}.text')) for k in ('tap', 'hold', 'guard')])
        row(rows, t('row.right_ctrl'), t('sub.right_ctrl'), self.right_ctrl, self.right_ctrl_info)
        self.view = Gtk.DropDown.new_from_strings([t(f'view.{view}') for view in voice.VIEWS])
        start = self.settings.get('start_view')
        self.view.set_selected(voice.VIEWS.index(start if start in voice.VIEWS else voice.VIEWS[0]))
        self.view.connect('notify::selected', self.view_changed)
        row(rows, t('row.view'), t('sub.view'), self.view)
        if layered:  # a normal window (no gtk4-layer-shell) is placed by the desktop, not by Whisptastic
            self.placement = Gtk.DropDown.new_from_strings([t(f'pos.{key}') for key in voice.PLACEMENTS])
            self.placement.set_selected(voice.PLACEMENTS.index(main.placement))
            self.placement.connect('notify::selected', self.placement_changed)
            _line, self.placement_sub = row(rows, t('row.position'), t(f'sub.pos.{main.placement}'),
                                            self.placement)

        self.key_button = field_button(key_label(hotkey.configured(self.settings)))
        self.key_button.connect('clicked', lambda *_: self.record_key())
        self.key_button.set_tooltip_text(t('key.restart_pi'))
        self.recording_key = False
        self.key_info, card = info_button(t('info.key.tip'))
        fill_info(card, t('row.key'), t('info.key.note'),
                  [(t(f'info.key.{k}'), t(f'info.key.{k}.text')) for k in ('change', 'refused', 'meta', 'agents')])
        _line, self.key_sub = row(rows, t('row.key'), '', self.key_button, self.key_info)
        self.show_key_notes()
        self.dict_button = field_button(t('dict.edit'))
        self.dict_button.connect('clicked', lambda *_: DictionaryWindow(self).present())
        self.dict_info, card = info_button(t('info.dict.tip'))
        fill_info(card, t('row.dictionary'), t('info.dict.note'),
                  [(t(f'info.dict.{k}'), t(f'info.dict.{k}.text')) for k in ('word', 'rule', 'case', 'limits')],
                  t('info.dict.file', path='~/.config/whisptastic/dictionary.txt'))
        _line, self.dict_sub = row(rows, t('row.dictionary'), '', self.dict_button, self.dict_info)
        self.show_dictionary_summary()
        self.symbols = Gtk.Switch(active=voice.spoken_symbols(self.settings))
        self.symbols.update_property([Gtk.AccessibleProperty.LABEL], [t('row.symbols')])
        self.symbols.connect('notify::active', lambda switch, _param: self.save(spoken_symbols=switch.get_active()))
        self.symbols_info, card = info_button(t('info.symbols.tip'))
        fill_info(card, t('row.symbols'), t('info.symbols.note'),  # one line per sign, only the names to say
                  [(sign, ', '.join(names)) for sign, names, _variants in dictionary.SYMBOL_NAMES],
                  t('info.symbols.foot'))
        row(rows, t('row.symbols'), t('sub.symbols'), self.symbols, self.symbols_info)

        # General
        rows = group(box, t('group.general'))
        self.language = Gtk.DropDown.new_from_strings([t(f'lang.{code}') for code in i18n.CHOICES])
        self.language.set_selected(i18n.CHOICES.index(i18n.configured()))
        self.language.connect('notify::selected', self.language_changed)
        row(rows, t('row.language'), t('sub.language'), self.language)
        self.player = sound.Player()
        self.sound = Gtk.DropDown.new_from_strings([t(f'sound.{key}') for key in sound.CHOICES])
        self.sound.set_selected(sound.CHOICES.index(sound.choice(self.settings)))
        self.sound.connect('notify::selected', self.sound_changed)
        self.sound_preview = voice.icon_button('media-playback-start-symbolic', t('tip.sound_preview'),
                                               lambda: self.player.play(self.sound_choice()))
        self.sound_info, self.sound_card = info_button(t('info.sound.tip'))
        fill_info(self.sound_card, t('row.error_sound'), t('info.sound.note'),
                  [(t('info.sound.when'), t('info.sound.when.text', seconds=FAIL_SECONDS)),
                   (t('info.sound.source'), t('info.sound.source.text')),
                   (t('info.sound.license'), t('info.sound.license.text'))])
        row(rows, t('row.error_sound'), t('sub.error_sound'), self.sound, self.sound_preview, self.sound_info)
        self.sound_preview.set_sensitive(self.sound_choice() != 'off')
        self.show_current_microphone()
        self.timer = GLib.timeout_add(25, self.tick)  # one meter frame per tick
        self.device_timer = GLib.timeout_add(DEVICE_POLL_MS, self.poll_devices)

    def present(self):
        self.window.present()
        # GTK focuses the first field on open; nothing should look selected until the user acts.
        GLib.idle_add(lambda: self.window.set_focus(None) or False)

    def save(self, **changes):
        self.settings.update(changes)
        voice.save_settings(**changes)

    def model_changed(self, *_):
        if not self.models:
            return
        self.save(model=self.models[self.model.get_selected()])
        self.show_model_info()

    def show_model_info(self):
        """Info card: name, one-line advice, then the facts as an aligned label/value grid."""
        while (child := self.info_card.get_first_child()) is not None:
            self.info_card.remove(child)
        if not self.models:
            self.model_sub.set_text(t('model.none'))
            self.info_card.append(voice.label(t('model.none_info'), 'voice-info-note', wrap=True))
            return
        entry = CATALOG_BY_FILE[self.models[self.model.get_selected()]]
        self.model_sub.set_text(t('sub.local_model', name=entry['name']))
        wer = entry.get('wer')
        facts = ((t('model.fact.languages'), t(entry['languages'])),
                 (t('model.fact.errors'), t('model.errors.measured', value=number(wer)) if wer is not None
                  else t('model.errors.unmeasured')),
                 (t('model.fact.speed'), t(entry['speed'])),
                 (t('model.fact.size'), f"{number(entry['bytes'] / 1e6, 0)} MB"))
        fill_info(self.info_card, f"{entry['name']} · {t(entry['variant'])}", t(entry['note']), facts,
                  t('model.more'))

    def fill_microphones(self):
        """(Re)build the device list from PipeWire, keeping the saved choice selected."""
        current = self.settings.get('microphone', 'auto')
        choices, titles = microphone_choices(self.settings, self.inventory)
        self.updating_mics = True
        try:
            self.mic_choices = choices
            self.mic_model.splice(0, self.mic_model.get_n_items(), titles)
            self.mic.set_selected(choices.index(current))
        finally:
            self.updating_mics = False

    def show_current_microphone(self):
        try:
            mic, note = resolve_microphone(self.mic_choices[self.mic.get_selected()], self.inventory)
        except VoiceError as exc:
            self.mic_now.set_text(str(exc))
            return None
        lines = [t('sub.follows_default') if self.mic_choices[self.mic.get_selected()] == 'auto'
                 else t('sub.active', title=mic.title)]
        if note:
            lines.append(note)  # a fallback microphone must stay visible
        self.mic_now.set_text('\n'.join(lines))
        # Bluetooth details only on demand; a small marker shows that there is something to read.
        headsets = '\n'.join(f'Bluetooth: {item}' for item in self.inventory.idle_headsets)
        self.mic_now.set_tooltip_text(headsets or None)
        if headsets:
            self.mic_now.set_text(self.mic_now.get_text() + t('sub.bluetooth'))
        return mic.name

    def poll_devices(self):
        inventory = audio_inventory()
        changed = (inventory.microphones != self.inventory.microphones or inventory.default != self.inventory.default
                   or inventory.idle_headsets != self.inventory.idle_headsets)
        if changed:
            self.inventory = inventory
            self.fill_microphones()
            self.show_current_microphone()
        return True

    def mic_changed(self, *_):
        if self.updating_mics:
            return
        choice = self.mic_choices[self.mic.get_selected()]
        mic = self.inventory.find(choice)
        self.save(microphone=choice, **({'microphone_title': mic.title} if mic else {}))
        self.show_current_microphone()
        if self.test_button.get_active():
            self.start_test()  # restart on the new device, the button stays pressed

    def mode_changed(self, *_):
        mode = self.mode_keys[self.mode.get_selected()]
        self.main.mode_buttons[mode].set_active(True)
        self.mode_sub.set_text(t(SPACE_SUB[mode]))

    def right_ctrl_changed(self, switch, _param):
        active = switch.get_active()
        self.save(right_ctrl_dictation=active)
        self.main.set_right_ctrl_enabled(active)

    def view_changed(self, *_):
        self.save(start_view=voice.VIEWS[self.view.get_selected()])

    def placement_changed(self, *_):
        """Applies when the main window shows again (it is hidden while the settings are open)."""
        placement = voice.PLACEMENTS[self.placement.get_selected()]
        self.main.placement = placement
        self.placement_sub.set_text(t(f'sub.pos.{placement}'))
        self.save(placement=placement)

    def language_changed(self, *_):
        """Switch the interface language at once: main window live, this window is rebuilt in place."""
        choice = i18n.CHOICES[self.language.get_selected()]
        self.save(ui_language=choice)
        self.main.set_language(i18n.resolve(choice))
        GLib.idle_add(self.reopen)

    def reopen(self):
        """Rebuild in the new language without flashing the main layer in between."""
        can_reopen = self.main.state == 'pause' and self.main.pending_action is None
        self.close(show_main=not can_reopen)
        if can_reopen:
            self.main.open_settings()
        return False

    def sound_choice(self):
        return sound.CHOICES[self.sound.get_selected()]

    def sound_changed(self, *_):
        self.save(error_sound=self.sound_choice())
        self.sound_preview.set_sensitive(self.sound_choice() != 'off')

    def gpu_changed(self, switch, _param):
        self.save(gpu=switch.get_active())
        self.threads.set_visible(not switch.get_active())
        self.show_hardware()

    def threads_changed(self, button):
        self.save(threads=int(button.get_value()))
        self.show_hardware()

    def show_hardware(self):
        """The closed hardware row still shows the chosen hardware."""
        if self.gpu.get_active():
            text = t('sub.hardware_gpu', gpu=self.hw.gpu_ready)
        else:
            text = t('sub.hardware_cpu', threads=int(self.threads.get_value()))
        self.hardware_sub.set_text(text)

    def test_toggled(self, button):
        if button.get_active():
            self.start_test()
        else:
            self.stop_test()

    def start_test(self):
        self.close_test_audio()  # never leave an earlier recorder running
        target = self.show_current_microphone()
        if target is None:
            self.test_button.set_active(False)
            return
        try:
            self.audio = Audio(self.main.runtime)
            self.audio.start(target)
        except (VoiceError, OSError) as exc:
            self.stop_test(str(exc) if isinstance(exc, VoiceError) else t('test.failed'))
            return
        self.test_started = time.monotonic()
        self.peaks.clear()
        self.meter.reset()
        self.pacer = voice.FramePacer()
        self.test_button.set_label(t('test.stop'))
        self.verdict.set_text(t('test.speak'))

    def close_test_audio(self):
        if self.audio is not None:
            audio, self.audio = self.audio, None
            try:
                audio.close()  # kills the recorder, the nameless audio file disappears with its descriptor
            except VoiceError:
                pass

    def stop_test(self, message=None):
        self.close_test_audio()
        self.test_button.set_label(t('test.start'))
        if self.test_button.get_active():
            self.test_button.set_active(False)
        self.verdict.set_text(message or t('test.idle'))
        self.level = 0.0
        self.glide()
        self.show_light('idle')

    def show_light(self, colour):
        self.light = colour
        self.bars.queue_draw()

    def draw_bars(self, _area, cr, width, height):
        """Segmented level meter drawn strictly from the 5-token palette (zero gradients)."""
        palette = voice.PALETTE[voice.theme()]
        lit_colour = {
            'green': palette['accent'],
            'amber': palette['ink'],
            'red': palette['signal'],
            'idle': palette['accent'],
        }[self.light]
        lit_scale = 0.72 if self.light == 'amber' else 1.0
        active = self.audio is not None
        filled = self.shown_level * METER_SEGMENTS if active else 0.0
        hold = math.ceil(self.meter.peak * METER_SEGMENTS - 0.15) - 1 if active else -1
        step = (width + 2) / METER_SEGMENTS  # the last segment ends flush with the right edge
        for i in range(METER_SEGMENTS):
            # The segment the level is inside lights in proportion, so the edge glides instead of jumping.
            share = 1.0 if i == hold else min(1.0, max(0.0, filled - i))
            cr.set_source_rgba(*palette['ink'], 0.14)
            x, w, r = i * step, step - 2, 1.0
            self.segment(cr, x, w, height, r)
            if share > 0:
                cr.set_source_rgba(*lit_colour, share * lit_scale)
                self.segment(cr, x, w, height, r)

    @staticmethod
    def segment(cr, x, w, height, r):
        cr.new_sub_path()
        cr.arc(x + w - r, r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, height - r, r, 0, math.pi / 2)
        cr.arc(x + r, height - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.fill()

    def glide(self):
        """Start gliding the drawn level towards self.level (no-op while it already glides)."""
        if self.animating is None:
            self.animating = self.bars.add_tick_callback(self.animate_bars)

    def animate_bars(self, _widget, _clock):
        """Each display frame: move the drawn level part of the way to the measured one (60-144 Hz instead
        of the 40 Hz level frames). Stops at rest, so an idle window draws nothing."""
        target = self.level if self.audio is not None else 0.0
        if abs(target - self.shown_level) > 0.002:
            self.shown_level += (target - self.shown_level) * METER_SMOOTH
        else:
            self.shown_level = target
            self.animating = None
        self.bars.queue_draw()
        return GLib.SOURCE_CONTINUE if self.animating is not None else GLib.SOURCE_REMOVE

    def tick(self):
        if self.audio is None:
            return True
        try:
            self.audio.check_capture()
            frames = self.audio.frames()
        except (VoiceError, OSError) as exc:
            self.stop_test(str(exc) if isinstance(exc, VoiceError) else t('test.aborted'))
            return True
        now = time.monotonic()
        self.pacer.add(frames or [], now)
        shown = self.pacer.take(now)
        for peak_db, voice_db in shown:
            self.level = self.meter.push(voice_db)
            self.peaks = (self.peaks + [(peak_db, voice_db)])[-60:]  # 1.5 s of 25 ms frames
        if shown:
            self.glide()
            text, colour = verdict(max(p for p, _v in self.peaks), max(v for _p, v in self.peaks),
                                   self.meter.noise)
            if now - self.test_started > 0.6:
                self.verdict.set_text(text)
                self.show_light(colour)
        if now - self.test_started > TEST_SECONDS:
            self.stop_test(t('test.ended', seconds=TEST_SECONDS))
        return True

    def key(self, keys, key, code, mods):
        if self.recording_key:
            return self.take_key(keys, key, code, mods)
        if key == voice.Gdk.KEY_Escape:
            self.close()
            return True
        return False

    # extra dictation key
    def record_key(self):
        self.recording_key = True
        self.key_button.set_label(t('key.press'))
        self.key_sub.set_text(t('sub.key_recording'))

    def take_key(self, keys, key, code, mods):
        if key in MODIFIER_KEYS:
            return True  # wait for the key that comes with the modifiers
        if key == Gdk.KEY_Escape and not mods & KEY_MODS:
            self.end_key_recording()
            return True
        if key in (Gdk.KEY_BackSpace, Gdk.KEY_Delete) and not mods & KEY_MODS:
            self.end_key_recording('')  # no extra key, Ctrl+Alt+V alone
            return True
        name = key_name(keys, key, code, mods)
        why = hotkey.problem(name) if name else 'key.invalid'
        if why:
            self.end_key_recording()
            self.key_sub.set_text(t(why, name=key_label(name) if name else '?'))
            return True
        self.end_key_recording(name)
        return True

    def end_key_recording(self, name=None):
        self.recording_key = False
        if name is not None:
            self.save(dictation_key=name)
        self.key_button.set_label(key_label(hotkey.configured(self.settings)))
        self.show_key_notes()

    def show_key_notes(self):
        """Subtitle: Ctrl+Alt+V always works; warnings for the extra key. The desktop is asked in a thread."""
        name = hotkey.configured(self.settings)
        notes = [t('sub.key', fixed=key_label(hotkey.FIXED))]
        if name:
            mods, letter = hotkey.parse(name)
            if hotkey.legacy(mods, letter) is None:
                notes.append(t('key.warn_kitty'))
            if len(mods) == 1 and mods & {'ctrl', 'alt'}:
                notes.append(t('key.warn_common'))
        self.key_sub.set_text(' · '.join(notes))
        if name:
            def ask():
                owner = hotkey.desktop_owner(name)
                if owner:
                    GLib.idle_add(self.show_desktop_owner, name, owner)
            threading.Thread(target=ask, daemon=True).start()

    def show_desktop_owner(self, name, owner):
        if name == hotkey.configured(self.settings) and not self.recording_key and self.window.get_visible():
            self.key_sub.set_text(t('key.warn_desktop', owner=owner) + ' · ' + self.key_sub.get_text())
        return False

    def show_dictionary_summary(self, words=None):
        if words is None:
            try:
                words = dictionary.Dictionary(dictionary.read())
            except dictionary.DictionaryError as exc:
                self.dict_sub.set_text(t(exc.args[0]))
                return
        count = len(words.entries)
        text = t('sub.dictionary.0') if not count else t('sub.dictionary.1') if count == 1 else \
            t('sub.dictionary.n', count=count)
        if words.invalid:
            text += ' · ' + t('dict.invalid_lines', lines=', '.join(map(str, words.invalid[:5])))
        self.dict_sub.set_text(text)

    def close(self, *_, show_main=True):
        self.stop_test()
        if self.animating is not None:  # the window goes away: no frame callback may outlive it
            self.bars.remove_tick_callback(self.animating)
            self.animating = None
        for attr in ('timer', 'device_timer'):
            if getattr(self, attr):
                GLib.source_remove(getattr(self, attr))
                setattr(self, attr, 0)
        self.window.destroy()
        try:
            self.main.microphone()
        except VoiceError as exc:
            self.main.detail.set_text(str(exc))
        if show_main and not self.main.window.get_visible() and self.main.state != 'closed':
            self.main.window.set_visible(True)
        return True
