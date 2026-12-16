# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Whisptastic texts in English and German.

The interface language comes from settings.json ("ui_language": "auto", "de" or "en"). "auto" follows the
desktop: the harnesses start Whisptastic with LANG=C.UTF-8, so the process environment alone is not enough
and the Plasma and system locale files are read as well. Every visible text goes through t().
"""
import json
import os
import stat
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
    'tip.record_rctrl': {'en': 'Record / pause (Space · Right Ctrl: tap or hold)',
                         'de': 'Aufnahme / Pause (Space · Rechte Strg: tippen oder halten)'},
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
    'tip.again': {'en': 'Insert the last dictation again (R)', 'de': 'Letztes Diktat erneut einfügen (R)'},
    'key.discard': {'en': 'Discard', 'de': 'Verwerfen'},
    'key.right_ctrl': {'en': 'Right Ctrl', 'de': 'Rechte Strg'},
    'hint.right_ctrl': {'en': 'Tap or hold to talk', 'de': 'Tippen oder halten zum Sprechen'},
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
    'warn.close': {'en': 'Discard {length} of audio? Press Esc or × again.', 'de': '{length} Aufnahme verwerfen? Esc oder × noch einmal.'},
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
    'row.space': {'en': 'Space key', 'de': 'Leertaste'},
    'row.right_ctrl': {'en': 'Right Ctrl in window', 'de': 'Rechte Strg im Fenster'},
    'sub.right_ctrl': {'en': 'Tap starts hands-free · hold (250 ms) transcribes on release',
                       'de': 'Tippen startet freihändig · Halten (250 ms) erkennt beim Loslassen'},
    'info.right_ctrl.tip': {'en': 'How does Right Ctrl work?', 'de': 'Wie funktioniert die rechte Strg?'},
    'info.right_ctrl.note': {'en': 'Works only in the active Whisptastic window, independent of the terminal dictation key '
                                   'and Space modes. Never sends automatically.',
                             'de': 'Gilt nur im aktiven Whisptastic-Fenster, unabhängig von der Diktiertaste im Terminal '
                                   'und den Space-Modi. Schickt nichts automatisch ab.'},
    'info.right_ctrl.tap': {'en': 'Tap', 'de': 'Tippen'},
    'info.right_ctrl.tap.text': {'en': 'A short tap under 250 ms starts hands-free recording; the next single press stops '
                                       'and transcribes.',
                                 'de': 'Kurzes Antippen unter 250 ms startet freihändig; der nächste Einzeldruck beendet '
                                       'und erkennt.'},
    'info.right_ctrl.hold': {'en': 'Hold', 'de': 'Halten'},
    'info.right_ctrl.hold.text': {'en': 'Holding for 250 ms records until release, then transcribes once locally.',
                                  'de': 'Ab 250 ms Halten nimmt Whisptastic bis zum Loslassen auf und erkennt dann einmal '
                                        'lokal.'},
    'info.right_ctrl.guard': {'en': 'Safety', 'de': 'Schutz'},
    'info.right_ctrl.guard.text': {'en': 'Shortcuts like Ctrl+C, left Ctrl, open menus and focus loss start nothing and '
                                         'never hand over automatically.',
                                   'de': 'Kombinationen wie Strg+C, linke Strg, offene Menüs und Fokusverlust starten '
                                         'nichts und übergeben nichts automatisch.'},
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
    'row.error_sound': {'en': 'Error sound', 'de': 'Fehlerton'},
    'sub.error_sound': {'en': 'When a dictation fails or is not taken', 'de': 'Wenn ein Diktat scheitert oder nicht ankommt'},
    'sound.off': {'en': 'Off', 'de': 'Aus'},
    'sound.bell': {'en': 'Bell', 'de': 'Glocke'},
    'sound.error': {'en': 'Error', 'de': 'Fehler'},
    'sound.serious': {'en': 'Error, distinct', 'de': 'Fehler deutlich'},
    'tip.sound_preview': {'en': 'Listen', 'de': 'Anhören'},
    'info.sound.tip': {'en': 'When does the error sound play?', 'de': 'Wann kommt der Fehlerton?'},
    'info.sound.note': {'en': 'Only when something goes wrong, never for a dictation that arrives.',
                        'de': 'Nur wenn etwas schiefgeht, nie bei einem Diktat, das ankommt.'},
    'info.sound.when': {'en': 'When', 'de': 'Wann'},
    'info.sound.when.text': {'en': 'A recording or dictation failed, or the agent did not take the text within {seconds} '
                                   'seconds (whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice, pi-voice).',
                             'de': 'Eine Aufnahme oder ein Diktat ist gescheitert, oder der Agent hat den Text nach '
                                   '{seconds} Sekunden nicht übernommen (whisptastic-agent claude, codex-voice, opencode-voice, '
                                   'aider-voice, agy-voice, pi-voice).'},
    'info.sound.source': {'en': 'Source', 'de': 'Quelle'},
    'info.sound.source.text': {'en': 'KDE sound theme Ocean 6.8.3, unchanged', 'de': 'KDE-Klangthema Ocean 6.8.3, unverändert'},
    'info.sound.license': {'en': 'License', 'de': 'Lizenz'},
    'info.sound.license.text': {'en': '© 2023 Guilherme Marçal Silva, CC BY-SA 4.0',
                                'de': '© 2023 Guilherme Marçal Silva, CC BY-SA 4.0'},
    'row.language': {'en': 'Language', 'de': 'Sprache'},
    'sub.language': {'en': 'Interface language', 'de': 'Sprache der Oberfläche'},
    # extra dictation key
    'row.key': {'en': 'Dictation key', 'de': 'Diktiertaste'},
    'sub.key': {'en': 'In addition to {fixed}', 'de': 'Zusätzlich zu {fixed}'},
    'sub.key_recording': {'en': 'Press the new key · Backspace for none · Esc cancels',
                          'de': 'Neue Taste drücken · Rücktaste für keine · Esc bricht ab'},
    'key.press': {'en': 'Press a key …', 'de': 'Taste drücken …'},
    'key.none': {'en': 'None', 'de': 'Keine'},
    'key.mod.ctrl': {'en': 'Ctrl', 'de': 'Strg'},
    'key.mod.shift': {'en': 'Shift', 'de': 'Shift'},
    'key.mod.alt': {'en': 'Alt', 'de': 'Alt'},
    'key.mod.super': {'en': 'Meta', 'de': 'Meta'},
    'key.space': {'en': 'Space', 'de': 'Leertaste'},
    'key.invalid': {'en': 'This key cannot be used. Letters, digits and Space work.',
                    'de': 'Diese Taste geht nicht. Buchstaben, Ziffern und Leertaste gehen.'},
    'key.needs_modifier': {'en': '{name} needs Ctrl, Alt or Meta, otherwise it is normal typing.',
                           'de': '{name} braucht Strg, Alt oder Meta, sonst ist es normales Tippen.'},
    'key.is_fixed': {'en': '{name} always works already.', 'de': '{name} geht ohnehin immer.'},
    'key.reserved': {'en': '{name} is needed by the terminal itself.', 'de': '{name} braucht das Terminal selbst.'},
    'key.warn_kitty': {'en': 'only in terminals with the kitty keyboard protocol',
                       'de': 'nur in Terminals mit kitty-Tastaturprotokoll'},
    'key.warn_common': {'en': 'shells and agents often use this key', 'de': 'Shells und Agenten nutzen diese Taste oft'},
    'key.warn_desktop': {'en': 'The desktop uses it for {owner}', 'de': 'Der Desktop nutzt sie für {owner}'},
    'key.restart_pi': {'en': 'Click and press the new key. Claude and Codex use it at once, Pi and OMP after a restart.',
                       'de': 'Klicken und neue Taste drücken. Claude und Codex nutzen sie sofort, Pi und OMP nach einem Neustart.'},
    'info.key.tip': {'en': 'How does the dictation key work?', 'de': 'Wie funktioniert die Diktiertaste?'},
    'info.key.note': {'en': 'Opens Whisptastic in whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice, pi-voice, Pi and OMP. Ctrl+Alt+V always works as well.',
                      'de': 'Öffnet Whisptastic in whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice, pi-voice, Pi und OMP. Strg+Alt+V geht immer zusätzlich.'},
    'info.key.change': {'en': 'Change', 'de': 'Ändern'},
    'info.key.change.text': {'en': 'Click the button, press the new key. Backspace for none, Esc cancels.',
                             'de': 'Knopf klicken, neue Taste drücken. Rücktaste für keine, Esc bricht ab.'},
    'info.key.refused': {'en': 'Refused', 'de': 'Abgelehnt'},
    'info.key.refused.text': {'en': 'Keys without Ctrl, Alt or Meta, and keys the terminal needs, like Ctrl+C or Ctrl+X.',
                              'de': 'Tasten ohne Strg, Alt oder Meta, und Tasten, die das Terminal braucht, wie Strg+C oder Strg+X.'},
    'info.key.meta': {'en': 'Meta key', 'de': 'Meta-Taste'},
    'info.key.meta.text': {'en': 'Needs a terminal that reports it (Konsole, kitty, foot, Ghostty). Check: whisptastic --key-test',
                           'de': 'Braucht ein Terminal, das sie meldet (Konsole, kitty, foot, Ghostty). Prüfen: whisptastic --key-test'},
    'info.key.agents': {'en': 'Takes effect', 'de': 'Wirkt'},
    'info.key.agents.text': {'en': 'At once in Claude and Codex. Pi after /reload, OMP after a restart.',
                             'de': 'Sofort in Claude und Codex. Pi nach /reload, OMP nach einem Neustart.'},
    # key test (whisptastic --key-test) and the relay's notice
    'keytest.found': {'en': 'Found: {what}', 'de': 'Erkannt: {what}'},
    'keytest.press': {'en': 'Press {key} (up to three times, {seconds} s each). q or Esc ends the test.', 'de': 'Drücke {key} (bis zu dreimal, je {seconds} s). q oder Esc beendet den Test.'},
    'keytest.got': {'en': 'Arrived: {what}', 'de': 'Angekommen: {what}'},
    'keytest.a_space': {'en': 'a space', 'de': 'ein Leerzeichen'},
    'keytest.no_tty': {'en': 'The key test needs a terminal: run whisptastic --key-test in the terminal you dictate in.', 'de': 'Der Tastentest braucht ein Terminal: whisptastic --key-test in dem Terminal starten, in dem du diktierst.'},
    'keytest.ok': {'en': '{key} arrives as its own key. Claude Code, Codex, Pi and OMP can use it here.', 'de': '{key} kommt als eigene Taste an. Claude Code, Codex, Pi und OMP können sie hier nutzen.'},
    'keytest.no_relay': {'en': 'This shell runs without a dictation relay (WHISPTASTIC_RELAY is not set). The dictation key only reaches agents started with whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice or pi-voice. An agent started here with claude (also claude --resume), codex, opencode, aider or agy gets the key as ordinary input and does nothing. Pi and OMP need no launcher when their extension is loaded (otherwise start Pi with pi-voice).', 'de': 'Diese Shell läuft ohne Diktat-Relay (WHISPTASTIC_RELAY ist nicht gesetzt). Die Diktiertaste erreicht nur Agenten, die mit whisptastic-agent claude, codex-voice, opencode-voice, aider-voice, agy-voice oder pi-voice gestartet wurden. Ein Agent, der hier mit claude (auch claude --resume), codex, opencode, aider oder agy startet, bekommt die Taste als normale Eingabe und tut nichts. Pi und OMP brauchen keinen Starter, wenn ihre Erweiterung geladen ist (sonst Pi mit pi-voice starten).'},
    'keytest.no_relay_limit': {'en': 'This test only sees this shell. Whether another pane of your terminal or multiplexer has a relay, it cannot tell.', 'de': 'Der Test sieht nur diese Shell. Ob ein anderer Bereich deines Terminals oder Multiplexers ein Relay hat, kann er nicht erkennen.'},
    'keytest.plain': {'en': '{key} arrived as ordinary input, not as its own key.', 'de': '{key} kam als normale Eingabe an, nicht als eigene Taste.'},
    'keytest.no_protocol': {'en': '{key} arrived as ordinary input: this terminal did not answer the question for the kitty keyboard protocol.', 'de': '{key} kam als normale Eingabe an: Das Terminal hat auf die Frage nach dem kitty-Tastaturprotokoll nicht geantwortet.'},
    'keytest.nothing': {'en': 'Nothing arrived for {key}: the desktop or the terminal itself probably takes the key.', 'de': 'Für {key} kam nichts an: Vermutlich nimmt der Desktop oder das Terminal selbst die Taste.'},
    'keytest.nothing_desktops': {'en': 'GNOME, Cinnamon, Budgie, Pantheon and COSMIC switch the keyboard layout with Meta+Space by default, sway toggles its focus mode.', 'de': 'GNOME, Cinnamon, Budgie, Pantheon und COSMIC wechseln mit Meta+Leertaste von sich aus das Tastaturlayout, sway schaltet seinen Fokusmodus um.'},
    'keytest.aborted': {'en': 'Test ended, nothing measured.', 'de': 'Test beendet, nichts gemessen.'},
    'keytest.desktop': {'en': 'The desktop uses {key} for "{owner}". Turn that shortcut off in the system settings or pick another key.', 'de': 'Der Desktop nutzt {key} für „{owner}“. Dieses Kürzel in den Systemeinstellungen abschalten oder eine andere Taste wählen.'},
    'keytest.fallback': {'en': '{fixed} works everywhere. Or pick Ctrl+letter or Ctrl+Alt+letter under Settings › Dictation key.', 'de': '{fixed} geht überall. Oder unter Einstellungen › Diktiertaste Strg+Buchstabe oder Strg+Alt+Buchstabe wählen.'},
    'keytest.probably': {'en': 'probably ', 'de': 'vermutlich '},
    'keytest.mux.herdr': {'en': 'Herdr passes the key on when the terminal around it reports it. After changing the terminal, attach Herdr again in a new window (herdr).', 'de': 'Herdr reicht die Taste weiter, wenn das Terminal darum herum sie meldet. Nach einer Änderung am Terminal Herdr in einem neuen Fenster neu verbinden (herdr).'},
    'keytest.mux.tmux': {'en': 'tmux turns Meta into Alt, so {key} cannot be told apart from the same key with Alt. Run the agent outside tmux for Meta keys.', 'de': 'tmux macht aus Meta ein Alt, {key} ist dort nicht von derselben Taste mit Alt zu unterscheiden. Für Meta-Tasten den Agenten außerhalb von tmux starten.'},
    'keytest.mux.tmux_other': {'en': 'tmux passes {key} on as its own key only with extended-keys switched on (tmux 3.2 or newer).', 'de': 'tmux reicht {key} nur mit eingeschaltetem extended-keys als eigene Taste weiter (ab tmux 3.2).'},
    'keytest.mux.zellij': {'en': 'zellij (from 0.41) passes the key on when the terminal around it reports it. Check that terminal without zellij, and that support_kitty_keyboard_protocol in config.kdl is not false.', 'de': 'zellij (ab 0.41) reicht die Taste weiter, wenn das Terminal darum herum sie meldet. Dieses Terminal ohne zellij prüfen, und dass support_kitty_keyboard_protocol in config.kdl nicht auf false steht.'},
    'keytest.mux.screen': {'en': 'GNU screen does not pass {key} on as its own key.', 'de': 'GNU screen reicht {key} nicht als eigene Taste weiter.'},
    'keytest.term.konsole': {'en': 'Konsole {probably}reports {key} from version 26.08 on, with "kitty keyboard protocol" switched on in the profile (Edit Profile › Advanced, on by default).', 'de': 'Konsole meldet {probably}{key} ab Version 26.08, wenn im Profil das kitty-Tastaturprotokoll an ist (Profil bearbeiten › Erweitert, Standard: an).'},
    'keytest.term.kitty': {'en': 'kitty {probably}reports {key}. If it does not arrive, check kitty.conf for a mapping of the key.', 'de': 'kitty meldet {probably}{key}. Kommt sie nicht an, in kitty.conf nach einer Belegung der Taste suchen.'},
    'keytest.term.wezterm': {'en': 'WezTerm {probably}needs one line in ~/.config/wezterm/wezterm.lua: config.enable_kitty_keyboard = true. Then open a new window.', 'de': 'WezTerm braucht {probably}eine Zeile in ~/.config/wezterm/wezterm.lua: config.enable_kitty_keyboard = true. Danach ein neues Fenster öffnen.'},
    'keytest.term.ghostty': {'en': 'Ghostty {probably}reports {key}. If it does not arrive, check the keybind entries in its config.', 'de': 'Ghostty meldet {probably}{key}. Kommt sie nicht an, die keybind-Einträge in seiner Konfiguration prüfen.'},
    'keytest.term.alacritty': {'en': 'Alacritty {probably}reports {key} from version 0.13 on, older versions do not.', 'de': 'Alacritty meldet {probably}ab Version 0.13 {key}, ältere Versionen nicht.'},
    'keytest.term.foot': {'en': 'foot {probably}reports {key}. If it does not arrive, check foot.ini for a binding of the key.', 'de': 'foot meldet {probably}{key}. Kommt sie nicht an, in foot.ini nach einer Belegung der Taste suchen.'},
    'keytest.term.vscode': {'en': 'The VS Code terminal {probably}reports {key} with terminal.integrated.enableKittyKeyboardProtocol turned on (VS Code 1.109 or newer). VS Code may also keep the key for its own shortcuts.', 'de': 'Das Terminal von VS Code meldet {probably}{key}, wenn terminal.integrated.enableKittyKeyboardProtocol an ist (VS Code 1.109 oder neuer). VS Code kann die Taste auch für eigene Kürzel behalten.'},
    'keytest.term.vte': {'en': 'This terminal {probably}uses VTE (GNOME Terminal, Ptyxis, Console, Tilix, Terminator, Xfce Terminal). VTE does not report {key} as its own key, there is no setting for it.', 'de': 'Dieses Terminal nutzt {probably}VTE (GNOME Terminal, Ptyxis, GNOME Console, Tilix, Terminator, Xfce-Terminal). VTE meldet {key} nicht als eigene Taste, eine Einstellung dafür gibt es nicht.'},
    'keytest.term.rio': {'en': 'Rio {probably}reports {key} (on by default from 0.2.3).', 'de': 'Rio meldet {probably}{key} (ab 0.2.3 von Haus aus).'},
    'keytest.term.contour': {'en': 'Contour {probably}reports {key}.', 'de': 'Contour meldet {probably}{key}.'},
    'keytest.term.warp': {'en': 'Warp {probably}has the kitty keyboard protocol only in newer versions, {key} there is untested.', 'de': 'Warp hat {probably}das kitty-Tastaturprotokoll nur in neueren Versionen, {key} ist dort ungeprüft.'},
    'keytest.term.tabby': {'en': 'Tabby {probably}does not report {key} to programs.', 'de': 'Tabby meldet {probably}{key} nicht an Programme.'},
    'keytest.term.terminology': {'en': 'Terminology {probably}reports {key} only in versions after 1.14.', 'de': 'Terminology meldet {probably}{key} erst in Versionen nach 1.14.'},
    'keytest.term.xterm': {'en': 'xterm {probably}does not report {key} as its own key.', 'de': 'xterm meldet {key} {probably}nicht als eigene Taste.'},
    'keytest.term.hidden': {'en': '{mux} hides which terminal runs around it. Run whisptastic --key-test once in that terminal without {mux}.',
                            'de': '{mux} verdeckt, welches Terminal darum herum läuft. whisptastic --key-test einmal in diesem Terminal ohne {mux} starten.'},
    'keytest.term.unknown': {'en': 'Terminal not recognised. {key} needs the kitty keyboard protocol, for example kitty, foot, Ghostty, Konsole 26.08, or WezTerm with one setting.', 'de': 'Terminal nicht erkannt. {key} braucht das kitty-Tastaturprotokoll, etwa kitty, foot, Ghostty, Konsole 26.08 oder WezTerm mit einer Einstellung.'},
    'keytest.name.konsole': {'en': 'Konsole', 'de': 'Konsole'},
    'keytest.name.kitty': {'en': 'kitty', 'de': 'kitty'},
    'keytest.name.wezterm': {'en': 'WezTerm', 'de': 'WezTerm'},
    'keytest.name.ghostty': {'en': 'Ghostty', 'de': 'Ghostty'},
    'keytest.name.alacritty': {'en': 'Alacritty', 'de': 'Alacritty'},
    'keytest.name.foot': {'en': 'foot', 'de': 'foot'},
    'keytest.name.vscode': {'en': 'VS Code terminal', 'de': 'VS-Code-Terminal'},
    'keytest.name.vte': {'en': 'VTE terminal', 'de': 'VTE-Terminal'},
    'keytest.name.rio': {'en': 'Rio', 'de': 'Rio'},
    'keytest.name.contour': {'en': 'Contour', 'de': 'Contour'},
    'keytest.name.warp': {'en': 'Warp', 'de': 'Warp'},
    'keytest.name.tabby': {'en': 'Tabby', 'de': 'Tabby'},
    'keytest.name.terminology': {'en': 'Terminology', 'de': 'Terminology'},
    'keytest.name.xterm': {'en': 'xterm', 'de': 'xterm'},
    'keytest.name.unknown': {'en': 'unknown terminal', 'de': 'unbekanntes Terminal'},
    'keytest.name.herdr': {'en': 'Herdr', 'de': 'Herdr'},
    'keytest.name.tmux': {'en': 'tmux', 'de': 'tmux'},
    'keytest.name.zellij': {'en': 'zellij', 'de': 'zellij'},
    'keytest.name.screen': {'en': 'screen', 'de': 'screen'},
    'relay.no_protocol': {'en': '{key} cannot reach the agent as its own key in this terminal, it arrives as ordinary input. {fixed} works. Details and help: whisptastic --key-test', 'de': '{key} kommt in diesem Terminal nicht als eigene Taste beim Agenten an, sondern als normale Eingabe. {fixed} geht. Details und Hilfe: whisptastic --key-test'},
    'info.dict.tip': {'en': 'How does the dictionary work?', 'de': 'Wie funktioniert das Wörterbuch?'},
    'info.dict.note': {'en': 'Whisptastic writes these words the way you enter them.',
                       'de': 'Whisptastic schreibt diese Wörter so, wie du sie einträgst.'},
    'info.dict.word': {'en': 'Word alone', 'de': 'Nur Wort'},
    'info.dict.word.text': {'en': 'Spelling hint, Whisper models only. Parakeet ignores it.',
                            'de': 'Schreibhinweis, nur für Whisper-Modelle. Parakeet ignoriert ihn.'},
    'info.dict.rule': {'en': 'Heard → word', 'de': 'Gehört → Wort'},
    'info.dict.rule.text': {'en': 'Replaced after recognition, with every model, whole words only.',
                            'de': 'Wird nach der Erkennung ersetzt, bei jedem Modell, nur ganze Wörter.'},
    'info.dict.case': {'en': 'Capitals', 'de': 'Großschreibung'},
    'info.dict.case.text': {'en': 'Heard ignores them. The word is written exactly as entered, so enter "Codex", not "codex".',
                            'de': 'Bei Gehört egal. Das Wort wird genau so geschrieben, also „Codex“ statt „codex“ eintragen.'},
    'info.dict.limits': {'en': 'Limits', 'de': 'Grenzen'},
    'info.dict.limits.text': {'en': '500 entries, 100 characters per side.', 'de': '500 Einträge, 100 Zeichen je Seite.'},
    'info.dict.file': {'en': 'File: {path}, also editable in any editor', 'de': 'Datei: {path}, auch in jedem Editor bearbeitbar'},
    # dictionary
    'row.dictionary': {'en': 'Dictionary', 'de': 'Wörterbuch'},
    'row.symbols': {'en': 'Spoken symbols', 'de': 'Gesprochene Zeichen'},
    'sub.symbols': {'en': 'Say "slash" for /, "percent sign" for %', 'de': 'Sag „Schrägstrich“ für /, „Prozentzeichen“ für %'},
    'info.symbols.tip': {'en': 'Which words become symbols?', 'de': 'Welche Wörter werden zu Zeichen?'},
    'info.symbols.note': {'en': 'With every model. An own dictionary entry for the same words wins.',
                          'de': 'Bei jedem Modell. Ein eigener Wörterbuch-Eintrag für dieselben Wörter geht vor.'},
    'info.symbols.foot': {'en': 'A slash joins the words next to it: "src slash main" becomes src/main. '
                                '"Percent" alone stays a word.',
                          'de': 'Ein Schrägstrich verbindet die Wörter daneben: „src Schrägstrich main“ wird src/main. '
                                '„Prozent“ allein bleibt ein Wort.'},
    'sub.dictionary.0': {'en': 'Words Whisptastic should spell your way', 'de': 'Wörter, die Whisptastic so schreibt wie du'},
    'sub.dictionary.1': {'en': '1 entry', 'de': '1 Eintrag'},
    'sub.dictionary.n': {'en': '{count} entries', 'de': '{count} Einträge'},
    'dict.edit': {'en': 'Edit …', 'de': 'Bearbeiten …'},
    'dict.title': {'en': 'Dictionary', 'de': 'Wörterbuch'},
    'dict.explain': {'en': 'A word alone helps Whisper spell it. With "heard" it is replaced after recognition, '
                           'whole words only, with every model.',
                     'de': 'Ein Wort allein hilft Whisper beim Schreiben. Mit „Gehört“ wird es nach der Erkennung '
                           'ersetzt, nur ganze Wörter, bei jedem Modell.'},
    'dict.add_title': {'en': 'New entry', 'de': 'Neuer Eintrag'},
    'dict.heard': {'en': 'Heard (optional)', 'de': 'Gehört (optional)'},
    'dict.word': {'en': 'Written as', 'de': 'Geschrieben als'},
    'dict.add': {'en': 'Add', 'de': 'Hinzufügen'},
    'dict.entries': {'en': 'Entries', 'de': 'Einträge'},
    'dict.empty': {'en': 'No entries yet.', 'de': 'Noch keine Einträge.'},
    'dict.hint_only': {'en': 'hint, Whisper only', 'de': 'Hinweis, nur Whisper'},
    'dict.remove': {'en': 'Remove', 'de': 'Entfernen'},
    'dict.open_file': {'en': 'Open file', 'de': 'Datei öffnen'},
    'dict.invalid_lines': {'en': 'Ignored lines: {lines}', 'de': 'Ignorierte Zeilen: {lines}'},
    'dict.invalid_entry': {'en': 'Not added. Heard and a word alone need letters or digits, at most 100 characters, '
                                 'no "->", and heard must differ from the word.',
                           'de': 'Nicht hinzugefügt. Gehört und ein Wort allein brauchen Buchstaben oder Ziffern, '
                                 'höchstens 100 Zeichen, kein „->“, und Gehört muss sich vom Wort unterscheiden.'},
    'dict.full': {'en': 'The dictionary is full (500 entries).', 'de': 'Das Wörterbuch ist voll (500 Einträge).'},
    'dict.changed': {'en': 'The file changed in the meantime. This is its current content.',
                     'de': 'Die Datei hat sich inzwischen geändert. Das ist ihr aktueller Inhalt.'},
    'dict.unwritable': {'en': 'The dictionary file cannot be written.',
                        'de': 'Die Wörterbuch-Datei lässt sich nicht schreiben.'},
    'dict.unreadable': {'en': 'The dictionary file is not a normal file and is not used.',
                        'de': 'Die Wörterbuch-Datei ist keine normale Datei und wird nicht genutzt.'},
    'dict.too_big': {'en': 'The dictionary file is larger than 64 KiB and is not used.',
                     'de': 'Die Wörterbuch-Datei ist größer als 64 KiB und wird nicht genutzt.'},
    'dict.not_utf8': {'en': 'The dictionary file is not UTF-8 and is not used.',
                      'de': 'Die Wörterbuch-Datei ist kein UTF-8 und wird nicht genutzt.'},
    'dict.no_editor': {'en': 'No program opens text files. The file is {path}',
                       'de': 'Kein Programm öffnet Textdateien. Die Datei liegt unter {path}'},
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
    'row.hardware': {'en': 'Hardware', 'de': 'Hardware'},
    'sub.hardware_gpu': {'en': 'Graphics card · {gpu}', 'de': 'Grafikkarte · {gpu}'},
    'sub.hardware_cpu': {'en': 'Processor · {threads} threads', 'de': 'Prozessor · {threads} Threads'},
    'sub.cpu': {'en': '{cores} cores · {threads} threads', 'de': '{cores} Kerne · {threads} Threads'},
    'sub.cores': {'en': 'Threads for recognition · {threads} available',
                  'de': 'Threads für die Erkennung · {threads} verfügbar'},
    'hw.cpu_unknown': {'en': 'Unknown processor', 'de': 'Unbekannter Prozessor'},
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
    # Terminal relay and editor adapters (Claude Code, Codex)
    'relay.not_taken': {'en': 'The agent did not take the text. Close any open dialog in the agent, then {keys} inserts it.',
                        'de': 'Der Agent hat den Text nicht übernommen. Offenen Dialog im Agenten schließen, dann fügt {keys} '
                              'ihn ein.'},
    'relay.editor_open': {'en': 'Your editor is open. The dictation goes into the draft as soon as you close it.', 'de': 'Dein Editor ist offen. Das Diktat kommt in den Entwurf, sobald du ihn schließt.'},
    'relay.agent_busy': {'en': 'The agent is busy or asks a question. The dictation goes into the draft as soon as it '
                               'waits for your next message.',
                         'de': 'Der Agent ist beschäftigt oder stellt eine Frage. Das Diktat kommt in den Entwurf, '
                               'sobald er auf deine nächste Nachricht wartet.'},
    'relay.failed': {'en': 'Dictation failed. Nothing inserted.', 'de': 'Diktat fehlgeschlagen. Nichts eingefügt.'},
    # Dictation window after the text went to the relay (voice.py --relay)
    'window.kicker.handover': {'en': 'Handover', 'de': 'Übergabe'},
    'window.kicker.waiting': {'en': 'Waiting', 'de': 'Wartet'},
    'window.delivering': {'en': 'Inserting …', 'de': 'Wird eingefügt …'},
    'window.delivering.detail': {'en': 'Into {agent}', 'de': 'In {agent}'},
    'window.late': {'en': '{agent} has not taken the text yet …', 'de': '{agent} übernimmt den Text noch nicht …'},
    'window.waiting': {'en': 'Waiting for {agent}', 'de': 'Wartet auf {agent}'},
    'window.waiting.busy': {'en': 'The text comes as soon as {agent} is ready. × closes this window, the text still comes.',
                            'de': 'Der Text kommt, sobald {agent} bereit ist. × schließt das Fenster, der Text kommt trotzdem.'},
    'window.waiting.editor': {'en': 'The text comes as soon as you close your editor. × closes this window, the text '
                                    'still comes.',
                              'de': 'Der Text kommt, sobald du deinen Editor schließt. × schließt das Fenster, der Text '
                                    'kommt trotzdem.'},
    'window.not_taken': {'en': 'Not taken', 'de': 'Nicht übernommen'},
    'window.not_taken.detail': {'en': 'A dialog is open in {agent}. Close it, then {keys} inserts the text. It is kept for '
                                      '{minutes} minutes.',
                                'de': 'In {agent} ist ein Dialog offen. Schließen, dann fügt {keys} den Text ein. Er bleibt '
                                      '{minutes} Minuten erhalten.'},
    'window.not_taken.aider': {'en': 'Aider is not waiting for a message. Once it is: {keys}. The text is kept for '
                                     '{minutes} minutes.',
                               'de': 'Aider wartet gerade nicht auf eine Nachricht. Sobald es bereit ist: {keys}. Der '
                                     'Text bleibt {minutes} Minuten erhalten.'},
    'window.failed': {'en': 'Dictation failed', 'de': 'Diktat fehlgeschlagen'},
    'window.failed.detail': {'en': 'Nothing inserted.', 'de': 'Nichts eingefügt.'},
    'window.closes': {'en': 'Esc or × closes', 'de': 'Esc oder × schließt'},
    'window.keys': {'en': '{key} or {fixed}', 'de': '{key} oder {fixed}'},
    'editor.failed': {'en': 'Local dictation failed. Draft not changed.',
                      'de': 'Lokales Diktat fehlgeschlagen. Entwurf nicht verändert.'},
    'editor.no_terminal': {'en': 'No terminal to open an editor in. Draft not changed.',
                           'de': 'Kein Terminal, in dem ein Editor öffnen könnte. Nichts verändert.'},
    'editor.no_fallback': {'en': 'No editor found. Set $VISUAL or $EDITOR, or install nano.',
                           'de': 'Kein Editor gefunden. $VISUAL oder $EDITOR setzen oder nano installieren.'},
}

_current = ['en']


def system_language():
    """'de' or 'en' from the desktop locale; harness processes run with LANG=C, so files count too."""
    candidates = [os.environ.get(name, '') for name in ('LC_ALL', 'LC_MESSAGES', 'LANG', 'LANGUAGE')]
    for path, keys in ((Path.home() / '.config/plasma-localerc', ('LANGUAGE=', 'LANG=')),
                       (Path.home() / '.config/locale.conf', ('LANG=',)),  # systemd, per user (GNOME)
                       (Path('/etc/locale.conf'), ('LANG=',)),  # systemd: Fedora, Arch
                       (Path('/etc/default/locale'), ('LANG=',))):  # Debian, Ubuntu
        raw = read_small(path, MAX_SETTINGS)
        for line in (raw or b'').decode('utf-8', errors='replace').splitlines()[:50]:
            if line.startswith(keys):
                candidates.append(line.split('=', 1)[1].strip().strip('"'))
    for value in candidates:
        value = value.split(':')[0].lower()
        if value and not value.startswith(('c.', 'posix')) and value not in ('c',):
            return 'de' if value.startswith('de') else 'en'
    return 'en'


MAX_SETTINGS = 64 * 1024


def read_small(path, limit):
    """Bytes of a regular file up to limit, None for anything else: missing, not a regular file (a pipe would block),
    larger than limit."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            raw = os.read(fd, limit + 1)
        finally:
            os.close(fd)
    except OSError:
        return None
    return raw if len(raw) <= limit else None


def read_settings(path):
    """settings.json as a dict, {} for anything else: what read_small refuses, not JSON, nested too deep. A preference
    must never stop dictation or the terminal relay."""
    raw = read_small(path, MAX_SETTINGS)
    try:
        data = json.loads(raw.decode('utf-8')) if raw is not None else {}
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def configured():
    choice = read_settings(SETTINGS).get('ui_language', 'auto')
    return choice if choice in CHOICES else 'auto'


def resolve(choice):
    return choice if choice in LANGUAGES else system_language()


def set_language(code):
    _current[0] = code if code in LANGUAGES else 'en'


def language():
    return _current[0]


def t(key, /, **values):
    text = STRINGS[key][_current[0]]
    return text.format(**values) if values else text


set_language(resolve(configured()))
