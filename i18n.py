"""Whisptastic texts in English and German.

The interface language comes from settings.json ("ui_language": "auto", "de" or "en"). "auto" follows the
desktop: the harnesses start Whisptastic with LANG=C.UTF-8, so the process environment alone is not enough
and the Plasma and system locale files are read as well. Every visible text goes through t().
"""
import json
import os
from pathlib import Path

LANGUAGES = ('en', 'de')
CHOICES = ('auto', 'en', 'de')
SETTINGS = Path.home() / '.config/whisptastic/settings.json'

STRINGS = {
    # language picker
    'lang.auto': {'en': 'Automatic', 'de': 'Automatisch'},
    'lang.en': {'en': 'English', 'de': 'English'},
    'lang.de': {'en': 'Deutsch', 'de': 'Deutsch'},
    # window, buttons, tooltips
    'app.description': {'en': 'Whisptastic: local dictation for Wayland', 'de': 'Whisptastic: lokales Diktat für Wayland'},
    'app.recording_title': {'en': '● Whisptastic · recording', 'de': '● Whisptastic · Aufnahme'},
    'tip.close': {'en': 'Close (Esc)', 'de': 'Schließen (Esc)'},
    'tip.compact': {'en': 'Mini view (P)', 'de': 'Mini-Ansicht (P)'},
    'view.studio': {'en': 'Standard', 'de': 'Standard'},
    'view.pill': {'en': 'Mini', 'de': 'Mini'},
    'tip.settings': {'en': 'Settings (S)', 'de': 'Einstellungen (S)'},
    'tip.record': {'en': 'Record / pause (Space)', 'de': 'Aufnahme / Pause (Space)'},
    'tip.done': {'en': 'Done (Enter)', 'de': 'Fertig (Enter)'},
    'tip.studio': {'en': 'Standard view (P) · Esc discards', 'de': 'Standardansicht (P) · Esc verwirft'},
    'tip.modes': {'en': 'What the Space key does · M switches', 'de': 'Was die Leertaste tut · M wechselt'},
    'tip.microphone': {'en': 'Microphone: {title}', 'de': 'Mikrofon: {title}'},
    'tip.microphone_pick': {'en': 'Click to choose the microphone', 'de': 'Klick wählt das Mikrofon'},
    'detail.mic_locked': {'en': 'The microphone can be changed after this recording.',
                           'de': 'Das Mikrofon lässt sich nach dieser Aufnahme wechseln.'},
    'menu.microphone': {'en': 'Microphone', 'de': 'Mikrofon'},
    'menu.mic_settings': {'en': 'Level test and settings …', 'de': 'Pegeltest und Einstellungen …'},
    'tip.copy': {'en': 'Other apps can read the clipboard; it is cleared after {seconds} s.',
                 'de': 'Andere Apps können die Zwischenablage lesen; nach {seconds} s wird sie geleert.'},
    'a11y.level': {'en': 'Microphone level', 'de': 'Mikrofonpegel'},
    'a11y.modes': {'en': 'Space key mode', 'de': 'Leertastenmodus'},
    'a11y.progress': {'en': 'Transcription progress', 'de': 'Transkriptions-Fortschritt'},
    'key.new': {'en': 'New', 'de': 'Neu'},
    'key.discard': {'en': 'Discard', 'de': 'Verwerfen'},
    # Space key modes: named after what Space does, so they explain themselves
    'mode.pause': {'en': 'Space pauses', 'de': 'Space pausiert'},
    'mode.tap': {'en': 'Space finishes', 'de': 'Space beendet'},
    'mode.hold': {'en': 'Hold Space', 'de': 'Space halten'},
    'hint.pause': {'en': 'Record / pause', 'de': 'Aufnahme / Pause'},
    'hint.tap': {'en': 'Start / finish', 'de': 'Start / Fertig'},
    'hint.hold': {'en': 'Hold to talk', 'de': 'Halten zum Sprechen'},
    'sub.pause': {'en': 'Space starts and pauses · Enter finishes', 'de': 'Space startet und pausiert · Enter beendet'},
    'sub.tap': {'en': 'Space starts · Space again finishes', 'de': 'Space startet · nochmal Space beendet'},
    'sub.hold': {'en': 'Hold Space while you talk', 'de': 'Space gedrückt halten, solange du sprichst'},
    # states
    'state.ready': {'en': 'Ready', 'de': 'Bereit'},
    'state.recording': {'en': 'Recording', 'de': 'Aufnahme'},
    'state.paused': {'en': 'Paused', 'de': 'Pause'},
    'state.processing': {'en': 'Processing', 'de': 'Verarbeitung'},
    'state.done': {'en': 'Done', 'de': 'Fertig'},
    'state.error': {'en': 'Error', 'de': 'Fehler'},
    'status.nothing_inserted': {'en': 'Nothing inserted', 'de': 'Nichts eingefügt'},
    'status.segment_lost': {'en': 'Segment lost', 'de': 'Abschnitt verloren'},
    'status.transcribing': {'en': 'Transcribing', 'de': 'Wird transkribiert'},
    'status.limit': {'en': 'Maximum length reached', 'de': 'Maximale Länge erreicht'},
    'status.ready': {'en': 'Transcript ready', 'de': 'Transkript liegt bereit'},
    'detail.local': {'en': 'On this computer', 'de': 'Lokal'},
    'detail.restart': {'en': '⌫ starts over · Esc closes', 'de': '⌫ startet neu · Esc schließt'},
    'detail.kept': {'en': '{reason} Earlier audio is kept · Enter processes it.',
                    'de': '{reason} Bisherige Aufnahme bleibt · Enter verarbeitet.'},
    'detail.segments.1': {'en': '1 segment', 'de': '1 Abschnitt'},
    'detail.segments.n': {'en': '{count} segments', 'de': '{count} Abschnitte'},
    'detail.percent': {'en': '{value} % processed', 'de': '{value} % verarbeitet'},
    'detail.limit': {'en': '{minutes} minutes recorded · Enter processes', 'de': '{minutes} Minuten aufgenommen · Enter verarbeitet.'},
    'detail.release': {'en': 'Done · release the keys', 'de': 'Fertig · Tasten loslassen'},
    'detail.copy_hint': {'en': 'Ctrl+C copies the selection', 'de': 'Strg+C kopiert die Auswahl'},
    'detail.copied': {'en': 'Copied · paste it where you need it', 'de': 'Kopiert · jetzt im gewünschten Harness einfügen'},
    'detail.copy_failed': {'en': 'Copy failed · nothing sent', 'de': 'Kopieren fehlgeschlagen · nichts gesendet'},
    'button.copy': {'en': 'Copy all for {seconds} s', 'de': 'Alles temporär kopieren ({seconds} s)'},
    'warn.muted': {'en': 'Hardly any signal · microphone muted or gain at zero?',
                   'de': 'Kaum Signal · Mikrofon stummgeschaltet oder Gain auf null?'},
    'warn.reset': {'en': 'Discard {length} of audio? Press ⌫ again.', 'de': '{length} Aufnahme verwerfen? ⌫ noch einmal drücken.'},
    'warn.short': {'en': 'Too short · please try again', 'de': 'Zu kurz · noch einmal versuchen'},
    'warn.limit': {'en': '{left} left until the maximum length', 'de': 'Noch {left} bis zur Maximallänge'},
    'error.generic': {'en': 'The recording could not be processed.', 'de': 'Die Aufnahme konnte nicht verarbeitet werden.'},
    'error.recording': {'en': 'Recording error.', 'de': 'Aufnahmefehler.'},
    'error.no_signal': {'en': 'No audio signal. Check the microphone and PipeWire.', 'de': 'Kein Audiosignal. Mikrofon und PipeWire prüfen.'},
    'error.no_release': {'en': 'No key release detected; nothing inserted.', 'de': 'Kein Loslassen erkannt; nichts eingefügt.'},
    'error.no_display': {'en': 'No local Wayland display available.', 'de': 'Kein lokales Wayland-Display verfügbar.'},
    # backend
    'error.runtime_check': {'en': 'The private runtime folder could not be checked.', 'de': 'Privates Runtime-Verzeichnis konnte nicht geprüft werden.'},
    'error.runtime_missing': {'en': 'No private tmpfs runtime folder available.', 'de': 'Kein privates tmpfs-Runtime-Verzeichnis verfügbar.'},
    'error.already_open': {'en': 'A dictation window is already open.', 'de': 'Ein Sprachfenster ist bereits geöffnet.'},
    'error.no_microphone': {'en': 'No microphone found. Connect one or check PipeWire.', 'de': 'Kein Mikrofon gefunden. Gerät anschließen oder PipeWire prüfen.'},
    'error.no_model': {'en': 'No recognition model installed. Run ./install.sh in the Whisptastic folder.', 'de': 'Kein Erkennungsmodell installiert. ./install.sh im Whisptastic-Ordner ausführen.'},
    'error.stuck': {'en': 'A local process does not exit; nothing sent.', 'de': 'Lokaler Prozess beendet sich nicht; nichts gesendet.'},
    'error.too_big': {'en': 'Transcript too large; nothing sent.', 'de': 'Transkript ist zu groß; nichts gesendet.'},
    'error.utf8': {'en': 'Speech recognition returned invalid UTF-8.', 'de': 'Spracherkennung lieferte ungültiges UTF-8.'},
    'error.control': {'en': 'Transcript contains control characters; nothing sent.', 'de': 'Transkript enthält Steuerzeichen; nichts gesendet.'},
    'error.no_speech': {'en': 'No speech recognised; nothing sent.', 'de': 'Keine Sprache erkannt; nichts gesendet.'},
    'error.bad_microphone': {'en': 'Invalid microphone name.', 'de': 'Ungültiger Mikrofonname.'},
    'error.max_reached': {'en': '{minutes} minutes recorded; please dictate a shorter prompt.',
                          'de': '{minutes} Minuten Aufnahme erreicht; bitte einen kürzeren Prompt diktieren.'},
    'error.stalled': {'en': 'The microphone stopped delivering data (disconnected?).', 'de': 'Mikrofon liefert keine Daten mehr (getrennt?).'},
    'error.recorder_ended': {'en': 'Recording ended unexpectedly. Check the microphone, permissions or PipeWire.',
                             'de': 'Aufnahme unerwartet beendet. Mikrofon, Berechtigungen oder PipeWire prüfen.'},
    'error.safety_stop': {'en': 'Safety stop after {minutes} minutes. Nothing inserted.', 'de': 'Sicherheitsstopp nach {minutes} Minuten. Nichts eingefügt.'},
    'error.over_limit': {'en': '{minutes} minutes of recording exceeded. Nothing sent.', 'de': '{minutes} Minuten Aufnahme überschritten. Nichts gesendet.'},
    'error.incomplete': {'en': 'No complete audio segment. Check the microphone and permissions.',
                         'de': 'Kein vollständiges Audiosegment. Mikrofon und Berechtigungen prüfen.'},
    'error.stop_failed': {'en': 'The recording could not be stopped cleanly; nothing sent.', 'de': 'Aufnahme ließ sich nicht sauber beenden; nichts gesendet.'},
    'error.invalid_audio': {'en': 'No valid recording; nothing sent.', 'de': 'Keine gültige Aufnahme; nichts gesendet.'},
    'error.silent': {'en': 'The recording is silent; nothing sent.', 'de': 'Aufnahme ist stumm; nichts gesendet.'},
    'error.timeout': {'en': 'Speech recognition timed out. Nothing sent.', 'de': 'Zeitlimit für die Spracherkennung erreicht. Nichts gesendet.'},
    'error.engine': {'en': 'Speech recognition or its offline sandbox failed; nothing sent.',
                     'de': 'Spracherkennung oder Offline-Sandbox fehlgeschlagen; nichts gesendet.'},
    'note.fallback': {'en': 'Chosen microphone not connected · using the system default',
                      'de': 'Gewähltes Mikrofon nicht verbunden · Systemstandard wird genutzt'},
    'note.headset_profile': {'en': '{name} connected · microphone only in the "Headset" profile (System Settings › Sound)',
                             'de': '{name} verbunden · Mikrofon erst im Profil „Headset“ (Systemeinstellungen › Sound)'},
    'note.headset_blocked': {'en': '{name} connected · microphone disabled in the system (music profile A2DP only)',
                             'de': '{name} verbunden · Mikrofon im System deaktiviert (nur Musikprofil A2DP freigegeben)'},
    'bus.bluetooth_device': {'en': 'Bluetooth device', 'de': 'Bluetooth-Gerät'},
    'bus.internal': {'en': 'Built-in', 'de': 'Intern'},
    'bus.external': {'en': 'External', 'de': 'Extern'},
    'prefix.dictation': {'en': 'Dictation: ', 'de': 'Diktat: '},
    # settings
    'settings.title': {'en': 'Settings', 'de': 'Einstellungen'},
    'settings.window': {'en': 'Whisptastic · Settings', 'de': 'Whisptastic · Einstellungen'},
    'group.input': {'en': 'Input', 'de': 'Eingabe'},
    'group.recognition': {'en': 'Recognition', 'de': 'Erkennung'},
    'group.controls': {'en': 'Controls', 'de': 'Bedienung'},
    'group.general': {'en': 'General', 'de': 'Allgemein'},
    'row.microphone': {'en': 'Microphone', 'de': 'Mikrofon'},
    'row.level': {'en': 'Level', 'de': 'Pegel'},
    'row.model': {'en': 'Model', 'de': 'Modell'},
    'row.gpu': {'en': 'Use graphics card', 'de': 'Grafikkarte verwenden'},
    'row.threads': {'en': 'Processor cores', 'de': 'Prozessorkerne'},
    'row.space': {'en': 'Space key', 'de': 'Leertaste'},
    'row.view': {'en': 'View on open', 'de': 'Ansicht beim Öffnen'},
    'sub.view': {'en': 'Standard shows details, Mini stays small', 'de': 'Standard mit Details, Mini ganz klein'},
    'row.position': {'en': 'Position', 'de': 'Position'},
    'pos.top': {'en': 'Top centre', 'de': 'Oben Mitte'},
    'pos.center': {'en': 'Screen centre', 'de': 'Bildschirmmitte'},
    'pos.bottom': {'en': 'Bottom centre', 'de': 'Unten Mitte'},
    'pos.last': {'en': 'Last position', 'de': 'Letzte Position'},
    'sub.pos.top': {'en': 'Top of the screen, centred', 'de': 'Oben in der Bildschirmmitte'},
    'sub.pos.center': {'en': 'In the middle of the screen', 'de': 'Mitten auf dem Bildschirm'},
    'sub.pos.bottom': {'en': 'Bottom of the screen, centred', 'de': 'Unten in der Bildschirmmitte'},
    'sub.pos.last': {'en': 'Opens where you last dragged it', 'de': 'Öffnet, wo du es zuletzt hingezogen hast'},
    'row.language': {'en': 'Language', 'de': 'Sprache'},
    'sub.language': {'en': 'Interface language', 'de': 'Sprache der Oberfläche'},
    'sub.follows_default': {'en': 'Follows the system default', 'de': 'Folgt dem Systemstandard'},
    'sub.active': {'en': 'Active: {title}', 'de': 'Aktiv: {title}'},
    'sub.bluetooth': {'en': ' · Bluetooth …', 'de': ' · Bluetooth …'},
    'sub.local_model': {'en': '{name} · on this computer', 'de': '{name} · lokal'},
    'sub.gpu_on': {'en': '{gpu} · Vulkan', 'de': '{gpu} · Vulkan'},
    'sub.gpu_unsupported': {'en': '{gpu} · not supported (AMD only)', 'de': '{gpu} · nicht unterstützt (nur AMD)'},
    'sub.gpu_no_build': {'en': '{gpu} · Vulkan build missing (./install.sh)',
                         'de': '{gpu} · Vulkan-Build fehlt (./install.sh)'},
    'sub.gpu_none': {'en': 'No graphics card found · runs on the processor',
                     'de': 'Keine Grafikkarte gefunden · rechnet auf dem Prozessor'},
    'row.cpu': {'en': 'Processor', 'de': 'Prozessor'},
    'sub.cpu': {'en': '{cores} cores · {threads} threads', 'de': '{cores} Kerne · {threads} Threads'},
    'sub.cores': {'en': 'Threads for recognition · {threads} available',
                  'de': 'Threads für die Erkennung · {threads} verfügbar'},
    'hw.cpu_unknown': {'en': 'Unknown processor', 'de': 'Unbekannter Prozessor'},
    'group.system': {'en': 'This computer', 'de': 'Dieser Computer'},
    'mic.auto': {'en': 'Automatic · {title}', 'de': 'Automatisch · {title}'},
    'mic.auto_plain': {'en': 'Automatic', 'de': 'Automatisch'},
    'mic.saved': {'en': 'Saved device', 'de': 'Gespeichertes Gerät'},
    'mic.disconnected': {'en': '{title} · not connected', 'de': '{title} · nicht verbunden'},
    'test.start': {'en': 'Test', 'de': 'Test'},
    'test.stop': {'en': 'Stop', 'de': 'Stopp'},
    'test.idle': {'en': 'Speak to test', 'de': 'Sprich zum Testen'},
    'test.speak': {'en': 'Say a few words …', 'de': 'Sprich ein paar Worte …'},
    'test.muted': {'en': 'No signal · muted or gain at zero?', 'de': 'Kein Signal · stummgeschaltet oder Gain auf null?'},
    'test.quiet': {'en': 'Too quiet · move closer or raise the gain', 'de': 'Zu leise · näher ans Mikrofon oder Gain höher'},
    'test.clipping': {'en': 'Clipping · lower the gain a little', 'de': 'Übersteuert · Gain etwas runter'},
    'test.good': {'en': 'Level is good', 'de': 'Pegel gut'},
    'test.failed': {'en': 'The test could not start.', 'de': 'Test konnte nicht starten.'},
    'test.aborted': {'en': 'Test stopped.', 'de': 'Test abgebrochen.'},
    'test.ended': {'en': 'Test ended after {seconds} s', 'de': 'Test nach {seconds} s beendet'},
    'model.none': {'en': 'No model installed', 'de': 'Kein Modell installiert'},
    'model.none_info': {'en': 'No recognition model found. Install one: ./install.sh --model parakeet-compact',
                        'de': 'Kein Erkennungsmodell gefunden. Installieren: ./install.sh --model parakeet-compact'},
    'model.info_tip': {'en': 'What can this model do?', 'de': 'Was kann dieses Modell?'},
    'model.recommended': {'en': 'recommended', 'de': 'empfohlen'},
    'model.variant.compact': {'en': 'Compact', 'de': 'Kompakt'},
    'model.variant.precise': {'en': 'Precise', 'de': 'Präzise'},
    'model.variant.turbo': {'en': 'Turbo', 'de': 'Turbo'},
    'model.variant.medium': {'en': 'Medium', 'de': 'Mittel'},
    'model.variant.small': {'en': 'Small', 'de': 'Klein'},
    'model.variant.base': {'en': 'Base', 'de': 'Basis'},
    'model.fact.languages': {'en': 'Languages', 'de': 'Sprachen'},
    'model.fact.size': {'en': 'Size', 'de': 'Größe'},
    'model.fact.errors': {'en': 'Word errors', 'de': 'Wortfehler'},
    'model.fact.speed': {'en': 'Speed', 'de': 'Tempo'},
    'model.fact.file': {'en': 'File', 'de': 'Datei'},
    'model.errors.measured': {'en': '{value} % (measured, German/English)', 'de': '{value} % (gemessen, Deutsch/Englisch)'},
    'model.errors.unmeasured': {'en': 'not measured yet', 'de': 'noch nicht gemessen'},
    'model.lang.parakeet': {'en': '25 European languages, mixed in one sentence works',
                            'de': '25 europäische Sprachen, auch gemischt im Satz'},
    'model.lang.whisper': {'en': '99 languages', 'de': '99 Sprachen'},
    'model.speed.compact': {'en': 'about 1 s per 20 s of speech, measured with a graphics card',
                            'de': 'etwa 1 s pro 20 s Sprache, gemessen mit Grafikkarte'},
    'model.speed.precise': {'en': 'about twice as long as Compact', 'de': 'etwa doppelt so lange wie Kompakt'},
    'model.speed.turbo': {'en': 'about ten times as long as Compact', 'de': 'etwa zehnmal so lange wie Kompakt'},
    'model.speed.medium': {'en': 'slow on the processor, not measured', 'de': 'langsam auf dem Prozessor, nicht gemessen'},
    'model.speed.small': {'en': 'fast', 'de': 'schnell'},
    'model.speed.base': {'en': 'very fast', 'de': 'sehr schnell'},
    'model.note.compact': {'en': 'Best result in the measurement. Start here.',
                           'de': 'Bestes Ergebnis in der Messung. Damit anfangen.'},
    'model.note.precise': {'en': 'Same model, finer numbers. Only if Compact often misspells certain words.',
                           'de': 'Dasselbe Modell, feinere Rechnung. Nur wenn Kompakt bestimmte Wörter oft falsch schreibt.'},
    'model.note.turbo': {'en': 'For languages Parakeet does not know.', 'de': 'Für Sprachen, die Parakeet nicht kennt.'},
    'model.note.medium': {'en': 'Middle ground between Small and Turbo.', 'de': 'Mittelweg zwischen Klein und Turbo.'},
    'model.note.small': {'en': 'Fallback for weak computers.', 'de': 'Notlösung für schwache Rechner.'},
    'model.note.base': {'en': 'Fastest, but noticeably more errors.', 'de': 'Am schnellsten, aber spürbar mehr Fehler.'},
    'model.more': {'en': 'More models: ./install.sh --list-models in the Whisptastic folder',
                   'de': 'Weitere Modelle: ./install.sh --list-models im Whisptastic-Ordner'},
    # Claude adapter
    'claude.not_taken': {'en': 'Claude did not take the draft. Press Ctrl+Alt+V in the Claude input to try again.',
                         'de': 'Claude hat den Entwurf nicht übernommen. Strg+Alt+V im Claude-Eingabefeld versucht es erneut.'},
    'editor.failed': {'en': 'Local dictation failed. Draft not changed.',
                      'de': 'Lokales Diktat fehlgeschlagen. Entwurf nicht verändert.'},
    'editor.no_fallback': {'en': 'This file is not a chat draft, and /usr/bin/nano is missing to open it.',
                           'de': 'Diese Datei ist kein Chat-Entwurf, und /usr/bin/nano zum Öffnen fehlt.'},
    'claude.overlay_failed': {'en': 'Dictation failed. Nothing inserted.', 'de': 'Diktat fehlgeschlagen. Nichts eingefügt.'},
}

