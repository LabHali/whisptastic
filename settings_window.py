"""Whisptastic settings: microphone choice with a local live test, recognition model, GPU, threads, Space mode.

The microphone test uses the same network-less recorder sandbox as dictation. Its audio lives only in
a nameless O_TMPFILE in the private tmpfs and is dropped when the test stops or the window closes.
"""
import math
import os
import time

from gi.repository import GLib, Gtk, Pango

from i18n import t
import i18n
from backend import (Audio, ENGINES, MODELS, gpu_available, VoiceError, engine_options,
                     audio_inventory, display_text, resolve_microphone)
import voice

TEST_SECONDS = 30
DEVICE_POLL_MS = 2000  # re-read the PipeWire device list (metadata only) while settings are open
# Only models worth choosing. Whisper small (19.2 % word errors) and large-v3-turbo (11.5 %, ten times
# slower) lost the measurement and are not offered; settings.json can still name them.
MODEL_LABELS = {  # i18n keys
    'ggml-parakeet-tdt-0.6b-v3-q4_k.bin': 'model.compact',
    'ggml-parakeet-tdt-0.6b-v3-q8_0.bin': 'model.precise',
}
MODEL_INFO = {
    'ggml-parakeet-tdt-0.6b-v3-q4_k.bin': 'model.info.compact',
    'ggml-parakeet-tdt-0.6b-v3-q8_0.bin': 'model.info.precise',
}


DROPDOWN_WIDTH = 250  # every field in the right column has the same width
SPACE_SUB = {'pause': 'sub.pause', 'tap': 'sub.tap', 'hold': 'sub.hold'}  # i18n keys
METER_SEGMENTS = 10


def ellipsized_factory(chars):
    """DropDown button factory: long device names end in … instead of widening the column."""
    factory = Gtk.SignalListItemFactory()
    factory.connect('setup', lambda _f, item: item.set_child(
        Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=chars, width_chars=chars)))
    factory.connect('bind', lambda _f, item: item.get_child().set_text(item.get_item().get_string()))
    return factory


def group(box, title):
    box.append(voice.label(title, 'voice-group-title'))
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=['voice-group'])
    box.append(rows)
    return rows


def row(rows, title, subtitle, *widgets):
    """System-settings row: title and short subtitle left, controls right-aligned."""
    line = Gtk.Box(spacing=14, css_classes=['voice-row'])
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
    text.append(voice.label(title, 'voice-row-title'))
    sub = voice.label(subtitle, 'voice-row-sub', wrap=True)
    sub.set_max_width_chars(34)
    text.append(sub)
    line.append(text)
    for widget in widgets:
        widget.set_valign(Gtk.Align.CENTER)
        line.append(widget)
    rows.append(line)
    return line, sub


CLIP_DB = -0.5  # only real clipping counts; normal plosives (p, t, k) peak a few dB below


def verdict(peak_db, noise_db):
    """Traffic light (text, colour) for the loudest peak of the last 1.5 s."""
    if peak_db < voice.MUTED_DB:
        return t('test.muted'), 'red'
    if peak_db < noise_db + 10:
        return t('test.speak'), 'idle'
    if peak_db < -40:
        return t('test.quiet'), 'amber'
    if peak_db >= CLIP_DB:
        return t('test.clipping'), 'red'
    return t('test.good'), 'green'


