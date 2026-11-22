# Whisptastic – lokales Diktat für HerdR

[English](README.md) · **Deutsch**

[![Tests](https://github.com/LabHali/whisptastic/actions/workflows/tests.yml/badge.svg)](https://github.com/LabHali/whisptastic/actions/workflows/tests.yml)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-de-light.png">
    <img alt="Whisptastic während einer Aufnahme: Timer, Welle, Aufnahme- und Fertig-Knopf" src="docs/screenshots/studio-de-dark.png" width="480">
  </picture>
</p>

Whisptastic (bis 21.11.2026 „VOX“) ist ein Diktat-Overlay für Pi, OMP und Claude Code in HerdR (Fedora, KDE Plasma, Wayland). Du sprichst, Whisptastic erkennt den Text auf deinem eigenen Rechner und legt ihn als **bearbeitbaren Entwurf** in den Chat.

Zusagen, die der Code einhält und die Tests prüfen:

- **Audio bleibt lokal.** Aufnahme und Erkennung laufen in abgeschotteten Umgebungen ohne Netzwerk. Audio existiert nur als namenlose Datei im Arbeitsspeicher.
- **Nie automatisch senden.** Whisptastic fügt nur einen Entwurf ein. Abschicken kann nur dein eigenes Enter im Chat.
- **Mikrofon nur auf ausdrückliche Aktion.** Es läuft nur nach Space/Enter in Whisptastic oder nach „Test“ in den Einstellungen.

Warum lokal: Die Stimme ist ein biometrisches Merkmal und verrät mehr über dich als der Text. Whisptastic behält die Aufnahme auf deinem Rechner. Was du danach an einen Chat-Dienst schickst, ist der Text, den du gelesen und bewusst abgeschickt hast; mit Harnesses, die lokale Sprachmodelle nutzen, bleibt auch er lokal.

Stand: 22.11.2026 · whisper.cpp v1.9.5 · Standardmodell Parakeet TDT 0.6B v3 (q4_k) auf der Grafikkarte.

---

## 1. Auf einem neuen Gerät einrichten

Voraussetzungen: Fedora mit KDE Plasma (Wayland), PipeWire. Grafikkarte optional, unterstützt ist **AMD** (Mesa RADV). Ohne AMD-Grafikkarte rechnet Whisptastic auf dem Prozessor.

**Schritt 1 – Herunterladen.**

```sh
git clone https://github.com/LabHali/whisptastic.git
```

Oder den Ordner `~/.local/share/herdr-voice/` von einem anderen Gerät kopieren (ohne `__pycache__`). **Modelle nicht kopieren**, das Installationsskript lädt sie neu und prüft sie.

**Schritt 2 – Pakete installieren** (einmalig, braucht `sudo`):

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake gcc-c++
# für die Grafikkarte (empfohlen bei AMD):
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers
# nur für die Integrationstests:
sudo dnf install espeak-ng ffmpeg
```

**Schritt 3 – Prüfen und installieren:**

```sh
cd whisptastic   # bzw. der kopierte Ordner
./install.sh --check   # zeigt nur, was fehlt; ändert nichts
./install.sh           # richtet alles ein; erneutes Ausführen ist gefahrlos
```

Das Skript macht Folgendes:

- prüft die Pakete;
- kopiert die Programmdateien nach `~/.local/share/herdr-voice/`;
- lädt whisper.cpp **v1.9.5** nach `~/.local/src/whisper.cpp` und baut es für den Prozessor (`build/`) und, wenn möglich, für die Grafikkarte (`build-vulkan/`);
- lädt das Standardmodell (Parakeet q4_k) und mit `--model <id>` weitere Modelle aus `models.json` in einen leeren Ordner im Modellverzeichnis, prüft **Größe und SHA256-Prüfsumme** und verschiebt es erst danach schreibgeschützt (`444`) an seinen Platz;
- installiert Starter, Icon und Startmenü-Eintrag mit den Pfaden dieses Geräts;
- legt die Pi/OMP-Erweiterungen an, falls Pi bzw. OMP installiert sind;
- startet die Tests.

Weicht eine Prüfsumme ab oder ist `models.json` fehlerhaft, bricht es ab und benutzt nichts davon. Die App selbst prüft bei jedem Start die Größe gegen den Katalog (kostet nichts, fängt halbe Kopien und gleichnamige Dateien aus anderen Download-Skripten ab); die SHA256 prüft `install.sh` bzw. `./install.sh --check`.

**Schritt 4 – Zwei Einträge von Hand ergänzen.** Das Skript überschreibt bestehende Konfigurationen bewusst nicht und meldet sie als `TODO`.

- `~/.claude/keybindings.json`: im Kontext `Chat` ergänzen bzw. die Datei so anlegen:
  ```json
  {
    "$schema": "https://json.schemastore.org/claude-code-keybindings.json",
    "bindings": [
      { "context": "Chat",
        "bindings": { "ctrl+g": "chat:externalEditor", "ctrl+x ctrl+e": "chat:externalEditor",
                      "ctrl+alt+v": "chat:externalEditor" } }
    ]
  }
  ```
- WezTerm (`~/.config/wezterm/wezterm.lua`), in die `keys`-Liste. Die Zeile sendet nur eine Tastensequenz, kein Enter:
  ```lua
  { key = 'v', mods = 'CTRL|ALT', action = act.SendString '\x1b[118;7u' },
  ```

**Schritt 5 – Neu laden.** In Pi `/reload` eingeben, OMP neu starten, Claude künftig mit `claude-voice` starten. Danach zeigt `./install.sh --check` „Whisptastic ist vollständig eingerichtet“.

**Schritt 6 – Kurz testen.** Whisptastic öffnen (siehe unten), **S** drücken, „Test“ wählen und sprechen. Der Pegelbalken muss grün werden.

---

## 2. Bedienung

**Öffnen:**

| Wo | Wie |
|---|---|
| Pi / OMP | im freien Chat **Strg+Alt+V**, oder `/voice` (Pi) bzw. `/voice-local` (OMP) |
| Claude Code | Claude mit `claude-voice` starten (Argumente wie `--resume` werden durchgereicht), dann **Strg+Alt+V**; Ausweichtaste **Strg+G** |
| Ohne Harness | Startmenü › **Whisptastic**. Der Text erscheint in einer Vorschau und wird nur über den Kopierknopf in die Zwischenablage übernommen |

**Ansicht:** Whisptastic schwebt als Ebene über dem Chat (KDE-Overlay-Ebene über `gtk4-layer-shell`), unten am Bildschirm, ohne Taskleisten-Eintrag. Der Chat dahinter bleibt sichtbar.

- **Standard** (im Code `studio`): großer Timer, Live-Punkt (pulsiert, sobald Ton ankommt), Welle, Fußleiste mit Tasten und zwei runden Knöpfen wie in Mini: Aufnahme (roter Punkt) bzw. Pause und **Fertig** (Haken).
- **Mini** (im Code `pill`): kompakte Leiste mit Timer, Welle, Aufnahme/Pause und Fertig.

  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/mini-de-light.png">
    <img alt="Mini-Ansicht von Whisptastic" src="docs/screenshots/mini-de-dark.png" width="460">
  </picture>

  Bei einem Fehler oder einer Warnung (stummes Mikrofon, Ersatzmikrofon, Restzeit, Rückfrage) wechselt Whisptastic von selbst in die Standardansicht.
- Einstellungen › **Bedienung**: **Ansicht beim Öffnen** (`start_view`: `studio`/`pill`, Vorgabe Standard) und **Position** (`placement`: `top` Oben Mitte, `center` Bildschirmmitte, `bottom` Unten Mitte, `last` Letzte Position, Vorgabe). Wer das Fenster bei Oben oder Unten wegzieht, wechselt damit auf Letzte Position; die Stelle wird gemerkt und beim nächsten Öffnen benutzt.
- **Verschieben**: auf eine freie Fläche klicken (die Hand schließt sich) und frei in alle Richtungen ziehen. Die Position wird gespeichert (`position`, `lift`) und auf den Bereich zwischen den Leisten begrenzt.
- **Hell/Dunkel** folgt der Systemeinstellung, auch während Whisptastic offen ist.
- Ohne `gtk4-layer-shell` öffnet sich ein normales Fenster mit derselben Oberfläche.
- **Claude bleibt sichtbar** (gemessen am 22.11.2026 mit Claude Code 2.1.328):
  - **Klassischer Modus** (Standard, ohne `"tui": "fullscreen"`), jedes Terminal: Für den externen Editor schaltet Claude auf einen leeren Zweitbildschirm, das Gespräch bleibt im Hauptbildschirm. `claude-editor` schaltet während des Diktats dorthin zurück (`ESC[?1049l`) und vor der Rückgabe wieder um. Nichts davon erreicht Claudes Eingabe.
  - **Vollbild-Modus** (`"tui": "fullscreen"`): Claude löscht seinen Bildschirm vor dem Editor selbst (`ESC[2J`). Ohne Hilfe bleibt das Terminal deshalb leer, solange Whisptastic offen ist.
  - **Mit Herdr** (beide Modi): `./install.sh --herdr` legt Strg+Alt+V auf `claude-editor --overlay` (mit Sicherung der Config). Whisptastic öffnet sich, ohne Claude anzufassen. Erst wenn der Text fertig ist, geht **nur Strg+G** an genau dieses Pane, und Claudes Editor-Aufruf übernimmt den Text sofort als Entwurf. Der Text liegt dazwischen in `$XDG_RUNTIME_DIR/whisptastic-pending/` (0700/0600, atomar geschrieben, nur 15 s nach dem eigenen Strg+G angenommen). Kein Text und kein Enter gehen ans Terminal. In Pi, OMP oder einer Shell wird Strg+Alt+V unverändert weitergereicht.

**Tasten in Whisptastic:**

| Taste | Wirkung |
|---|---|
| **Space** | je nach Modus (siehe unten); startet schon beim Drücken |
| **Enter** | startet freihändig bzw. beendet die Aufnahme und transkribiert |
| **Rücktaste** | verwirft die Aufnahme, auch während der Transkription; ab 30 s Aufnahme zweimal drücken (innerhalb von 2,5 s) |
| **M** | Leertastenmodus wechseln |
| **P** / Bild-im-Bild-Symbol oben rechts, in Mini die Pfeile nach außen | Standard ↔ Mini |
| **S** / Zahnrad | Einstellungen (nur bei ausgeschaltetem Mikrofon; die Ebene tritt solange zur Seite) |
| Mikrofon-Chip | Menü mit allen Mikrofonen, Haken am gewählten; unten „Pegeltest und Einstellungen …“. Wechsel nur zwischen Aufnahmen |
| **Esc** / × | schließen und verwerfen |

**Leertastenmodi** (oben im Fenster, gespeichert; benannt nach dem, was Space tut):

- **Space pausiert** / *Space pauses* (Standard): Space startet, Space pausiert, Space nimmt weiter auf, erst Enter transkribiert.
- **Space beendet** / *Space finishes*: Space startet, zweites Space beendet und transkribiert.
- **Space halten** / *Hold Space*: Space gedrückt halten zum Sprechen, Loslassen pausiert, Enter transkribiert.

**Sprache der Oberfläche:** Einstellungen › Allgemein › Sprache: *Automatisch* (folgt der Systemsprache), *English* oder *Deutsch*. Wirkt sofort, auch auf Fehlermeldungen und die Hinweise in Pi/OMP. Gespeichert als `ui_language`.

**Verhalten im Alltag:**

- Der Live-Punkt pulsiert erst, wenn wirklich Ton ankommt (der Recorder braucht ca. 0,2 s). Ab dann sprechen.
- In den ersten 0,4 s nach dem Öffnen des Fensters werden Tasten ignoriert, damit ein noch ins Terminal getipptes Leerzeichen kein Mikrofon startet.
- **Fensterwechsel**: Aufnahme (Pausieren/Tippen) und Transkription laufen im Hintergrund weiter, der Entwurf kommt trotzdem an. Der Live-Punkt bleibt dabei sichtbar über dem Chat (im Ersatzfenster zusätzlich der Titel „● Whisptastic – Aufnahme“). Im Modus **Halten** pausiert ein Fensterwechsel sofort, denn Loslassen heißt „aus“.
- Die Uhr zeigt die Gesamtlänge. Höchstens **15 Minuten** pro Diktat: 1 Minute vorher kommt ein Hinweis, bei 15 Minuten pausiert Whisptastic, und Enter transkribiert. Pausierte Aufnahmen laufen nicht ab.
- Fällt ein Abschnitt aus (Gerät getrennt, kein Signal mehr), geht **nur dieser Abschnitt** verloren. Die bisherigen bleiben und lassen sich transkribieren.
- Kommt 2 s lang kaum Signal (unter −72 dBFS): „Kaum Signal · Mikrofon stummgeschaltet oder Gain auf null?“.
- Der Entwurf wird an vorhandenen Text im Eingabefeld angehängt (mit Leerzeile dazwischen), beliebig oft.
- Erkannte Startzeichen `/`, `!` oder `#` bekommen „Diktat: “ vorangestellt. So wird gesprochener Text nie als Befehl ausgeführt.

---

## 3. Einstellungen

Öffnen mit **S** oder dem Zahnrad. Änderungen gelten sofort und werden in `~/.config/herdr-voice/settings.json` gespeichert (Rechte `600`). Ungültige Werte ignoriert Whisptastic, dann gilt der Standard.

| Feld | Werte | Standard |
|---|---|---|
| `microphone` | `"auto"` oder ein PipeWire-Knotenname | `"auto"` = Systemstandard aus den KDE-Toneinstellungen |
| `model` | Dateiname aus der festen Liste (siehe Abschnitt 5) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` |
| `gpu` | `true` / `false` | `true` (ohne passende Grafikkarte automatisch Prozessor) |
| `threads` | 1–64 (begrenzt auf die Kernzahl) | 4; wirkt nur ohne Grafikkarte |
| `space_mode` | `"pause"`, `"tap"`, `"hold"` | `"pause"` |
| `position` | 0–1, waagerechte Mitte der Ebene als Anteil der Bildschirmbreite | `0.5` |
| `ui_language` | `"auto"`, `"en"`, `"de"` | `"auto"` |
| `lift` | 0–1, Abstand der Unterkante vom unteren Rand als Anteil der freien Höhe | 28 px über der Leiste |
| `start_view` | `"studio"` (Standard), `"pill"` (Mini) | `"studio"` |
| `placement` | `"top"`, `"center"`, `"bottom"`, `"last"` | `"last"` (dort, wo das Fenster zuletzt hingezogen wurde) |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/settings-de-light.png">
    <img alt="Einstellungsfenster von Whisptastic" src="docs/screenshots/settings-de-dark.png" width="460">
  </picture>
</p>

Das Einstellungsfenster ist wie die Systemeinstellungen gegliedert (Eingabe, Erkennung, Bedienung) und bietet:

- einen **Mikrofontest** als Pegelbalken in Ampelfarben: grün = gut, gelb = zu leise, rot = kein Signal oder übersteuert ab −0,5 dBFS. Er endet nach 30 s oder beim Schließen, nichts wird gespeichert;
- die Modellwahl mit **i**-Knopf, der jedes Modell kurz beschreibt;
- den Schalter für die Grafikkarte; die Zahl der Prozessorkerne erscheint nur, wenn die Grafikkarte aus ist.

---

## 4. Mikrofone und Bluetooth

- Whisptastic liest die Geräteliste bei jedem Start frisch aus PipeWire, im Einstellungsfenster alle 2 s. Gelesen werden nur Metadaten (`pw-dump`), kein Ton. Neue Geräte erscheinen ohne Neustart.
- Angezeigt werden die **Systemnamen** wie in den KDE-Toneinstellungen, mit Verbindungsart: z. B. „USB-Mikrofon Analoges Stereo · USB“ oder „Ryzen HD Audio Controller Digital Microphone · Intern“.
- **Automatisch** folgt dem Systemstandard (`default.audio.source`). Fehlt der, nimmt Whisptastic das Gerät mit der höchsten Systempriorität. Das ist meist das angeschlossene USB-Mikrofon, sonst das eingebaute Laptop-Mikrofon.
- Ist ein **fest gewähltes** Gerät nicht verbunden, nimmt Whisptastic den Systemstandard und sagt das deutlich neben dem Timer.
- **Bluetooth-Headsets** erscheinen, sobald sie ein Mikrofon anbieten (Profil „Headset“/HFP). Läuft nur das Musikprofil (A2DP), zeigt das Einstellungsfenster, wie man umschaltet. Ist das Sprachprofil im System gesperrt, steht dort „Mikrofon im System deaktiviert“.
- Manche Systeme sperren das Sprachprofil absichtlich per WirePlumber-Regel (z. B. wegen Störgeräuschen im Musik-Stream mancher Headsets). Whisptastic erkennt das, zeigt den Hinweis und nimmt dann ein anderes Mikrofon. Geprüft mit Bluetooth-Kopfhörern.

---

## 5. Spracherkennung und Leistung

**Modelle.** Einzige Quelle ist der Katalog `models.json` (Datei, Download-Adresse, SHA256 aus den Hugging-Face-LFS-Daten, Größe, Messwerte). Auswählbar ist nur, was dort steht und mit exakt der Katalog-Größe in `~/.local/src/whisper.cpp/models/` liegt; jedes installierte Modell erscheint automatisch in den Einstellungen. Das **i** daneben zeigt Sprachen, gemessene Wortfehler (oder „noch nicht gemessen“), Tempo und Größe.

```sh
./install.sh --list-models                 # Katalog und was installiert ist
./install.sh --model whisper-turbo         # weiteres Modell laden, nur mit passender SHA256
```

| ID | Datei | Größe | Wortfehler (Messung unten) | in der Oberfläche |
|---|---|---|---|---|
| `parakeet-compact` (Standard) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` | 416 MB | 9,6 % | „Kompakt (empfohlen)“ |
| `parakeet-precise` | `ggml-parakeet-tdt-0.6b-v3-q8_0.bin` | 669 MB | 9,6 % | „Präzise“ |
| `whisper-turbo` | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | 11,5 % | „Whisper Turbo“ |
| `whisper-medium` | `ggml-medium-q5_0.bin` | 539 MB | nicht gemessen | „Whisper Mittel“ |
| `whisper-small` | `ggml-small.bin` | 488 MB | 19,2 % | „Whisper Klein“ |
| `whisper-base` | `ggml-base.bin` | 148 MB | nicht gemessen | „Whisper Basis“ |

Ein neues Modell aufnehmen: Eintrag in `models.json` mit SHA256 aus der Quelle ergänzen, Texte in `i18n.py`, dann `./install.sh --model <id>`. Unterstützt sind whisper.cpp-Modelle (`engine: whisper`) und Parakeet (`engine: parakeet`). **Ausführlich, mit Feldern, Schritt-für-Schritt-Anleitung, Messmethode und Marktüberblick: [MODELLE.md](MODELLE.md) (English: [MODELS.md](MODELS.md)).**

Lizenzen: Whisper MIT. Parakeet: Originalgewichte von NVIDIA unter CC-BY-4.0 (Namensnennung in [THIRD_PARTY.md](THIRD_PARTY.md)).

**Messung** (Laptop, AMD-Prozessor mit integrierter Radeon-Grafik, echte Stimme eines Sprechers, 25 s Deutsch mit englischen Fachwörtern):

| Modell | Wortfehler | Zeit |
|---|---|---|
| Parakeet q4_k | 9,6 % | 1,1 s Prozessor, ca. 0,7–1,1 s Grafikkarte |
| Parakeet q8_0 | 9,6 % | 2,0 s Prozessor |
| Whisper large-v3-turbo q5_0 | 11,5 % | 11,2 s Prozessor, ca. 2,5 s Grafikkarte |
| Whisper small | 19,2 % | 3,1 s Prozessor |

Bei 5 Minuten Sprache braucht Parakeet auf der Grafikkarte 13,7 s und nur 4 s Prozessorzeit. Rein auf dem Prozessor sind es 37 s bei 286 s Prozessorzeit, der Rechner ist dann voll ausgelastet. Das ist eine Aufnahme von einem Sprecher, also eine Tendenz und kein sicheres Urteil. Parakeet erkennt Deutsch und Englisch auch gemischt im selben Satz. Die Sprachangabe `/voice en|auto` wirkt nur bei Whisper.

**Grafikkarte.** Whisptastic nimmt die **AMD**-Grafikkarte mit dem meisten Grafikspeicher. Auf einem PC mit eigener Grafikkarte ist das diese Karte statt der im Prozessor eingebauten Grafik. Scheitert ein Lauf auf der Grafikkarte (z. B. nach einem Mesa-Update), wiederholt Whisptastic ihn einmal automatisch auf dem Prozessor. Die Aufnahme bleibt bis zum geprüften Text erhalten.

---

## 6. Sicherheit und Datenschutz

**Abschottung (bubblewrap):**

- **Erkennung:** eigener Netzwerk-, PID- und Benutzer-Namensraum, `--new-session`, kein Home-Verzeichnis, kein Wayland-, D-Bus- oder PipeWire-Zugang. Lesbar sind nur Programm, Bibliotheken und Modell. Mit Grafikkarte kommen hinzu: nur der Render-Knoten (`/dev/dri/renderD*`, nie `card*`), `/usr/lib64`, der Radeon-Treiber und der passende sysfs-Zweig, alles schreibgeschützt. Der Shader-Cache ist aus, es gibt keinen beschreibbaren Pfad auf der Platte.
- **Recorder (`pw-record`):** kein Netzwerk, keine Geräte (`/dev/snd` fehlt). Einziger Zugang nach außen ist der lokale PipeWire-Socket. Schreibgeschützt eingebunden ist zusätzlich coreutils' `libstdbuf`, damit `pw-record` ungepuffert schreibt.
- **Grenzen:** Jeder Hilfsprozess hat ein Dateigrößen-Limit (`prlimit`: Recorder 15 min + 4 MB, Erkennung 16 MB) und eine Zeitüberwachung (Recorder 15:02, Erkennung 600 s). Bei Absturz von Whisptastic sterben sie mit (`--die-with-parent`).

**Daten:**

- **Netzwerk nur bei der Einrichtung.** Beim Diktieren gibt es keinen Netzwerkzugriff. Nur `install.sh` lädt einmalig whisper.cpp von GitHub und Modelle von Hugging Face; diese Anbieter sehen dabei, wie bei jedem Download, die IP-Adresse.
- Audio, Diagnosedaten und Transkript liegen nur in namenlosen `0600`-Dateien (`O_TMPFILE`) im Arbeitsspeicher unter `$XDG_RUNTIME_DIR`. Sie verschwinden spätestens beim Prozessende. Keine Protokolle mit Transkripten.
- Whisptastic selbst ist „nicht dumpable“: Andere Programme können seinen Speicher und seine Dateien nicht über `/proc` auslesen.
- Live-Pegel und Mikrofontest lesen dieselben Aufnahmedaten. Es gibt keinen zweiten Mikrofonzugriff.
- Die Übergabe läuft über eine private Pipe als JSON `{"version":1,"text":"…"}`. Pi und OMP setzen den Text mit `ctx.ui.setEditorText()` ein. Claude Code liest ihn über seinen externen Editor ein. Abschicken ist immer ein eigener Tastendruck.
- `claude-editor` verwirft Tasten, die während des Diktats ins Claude-Terminal getippt wurden (`tcflush`), damit ein gepuffertes Enter nichts abschickt.
- Gerätenamen werden ohne Steuer- und Bidi-Zeichen angezeigt. So kann sich kein Gerät als ein anderes ausgeben.
- HerdRs `agent.prompt`/`pane.send_text` schreiben Text **und Enter** und prüfen den Sitzungszustand nicht. Deshalb nutzt Whisptastic diese Schnittstellen nicht.
- Claude Codes eingebautes `/voice` lädt Audio hoch ([Anthropic-Doku](https://code.claude.com/docs/en/voice-dictation)). Es ist **nicht** aktiviert und darf es nicht werden.

**Bewusst akzeptierte Restrisiken:**

- Der Recorder hat über den PipeWire-Socket Zugriff auf das ganze Audiosystem. PipeWire läuft im Legacy-Zugriffsmodus, und eine Einschränkung würde alle Programme betreffen.
- Programme desselben Benutzers gehören zur Vertrauensgrenze. Die Hilfsprozesse sind nach `exec` wieder „dumpable“, ihre Audio-Dateideskriptoren wären für solche Programme über `/proc/<pid>/fd` lesbar.
- Claudes Promptdatei ist durch Claudes Schnittstelle eine **benannte** Datei. Sie liegt mit Rechten `0600` in einem privaten Ordner im Arbeitsspeicher und wird beim Schließen gelöscht. Verwaiste Ordner räumt `claude-voice` beim nächsten Start weg, und zwar nur, wenn ihre Sperre (`flock`) von keinem Prozess mehr gehalten wird.
- Der Grafikkarten-Zugang erweitert die Angriffsfläche um den amdgpu-Kerneltreiber. Kernel und Mesa aktuell halten.
- Ohne Harness: Markieren in der Vorschau setzt die Wayland-Primärauswahl. Ob Klipper sie speichert, ist ungeprüft. Der Kopierknopf setzt den Klipper-Hinweis „Passwort“ und leert die Zwischenablage nach 45 s.

---

## 7. Fehlerbehebung

| Meldung / Problem | Ursache und Lösung |
|---|---|
| „Kaum Signal · stummgeschaltet …“, Ampel rot | Mikrofon stummgeschaltet (z. B. Taste oder LED am Mikrofon) oder Gain auf null |
| „Kein Mikrofon gefunden“ | Gerät anschließen; `wpctl status` zeigt, was PipeWire sieht |
| Headset fehlt in der Liste | Läuft nur das Musikprofil? Profil „Headset“ wählen. „Mikrofon im System deaktiviert“: WirePlumber-Sperre, siehe Abschnitt 4 |
| „Kein Erkennungsmodell installiert“ | `./install.sh` ausführen (lädt und prüft Parakeet) |
| Langsam, Prozessor voll ausgelastet | Grafikkarte aus oder Vulkan-Build fehlt: `./install.sh --check` |
| Fenster bekommt keinen Fokus | einmal anklicken (KWin-Fokusschutz) |
| Strg+Alt+V tut nichts | WezTerm-Zeile bzw. Claude-Tastenbelegung fehlt (Abschnitt 1, Schritt 4). Ausweichen: `/voice`, `/voice-local`, Strg+G |
| Pi meldet „Bitte zuerst den vorhandenen Entwurf sichern“ | alte Version im Speicher: in Pi `/reload` |
| „Ein Sprachfenster ist bereits geöffnet“ | es darf nur ein Whisptastic gleichzeitig laufen |

---

## 8. Tests

```sh
cd ~/.local/share/herdr-voice
/usr/bin/python3 -B -m unittest -v                      # 140 Unit-Tests, ohne Mikrofon
VOICE_INTEGRATION=1 /usr/bin/python3 -B -m unittest -v  # + echte Erkennung mit eSpeak (Whisper, Parakeet CPU und GPU)
./install.sh --check                                    # Einrichtung prüfen
```

Bei jedem Push laufen die Unit-Tests automatisch auf GitHub (`.github/workflows/tests.yml`): Fedora 44 im Container, GTK auf einem Wayland-Compositor ohne Bildschirm (weston), ohne Mikrofon und ohne Modelle.

Abgedeckt sind:

- Leertastenmodi und Start beim Drücken, Reset mit Rückfrage, Startschutz;
- Fokusverlust: Hintergrund-Übergabe, Halten pausiert;
- Ausfall eines Abschnitts, Signalabriss, 15-Minuten-Grenze;
- Rückfall von Grafikkarte auf Prozessor, Dateigrößen-Limits;
- Pegel (simulierte Signale um zwei echte Messwerte eines USB-Mikrofons), Stumm-Erkennung, Ampel;
- Geräteliste: Systemnamen, USB, intern, Bluetooth aktiv / nur Musikprofil / im System gesperrt, Rückfall, feindliche Gerätenamen;
- Grafikkarten-Wahl: Laptop-Grafik gegen dedizierte Radeon-Karte, NVIDIA wird ignoriert;
- Prüfung der Einstellungen und Aufbau der Grafikkarten-Sandbox.

Die Tests brauchen weder ein geschlossenes Whisptastic noch installierte Modelle. Ohne Modelle werden die Integrationstests übersprungen.

Von Hand geprüft am 21.11.2026: beide Fenster (Screenshots), Mikrofontest ohne verbleibenden Recorder, Erkennung auf der Grafikkarte, Diktat in Claude mit vollständigem ersten Wort, Bluetooth-Kopfhörer erkannt. Neuinstallation in einem leeren Home-Verzeichnis per `install.sh`: Pfade werden angepasst, ein zweiter Lauf ändert nichts.

---

## 9. Technik (für Erweiterungen)

| Datei | Aufgabe |
|---|---|
| `i18n.py` | alle sichtbaren Texte auf Englisch und Deutsch, Sprachwahl |
| `voice.py` | Overlay-Ebene (Standard/Mini, Position), Tasten-Zustandsautomat, Pegelanzeige (`LevelMeter`) |
| `settings_window.py` | Einstellungsfenster, Mikrofontest |
| `backend.py` | Aufnahme, Sandboxen, Geräteliste, Modellwahl, Grafikkarte |
| `voice.css`, `whisptastic.svg`, `whisptastic-mark.svg`, `icons/` | Design (Hell/Dunkel), App-Icon, Zeichen, Symbole |
| `harness.mjs` | gemeinsamer Pi/OMP-Adapter (`registerVoice`) |
| `claude-editor`, `bin/claude-voice` | Claude-Code-Anbindung über den externen Editor |
| `bin/herdr-voice` | Starter (lädt `gtk4-layer-shell` vor) |
| `install.sh` | Einrichtung und Prüfung |
| `test_voice.py`, `.github/workflows/tests.yml` | Tests, automatische Tests auf GitHub |

**Neue Chat-Anwendung anbinden:** Ein dünner Adapter startet `~/.local/bin/herdr-voice --host <Name>` mit privaten stdin/stdout-Pipes.

- Stdin bleibt ohne Daten offen. Wird es geschlossen, bricht Whisptastic ab.
- Nach Erfolg kommt einmal `{"version":1,"text":"…"}` zurück.
- Der Adapter prüft, ob seine ursprüngliche Sitzung noch besteht, und übernimmt den Text **nur als Entwurf**.
- Erlaubte Namen für `--host` stehen in `voice.py` (`main`).

Ein neues KI-Modell in einem bereits angebundenen Harness braucht keinen Adapter.

Getestete Versionen: Pi 1.6.0, OMP 19.0.1, Claude Code 2.1.328, HerdR 0.9.5, Fedora 44, KDE Plasma 6, PipeWire 1.6.11, WirePlumber 0.5.19.

---

## 10. Rückbau

1. Whisptastic schließen.
2. `~/.local/share/herdr-voice/` löschen.
3. Diese Dateien löschen: `~/.local/bin/herdr-voice`, `~/.local/bin/claude-voice`, `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`, `~/.pi/agent/extensions/herdr-voice.ts`, `~/.omp/agent/extensions/herdr-voice.ts`, `~/.config/herdr-voice/`.
4. Optional `~/.local/src/whisper.cpp/` löschen.
5. Den Eintrag `ctrl+alt+v` aus `~/.claude/keybindings.json` und die WezTerm-Zeile entfernen.
6. Pi `/reload`, OMP und Claude neu starten.

Bereits abgeschickte Nachrichten bleiben im normalen Sitzungsverlauf der Harnesses.

---

## Lizenz

Whisptastic: PolyForm Shield 1.0.0, © 2026 LabHali (siehe [LICENSE](LICENSE)). Fremde Bestandteile wie whisper.cpp und die Parakeet-Gewichte von NVIDIA werden nicht mitgeliefert, sondern bei der Einrichtung aus der Originalquelle geladen; ihre Lizenzen und die nötige Namensnennung stehen in [THIRD_PARTY.md](THIRD_PARTY.md). Sicherheitslücken bitte privat melden, siehe [SECURITY.md](SECURITY.md).