_current = ['en']


def system_language():
    """'de' or 'en' from the desktop locale; harness processes run with LANG=C, so files count too."""
    candidates = [os.environ.get(name, '') for name in ('LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE')]
    for path, keys in ((Path.home() / '.config/plasma-localerc', ('LANGUAGE=', 'LANG=')),
                       (Path.home() / '.config/locale.conf', ('LANG=',)),  # systemd, per user (GNOME)
                       (Path('/etc/locale.conf'), ('LANG=',)),  # systemd: Fedora, Arch
                       (Path('/etc/default/locale'), ('LANG=',))):  # Debian, Ubuntu
        try:
            for line in path.read_text(encoding='utf-8', errors='replace').splitlines()[:50]:
                if line.startswith(keys):
                    candidates.append(line.split('=', 1)[1].strip().strip('"'))
        except OSError:
            continue
    for value in candidates:
        value = value.split(':')[0].lower()
        if value and not value.startswith(('c.', 'posix')) and value not in ('c',):
            return 'de' if value.startswith('de') else 'en'
    return 'en'


def configured():
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            choice = json.load(f).get('ui_language', 'auto')
    except (OSError, ValueError, AttributeError):
        choice = 'auto'
    return choice if choice in CHOICES else 'auto'


def resolve(choice):
    return choice if choice in LANGUAGES else system_language()


def set_language(code):
    _current[0] = code if code in LANGUAGES else 'en'


def language():
    return _current[0]


def t(key, **values):
    text = STRINGS[key][_current[0]]
    return text.format(**values) if values else text


set_language(resolve(configured()))