class SettingsWindow:
    def __init__(self, main):
        self.main = main
        self.settings = voice.load_settings()
        self.audio = None
        self.test_started = 0.0
        self.peaks = []
        self.level = 0.0
        self.light = 'idle'
        self.meter = voice.LevelMeter()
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
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for edge, size in (('top', 14), ('bottom', 20), ('start', 20), ('end', 20)):
            getattr(box, f'set_margin_{edge}')(size)
        surface.append(box)

        # Input
        rows = group(box, t('group.input'))
        self.inventory = audio_inventory()
        self.mic_choices = []
        self.mic_model = Gtk.StringList()
        self.mic = Gtk.DropDown(model=self.mic_model)
        self.mic.set_factory(ellipsized_factory(26))
        plain = Gtk.SignalListItemFactory()  # the open list shows full names
        plain.connect('setup', lambda _f, item: item.set_child(Gtk.Label(xalign=0)))
        plain.connect('bind', lambda _f, item: item.get_child().set_text(item.get_item().get_string()))
        self.mic.set_list_factory(plain)
        self.mic.set_size_request(DROPDOWN_WIDTH, -1)
        self.updating_mics = False
        self.fill_microphones()
        self.mic.connect('notify::selected', self.mic_changed)
        _line, self.mic_now = row(rows, t('row.microphone'), '', self.mic)
        self.bars = Gtk.DrawingArea(content_width=METER_SEGMENTS * 8 - 3, content_height=14)
        self.bars.set_draw_func(self.draw_bars)
        self.bars.update_property([Gtk.AccessibleProperty.LABEL], [t('a11y.level')])
        self.test_button = Gtk.ToggleButton(label=t('test.start'), css_classes=['voice-test'])
        self.test_button.set_size_request(64, -1)
        self.test_button.connect('toggled', self.test_toggled)
        _line, self.verdict = row(rows, t('row.level'), t('test.idle'), self.bars, self.test_button)

        # Recognition
        rows = group(box, t('group.recognition'))
        options = engine_options(self.settings)
        self.models = [m for m in MODEL_LABELS if m in ENGINES and (MODELS / m).is_file()]
        labels = [t(MODEL_LABELS[m]) for m in self.models]
        if options['model'] not in self.models and (MODELS / options['model']).is_file():
            # settings.json names another installed model: show what really runs instead of pretending.
            self.models.append(options['model'])
            labels.append(t('model.custom', name=display_text(options['model'], 60)))
        if not self.models:
            labels = [t('model.none')]
        self.model = Gtk.DropDown.new_from_strings(labels)
        self.model.set_sensitive(bool(self.models))
        if options['model'] in self.models:
            self.model.set_selected(self.models.index(options['model']))
        self.model.set_size_request(DROPDOWN_WIDTH - 44, -1)  # + i button + spacing = same right column
        self.model.connect('notify::selected', self.model_changed)
        self.info_text = voice.label('', 'voice-info-text', wrap=True)
        self.info_text.set_max_width_chars(46)
        popover = Gtk.Popover(child=self.info_text, css_classes=['voice-info'])
        glyph = Gtk.Label(label='i', css_classes=['voice-info-glyph'], halign=Gtk.Align.CENTER,
                          hexpand=True, xalign=0.5)
        self.info = Gtk.MenuButton(child=glyph, popover=popover, css_classes=['voice-icon'])
        self.info.set_tooltip_text(t('model.info_tip'))
        row(rows, t('row.model'), t('sub.local_model'), self.model, self.info)
        self.show_model_info()
        gpu_ok = gpu_available()
        self.gpu = Gtk.Switch(active=options['gpu'] and gpu_ok, sensitive=gpu_ok)
        self.gpu.update_property([Gtk.AccessibleProperty.LABEL], [t('row.gpu')])
        self.gpu.connect('notify::active', self.gpu_changed)
        row(rows, t('row.gpu'), t('sub.gpu_on') if gpu_ok else t('sub.gpu_off'), self.gpu)
        cores = len(os.sched_getaffinity(0))
        self.threads = Gtk.SpinButton.new_with_range(1, cores, 1)
        self.threads.set_value(options['threads'])
        self.threads.connect('value-changed', lambda b: self.save(threads=int(b.get_value())))
        self.threads_row, _sub = row(rows, t('row.threads'), t('sub.cores', cores=cores), self.threads)
        self.threads_row.set_visible(not self.gpu.get_active())  # only matters without the GPU

        # Controls
        rows = group(box, t('group.controls'))
        self.mode_keys = list(voice.MODES)
        self.mode = Gtk.DropDown.new_from_strings([t(key) for key in voice.MODES.values()])
        self.mode.set_size_request(DROPDOWN_WIDTH, -1)
        self.mode.set_selected(self.mode_keys.index(main.space_mode))
        self.mode.connect('notify::selected', self.mode_changed)
        _line, self.mode_sub = row(rows, t('row.space'), t(SPACE_SUB[main.space_mode]), self.mode)

        # General
        rows = group(box, t('group.general'))
        self.language = Gtk.DropDown.new_from_strings([t(f'lang.{code}') for code in i18n.CHOICES])
        self.language.set_size_request(DROPDOWN_WIDTH, -1)
        self.language.set_selected(i18n.CHOICES.index(i18n.configured()))
        self.language.connect('notify::selected', self.language_changed)
        row(rows, t('row.language'), t('sub.language'), self.language)
        self.show_current_microphone()
        self.timer = GLib.timeout_add(50, self.tick)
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
        if not self.models:
            self.info_text.set_text(t('model.none_info'))
            return
        model = self.models[self.model.get_selected()]
        self.info_text.set_text(t(MODEL_INFO[model]) if model in MODEL_INFO else t('model.info.other', name=model))

    def fill_microphones(self):
        """(Re)build the device list from PipeWire, keeping the saved choice selected."""
        current = self.settings.get('microphone', 'auto')
        choices = ['auto'] + [m.name for m in self.inventory.microphones]
        try:
            auto, _note = resolve_microphone('auto', self.inventory)
            auto_title = t('mic.auto', title=auto.title)
        except VoiceError:
            auto_title = t('mic.auto_plain')
        titles = [auto_title] + [m.title for m in self.inventory.microphones]
        if current not in choices:
            # A fixed device that is not connected right now stays visible instead of silently vanishing.
            saved = display_text(self.settings.get('microphone_title'))
            choices.append(current)
            titles.append(t('mic.disconnected', title=saved or t('mic.saved')))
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
            self.stop_test()
            self.start_test()

    def mode_changed(self, *_):
        mode = self.mode_keys[self.mode.get_selected()]
        self.main.mode_buttons[mode].set_active(True)
        self.mode_sub.set_text(t(SPACE_SUB[mode]))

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

    def gpu_changed(self, switch, _param):
        self.save(gpu=switch.get_active())
        self.threads_row.set_visible(not switch.get_active())

    def test_toggled(self, button):
        if button.get_active():
            self.start_test()
        else:
            self.stop_test()

    def start_test(self):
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
        self.test_button.set_label(t('test.stop'))
        self.verdict.set_text(t('test.speak'))

    def stop_test(self, message=None):
        if self.audio is not None:
            audio, self.audio = self.audio, None
            try:
                audio.close()  # kills the recorder; the nameless audio file disappears with its descriptor
            except VoiceError:
                pass
        self.test_button.set_label(t('test.start'))
        if self.test_button.get_active():
            self.test_button.set_active(False)
        self.verdict.set_text(message or t('test.idle'))
        self.level = 0.0
        self.show_light('idle')

    def show_light(self, colour):
        self.light = colour
        self.bars.queue_draw()

    def draw_bars(self, _area, cr, width, height):
        """Segmented level meter: lit segments in the traffic-light colour of the current verdict."""
        palette = voice.DOT[voice.theme()]
        lit_colour = {'green': palette['ok'], 'amber': (1.0, 0.71, 0.28), 'red': palette['rec'],
                      'idle': palette['accent']}[self.light]
        lit = round(self.level * METER_SEGMENTS) if self.audio is not None else 0
        step = width / METER_SEGMENTS
        for i in range(METER_SEGMENTS):
            if i < lit:
                cr.set_source_rgba(*lit_colour, 1.0)
            else:
                cr.set_source_rgba(*palette['idle'], 0.35)
            x, w, r = i * step, step - 3, 1.5
            cr.new_sub_path()
            cr.arc(x + w - r, r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, height - r, r, 0, math.pi / 2)
            cr.arc(x + r, height - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cr.fill()

    def tick(self):
        if self.audio is None:
            return True
        try:
            self.audio.check_capture()
            levels = self.audio.levels()
            db = None if levels is None else max(levels)
        except (VoiceError, OSError) as exc:
            self.stop_test(str(exc) if isinstance(exc, VoiceError) else t('test.aborted'))
            return True
        if db is not None:
            for level in levels:
                self.level = self.meter.push(level)
            self.bars.queue_draw()
            self.peaks = (self.peaks + [db])[-30:]  # 1.5 s of 50 ms ticks
            text, colour = verdict(max(self.peaks), self.meter.noise)
            if time.monotonic() - self.test_started > 0.6:
                self.verdict.set_text(text)
                self.show_light(colour)
        if time.monotonic() - self.test_started > TEST_SECONDS:
            self.stop_test(t('test.ended', seconds=TEST_SECONDS))
        return True

    def key(self, _keys, key, _code, _mods):
        if key == voice.Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def close(self, *_, show_main=True):
        self.stop_test()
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
