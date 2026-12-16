# Bedienung

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · **Bedienung** · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

## Ansichten

Whisptastic schwebt als Overlay-Ebene über dem Chat (`gtk4-layer-shell`, getestet unter KDE Plasma, andere Layer-Shell-Desktops
wie Sway oder Hyprland ungetestet), ohne Eintrag in der Taskleiste. Sonst, zum Beispiel unter GNOME, öffnet sich ein normales
Fenster mit derselben Oberfläche.

- **Standard**: großer Timer, Live-Punkt, Welle, Tastenhinweise, Aufnahme/Pause- und Fertig-Knopf.
- **Mini**: eine kompakte Leiste mit Timer, Welle, Aufnahme/Pause und Fertig.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="../screenshots/mini-de-light.png">
    <img alt="Whisptastic Mini-Ansicht" src="../screenshots/mini-de-dark.png" width="460">
  </picture>
</p>

Bei einem Fehler oder einer Warnung (stummes Mikro, Ersatz-Mikro, Zeit fast um, Rückfrage) wechselt Whisptastic von
selbst in die Standard-Ansicht. Hell und dunkel folgen dem System, auch während das Fenster offen ist (GTK 4.20 oder neuer).

**Verschieben:** irgendeine freie Stelle greifen und ziehen. Die Position wird gespeichert und bleibt zwischen den
Leisten.

## Tasten

| Taste | Macht |
| --- | --- |
| **Space** | hängt vom Space-Modus ab (unten), reagiert beim Drücken |
| **Rechte Strg** | im bereiten Fenster ohne vorherige Abschnitte: kurzes Tippen (< 250 ms) startet freihändig, der nächste einzelne Tipp beendet und erkennt beim Loslassen; Kürzel wie Strg+C lassen die Aufnahme weiterlaufen; Halten ab 250 ms nimmt bis zum Loslassen auf und erkennt einmal lokal (in den Einstellungen abschaltbar) |
| **Enter** | startet freihändig, oder beendet und erkennt den Text |
| **Rücktaste** | verwirft die Aufnahme, auch während der Erkennung. Ab 30 s Audio: zweimal innerhalb von 2,5 s drücken |
| **M** | nächster Space-Modus |
| **P** | Standard ↔ Mini (auch der Bild-im-Bild-Knopf, in Mini der Pfeile-Knopf) |
| **S** | Einstellungen (nur bei ausgeschaltetem Mikro) |
| **R** | letztes Diktat erneut einfügen (nur Terminal-Agenten, siehe unten) |
| **Esc** | schließen und verwerfen. Ab 30 s Audio, auch während der Erkennung: zweimal innerhalb von 2,5 s drücken. Der ×-Knopf fragt genauso |

Der Mikrofon-Chip oben öffnet ein Menü mit allen Mikrofonen. Umschalten geht zwischen zwei Aufnahmen.

### Space-Modi

Oben im Fenster, werden gespeichert.

- **Space pausiert** (Standard): Space startet, Space pausiert, Space macht weiter. Nur Enter erkennt den Text.
- **Space beendet**: Space startet, das zweite Space beendet und erkennt den Text.
- **Space halten**: sprechen, solange Space gedrückt ist, Loslassen pausiert, Enter erkennt den Text.

## Im Alltag

- Der Live-Punkt pulsiert, sobald wirklich Ton ankommt, etwa 0,2 s nach dem Start. Ab dann sprechen.
- 0,4 s nach dem Öffnen werden Tasten ignoriert, damit ein Space, das noch ins Terminal getippt wird, nicht das Mikro startet.
- Wechsel in ein anderes Fenster: Aufnahme und Erkennung laufen weiter, der Entwurf kommt trotzdem an. Im Modus
  **Space halten** sowie bei **Rechter Strg** (Halten und Freihand) pausiert der Fensterwechsel ohne automatische Übergabe, damit das Mikrofon nicht unbemerkt offen bleibt.
- Höchstens **15 Minuten** pro Diktat. 1 Minute vorher kommt ein Hinweis. Bei 15:00 pausiert Whisptastic, Enter erkennt den
  Text. Pausierte Aufnahmen laufen nicht ab.
- Fällt ein Abschnitt aus (Gerät abgezogen, Signal weg), geht nur dieser Abschnitt verloren.
- Nach 2 s fast ohne Signal (unter −72 dBFS) sagt Whisptastic Bescheid: Mikro stumm oder Verstärkung auf null?
- Der Entwurf wird an Text angehängt, der schon im Eingabefeld steht, mit einer Leerzeile dazwischen.
- Text, der mit `/`, `!` oder `#` anfangen würde, bekommt `Diktat: ` davor. So wird Diktiertes nie als Befehl ausgeführt.
- In `whisptastic-agent claude`, `codex-voice`, `opencode-voice` und `aider-voice` bleibt das Fenster nach Enter offen, bis der
  Editor die Entwurfsdatei geschrieben hat (die sichtbare Anzeige im Zielprogramm hängt davon ab, dass das Ziel sie
  einliest): „Wird eingefügt …“ (meist Sekundenbruchteile), „Wartet auf <Agent>“, solange der Agent beschäftigt oder
  dein eigener Editor offen ist, nach 2 s ein neutraler Hinweis und nach 6 s ein rotes **Nicht übernommen** mit dem
  Ausweg. Die Tastatur ist sofort wieder im Terminal, Esc erreicht das Fenster dann nicht mehr: mit × schließen (der Text
  kommt trotzdem). Bei einem roten Fehler schließt ein Esc den offenen Dialog im Agenten (etwa die Befehlsliste in
  OpenCode) und das Fenster; eingefügt wird nichts, die im Fehler genannte Diktiertaste fügt den Text ein. Ein Fehler
  schließt nach 30 s.
