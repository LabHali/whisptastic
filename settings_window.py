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
from backend import (Audio, CATALOG_BY_FILE, hardware, VoiceError, engine_options, installed_models,
                     audio_inventory, microphone_choices, resolve_microphone)
import voice

TEST_SECONDS = 30
DEVICE_POLL_MS = 2000  # re-read the PipeWire device list (metadata only) while settings are open
INFO_WIDTH = 320  # model info card: fixed width, so lines wrap the same for every model


DROPDOWN_WIDTH = 250  # every field in the right column has the same width
SPACE_SUB = {'pause': 'sub.pause', 'tap': 'sub.tap', 'hold': 'sub.hold'}  # i18n keys
METER_SEGMENTS = 36  # narrow segments: 3 px bar, 2 px gap, so the level moves in fine steps
TEST_BUTTON_WIDTH = 64
METER_WIDTH = DROPDOWN_WIDTH - TEST_BUTTON_WIDTH - 14  # meter + button line up with the fields (row spacing 14)
METER_SMOOTH = 0.5  # per display frame: glides between the 25 ms level frames instead of stepping


def ellipsized_factory(chars):
    """DropDown button factory: long device names end in … instead of widening the column."""
    factory = Gtk.SignalListItemFactory()
    factory.connect('setup', lambda _f, item: item.set_child(
        Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=chars, width_chars=chars)))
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
        self.bars = Gtk.DrawingArea(content_width=METER_WIDTH, content_height=14, valign=Gtk.Align.CENTER)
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
        self.model.set_factory(ellipsized_factory(20))
        self.model.set_sensitive(bool(self.models))
        if options['model'] in self.models:
            self.model.set_selected(self.models.index(options['model']))
        self.model.set_size_request(DROPDOWN_WIDTH - 44, -1)  # + i button + spacing = same right column
        self.model.connect('notify::selected', self.model_changed)
        self.info_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=['voice-info-card'])
        self.info_card.set_size_request(INFO_WIDTH, -1)
        popover = Gtk.Popover(child=self.info_card, css_classes=['voice-info'], has_arrow=False)
        glyph = Gtk.Label(label='i', css_classes=['voice-info-glyph'], halign=Gtk.Align.CENTER,
                          hexpand=True, xalign=0.5)
        self.info = Gtk.MenuButton(child=glyph, popover=popover, css_classes=['voice-icon'])
        self.info.set_tooltip_text(t('model.info_tip'))
        _line, self.model_sub = row(rows, t('row.model'), '', self.model, self.info)
        self.show_model_info()
        hw = hardware(refresh=True)  # re-read on every open: a new card or driver shows up at once
        gpu_ok = hw.gpu_ready is not None
        self.gpu = Gtk.Switch(active=options['gpu'] and gpu_ok, sensitive=gpu_ok)
        self.gpu.update_property([Gtk.AccessibleProperty.LABEL], [t('row.gpu')])
        self.gpu.connect('notify::active', self.gpu_changed)
        row(rows, t('row.gpu'), gpu_subtitle(hw), self.gpu)
        self.threads = Gtk.SpinButton.new_with_range(1, hw.usable_threads, 1)
        self.threads.set_value(min(options['threads'], hw.usable_threads))
        self.threads.set_tooltip_text(t('sub.cores', threads=hw.usable_threads))
        self.threads.update_property([Gtk.AccessibleProperty.LABEL], [t('sub.cores', threads=hw.usable_threads)])
        self.threads.connect('value-changed', lambda b: self.save(threads=int(b.get_value())))
        cpu = hw.cpu.split(' w/ ')[0]  # 'AMD Ryzen 7 7840U w/ Radeon 780M': the GPU has its own row
        row(rows, t('row.cpu'), f"{cpu}\n{t('sub.cpu', cores=hw.cores, threads=hw.threads)}", self.threads)
        self.threads.set_visible(not self.gpu.get_active())  # thread count only matters without the GPU

        # Controls
        rows = group(box, t('group.controls'))
        self.mode_keys = list(voice.MODES)
        self.mode = Gtk.DropDown.new_from_strings([t(key) for key in voice.MODES.values()])
        self.mode.set_size_request(DROPDOWN_WIDTH, -1)
        self.mode.set_selected(self.mode_keys.index(main.space_mode))
        self.mode.connect('notify::selected', self.mode_changed)
        _line, self.mode_sub = row(rows, t('row.space'), t(SPACE_SUB[main.space_mode]), self.mode)
        self.view = Gtk.DropDown.new_from_strings([t(f'view.{view}') for view in voice.VIEWS])
        self.view.set_size_request(DROPDOWN_WIDTH, -1)
        start = self.settings.get('start_view')
        self.view.set_selected(voice.VIEWS.index(start if start in voice.VIEWS else voice.VIEWS[0]))
        self.view.connect('notify::selected', self.view_changed)
        row(rows, t('row.view'), t('sub.view'), self.view)
        if layered:  # a normal window (no gtk4-layer-shell) is placed by the desktop, not by Whisptastic
            self.placement = Gtk.DropDown.new_from_strings([t(f'pos.{key}') for key in voice.PLACEMENTS])
            self.placement.set_size_request(DROPDOWN_WIDTH, -1)
            self.placement.set_selected(voice.PLACEMENTS.index(main.placement))
            self.placement.connect('notify::selected', self.placement_changed)
            _line, self.placement_sub = row(rows, t('row.position'), t(f'sub.pos.{main.placement}'),
                                            self.placement)

        # General
        rows = group(box, t('group.general'))
        self.language = Gtk.DropDown.new_from_strings([t(f'lang.{code}') for code in i18n.CHOICES])
        self.language.set_size_request(DROPDOWN_WIDTH, -1)
        self.language.set_selected(i18n.CHOICES.index(i18n.configured()))
        self.language.connect('notify::selected', self.language_changed)
        row(rows, t('row.language'), t('sub.language'), self.language)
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
        title = voice.label(f"{entry['name']} · {t(entry['variant'])}", 'voice-info-title', wrap=True)
        note = voice.label(t(entry['note']), 'voice-info-note', wrap=True)
        for widget in (title, note):
            widget.set_max_width_chars(40)  # a wrapping label asks for its full length otherwise
            self.info_card.append(widget)
        facts = Gtk.Grid(column_spacing=14, row_spacing=6, css_classes=['voice-info-facts'])
        wer = entry.get('wer')
        rows = (('model.fact.languages', t(entry['languages'])),
                ('model.fact.errors', t('model.errors.measured', value=number(wer)) if wer is not None
                 else t('model.errors.unmeasured')),
                ('model.fact.speed', t(entry['speed'])),
                ('model.fact.size', f"{number(entry['bytes'] / 1e6, 0)} MB"))
        for index, (key, value) in enumerate(rows):
            name = voice.label(t(key), 'voice-info-key')
            name.set_valign(Gtk.Align.START)
            facts.attach(name, 0, index, 1, 1)
            text = voice.label(value, 'voice-info-value', wrap=True)
            text.set_max_width_chars(28)
            text.set_hexpand(True)
            facts.attach(text, 1, index, 1, 1)
        self.info_card.append(facts)
        foot = voice.label(t('model.more'), 'voice-info-foot', wrap=True)
        foot.set_max_width_chars(40)
        self.info_card.append(foot)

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

    def gpu_changed(self, switch, _param):
        self.save(gpu=switch.get_active())
        self.threads.set_visible(not switch.get_active())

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
        """Segmented level meter: lit segments in the traffic-light colour of the current verdict."""
        palette = voice.DOT[voice.theme()]
        lit_colour = {'green': palette['ok'], 'amber': (1.0, 0.71, 0.28), 'red': palette['rec'],
                      'idle': palette['accent']}[self.light]
        active = self.audio is not None
        filled = self.shown_level * METER_SEGMENTS if active else 0.0
        hold = math.ceil(self.meter.peak * METER_SEGMENTS - 0.15) - 1 if active else -1
        step = (width + 2) / METER_SEGMENTS  # the last segment ends flush with the right edge
        for i in range(METER_SEGMENTS):
            # The segment the level is inside lights in proportion, so the edge glides instead of jumping.
            share = 1.0 if i == hold else min(1.0, max(0.0, filled - i))
            cr.set_source_rgba(*palette['idle'], 0.35)
            x, w, r = i * step, step - 2, 1.0
            self.segment(cr, x, w, height, r)
            if share > 0:
                cr.set_source_rgba(*lit_colour, share)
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

    def key(self, _keys, key, _code, _mods):
        if key == voice.Gdk.KEY_Escape:
            self.close()
            return True
        return False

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