- In Pi und OMP schließt das Fenster nach Enter sofort; die Erweiterung wartet dann das Prozessende ab, prüft, ob
  Sitzung und Eingabefeld unverändert sind (andernfalls bricht sie ab), fügt den Entwurf ohne Abschicken ein und
  bestätigt das Einfügen im Chat. Strg+Z im Agenten schließt das Fenster; eine noch laufende Aufnahme wird verworfen,
  ein fertiger Text kommt mit der nächsten Diktiertaste erneut.
- **Letztes Diktat erneut.** Das Relay der Terminal-Agenten hält den zuletzt diktierten Text nur in seinem Arbeitsspeicher
  (siehe [sicherheit.md](sicherheit.md)). Ging ein Diktat im Agenten schief (Entwurf verworfen, falsche Eingabe), das
  Fenster mit der Diktiertaste öffnen und vor jeder Aufnahme **R** drücken (oder den Pfeil-Knopf oben in der Standard-Ansicht): Derselbe Text
  kommt wieder in den Entwurf des Agenten, mit allen üblichen Warteregeln. Mit dem Ende der Sitzung ist er weg. Ohne die
  schwebende Ebene bietet das Fenster es nicht an.

## Einstellungen

Öffnen mit **S** oder dem Zahnrad. Änderungen gelten sofort und landen in `~/.config/whisptastic/settings.json`
(Rechte 600). Ungültige Werte werden ignoriert, dann gilt der Standard.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="../screenshots/settings-de-light.png">
    <img alt="Whisptastic-Einstellungen" src="../screenshots/settings-de-dark.png" width="460">
  </picture>
</p>

| Feld | Werte | Standard |
| --- | --- | --- |
| `microphone` | `"auto"` oder ein PipeWire-Knotenname | `"auto"`, das Standard-Mikrofon des Systems |
| `model` | Dateiname aus dem Katalog, siehe [modelle.md](modelle.md) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` |
| `gpu` | `true`, `false` | `true`, ohne passende Karte Rückfall auf den Prozessor |
| `threads` | 1 bis 64, begrenzt auf die nutzbaren Prozessor-Threads | `4`, nur ohne Grafikkarte genutzt |
| `space_mode` | `"pause"`, `"tap"`, `"hold"` | `"pause"` |
| `right_ctrl_dictation` | `true`, `false` | `true`, rechte Strg im aktiven Diktierfenster (Tippen oder Halten ab 250 ms) |
| `start_view` | `"studio"` (Standard), `"pill"` (Mini) | `"studio"` |
| `placement` | `"top"`, `"center"`, `"bottom"`, `"last"` | `"last"`, wo du es zuletzt hingezogen hast |
| `position` | 0 bis 1, waagerechte Mitte als Anteil der Bildschirmbreite | `0.5` |
| `lift` | 0 bis 1, Abstand unten als Anteil der freien Höhe | 28 px über der Leiste |
| `ui_language` | `"auto"`, `"en"`, `"de"` | `"auto"`, folgt dem System |
| `error_sound` | `"off"`, `"bell"`, `"error"`, `"serious"` | `"serious"` (Fehler deutlich) |

Im Einstellungsfenster gibt es außerdem einen **Mikrotest**: eine Pegelanzeige in Ampelfarben. Grün passt, Gelb ist zu
leise, Rot heißt kein Signal oder Übersteuerung (ab −0,5 dBFS). Er endet nach 30 s oder beim Schließen. Nichts wird
gespeichert. Das **i** neben der Modellliste erklärt jedes Modell. **Fehlerton** hat einen Abspielknopf und ein **i**, das sagt, wann er
kommt: bei einer gescheiterten Aufnahme oder einem gescheiterten Diktat und wenn der Agent den Text nicht übernommen hat.

**Hardware** ist beim Öffnen zugeklappt; die Zeile zeigt die gewählte Hardware, Grafikkarte oder Prozessor.
Aufgeklappt schaltest du dort die Grafikkarte an oder aus und stellst die Prozessor-Threads ein. Die Liste
scrollt, so bleibt das Fenster kompakt.

## Mikrofone und Bluetooth

- Die Geräteliste kommt bei jedem Start frisch von PipeWire, in den Einstellungen alle 2 s. Gelesen werden nur
  Metadaten (`pw-dump`), kein Ton.
- Namen erscheinen wie in den Audioeinstellungen des Systems, mit Anschlussart, zum Beispiel `USB Microphone Analoges Stereo · USB`.
- **Automatisch** folgt dem Systemstandard (`default.audio.source`). Gibt es keinen, gewinnt das Gerät mit der höchsten
  Priorität.
- Fehlt ein fest gewähltes Gerät, nimmt Whisptastic den Systemstandard und sagt das neben dem Timer.
- **Bluetooth-Headsets** erscheinen, sobald sie ein Mikro anbieten (Profil Headset/HFP). Läuft nur das Musikprofil
  (A2DP), zeigen die Einstellungen, wie man umschaltet. Sperrt eine WirePlumber-Regel das Headset-Profil absichtlich,
  meldet Whisptastic „Mikrofon im System deaktiviert“ und nimmt ein anderes Mikro. Getestet mit einem Bluetooth-Headset.
