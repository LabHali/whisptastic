# Changelog

Alle nennenswerten Änderungen an Whisptastic. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionsnummern nach [Semantic Versioning](https://semver.org/lang/de/): MAJOR.MINOR.PATCH.

- PATCH (1.0.x): Fehlerbehebung ohne neues Verhalten.
- MINOR (1.x.0): neue Funktion, alte Einstellungen bleiben gültig.
- MAJOR (x.0.0): Bruch, z. B. geändertes Format von settings.json oder der Übergabe-Pipe.

## [Unreleased]

## [1.7.0] - 2026-11-22

Neu: Anschluss für Codex. Programm, Einstellungen und Starter heißen einheitlich `whisptastic`.

### Added
- Codex-Anschluss: `codex-voice` startet Codex mit Whisptastic als externem Editor, Diktat mit Strg+G. Gemessen mit
  codex-cli 0.165.0: Codex zeigt das Gespräch während des Diktats weiter an, der Text wird an den Entwurf angehängt,
  nichts wird gesendet. Neue Datei `codex-editor`, Host `Codex`.
- `bridge.py`: gemeinsamer Teil der Editor-Adapter (Whisptastic starten, Entwurf sicher öffnen, anhängen, Tippen
  währenddessen verwerfen). `claude-editor` nutzt ihn ebenfalls.
- Tests für den Codex-Adapter und den gemeinsamen Entwurfsweg (155 Unit-Tests).

### Changed
- Interne Namen von `herdr-voice` auf `whisptastic`: Programmordner `~/.local/share/whisptastic/`, Einstellungen
  `~/.config/whisptastic/`, Starter `~/.local/bin/whisptastic`, Erweiterungen `whisptastic.ts`, Umgebungsvariable
  `WHISPTASTIC_CLAUDE_TMP`. `install.sh` übernimmt alte Einstellungen, entfernt alte Starter und Erweiterungen (nur wenn
  ihr Inhalt von Whisptastic stammt) und stellt die Herdr-Taste mit Sicherung um.
- Claude-Sitzungen, die vor 1.7.0 mit `claude-voice` gestartet wurden, diktieren weiter, auch über die Herdr-Taste.
  Neu gestartete Sitzungen nutzen die neuen Namen.
- Fehlermeldung der Editor-Adapter vereinheitlicht (`editor.failed`).
- `install.sh`: Herdr-Zeile wird wörtlich ersetzt und danach geprüft, Pfade werden aufgelöst verglichen (`pwd -P`),
  `--check` schreibt auch keinen Python-Cache mehr.
- `codex-voice` legt den Entwurfsordner von Codex privat an (Codex selbst nutzt die umask, gemessen 0755 bei umask
  022) und bricht ab, wenn es sich über eine zweite Kopie im PATH selbst aufrufen würde.
- Hinweis „Kein Erkennungsmodell“ verweist auf `./install.sh` statt auf die README.

### Fixed
- Grafikkarten-Name: `pci.ids` schreibt bei manchen Karten „Graphics“ hinter das letzte Modell
  (z. B. „Radeon 740M / 760M / 780M Graphics“). Die Zuordnung über den Prozessornamen klappt jetzt auch dann.
- Hardware-Test las die `pci.ids` des Testrechners statt der Testdatei (Standardwert zur Ladezeit gebunden).

## [1.6.2] - 2026-11-22

### Added
- `LICENSE` (PolyForm Shield 1.0.0), `THIRD_PARTY.md` (fremde Bestandteile, Lizenzen, Namensnennung für NVIDIA
  Parakeet), `SECURITY.md` (Sicherheitslücken privat melden).
- Englische README (`README.md`) und englische Modell-Doku (`MODELS.md`). Die deutschen Fassungen heißen
  `README.de.md` und `MODELLE.md`, oben jeweils ein Sprachumschalter.
- Screenshots in `docs/screenshots/` (Standard, Mini, Einstellungen, Deutsch/Englisch, hell/dunkel passend zum
  GitHub-Design).
- Automatische Tests auf GitHub (`.github/workflows/tests.yml`): Fedora 44 im Container, GTK auf weston ohne
  Bildschirm, Prüfung der Shell-Skripte und des Modellkatalogs. Nur Leserechte, Action per Commit-Hash fest.

### Fixed
- Zwei Tests setzten stillschweigend ein installiertes Modell voraus und scheiterten auf einem frischen System.

## [1.6.1] - 2026-11-22

### Fixed
- Mit mehreren Bildschirmen öffnete Whisptastic unten links statt an der eingestellten Position. KWin meldet den
  Bildschirm erst, wenn eine Fläche etwas zeigt. Whisptastic war bis zur Platzierung ganz unsichtbar (Deckkraft 0)
  und wartete auf genau diese Meldung. Jetzt 1 % Deckkraft bis zur Platzierung (nicht sichtbar), und bei jeder
  Bildschirm-Meldung wird neu platziert. Live geprüft auf mehreren Bildschirmen: alle vier Positionen in Standard und
  Mini sowie der Wechsel über die Einstellungen.

- Brach der Ton ab, während der Anzeigepuffer halb voll war, fror die
  Pegelanzeige ein und die Stumm-Warnung kam nie. Jetzt fällt sie nach 0,3 s auf Stille. Mindestpuffer 75 ms statt
  50 ms, damit ein verspäteter Timer-Takt die Anzeige nicht stocken lässt. Die Glätt-Animation endet sicher beim
  Schließen der Einstellungen. Messgrundlage der 43 ms im Code dokumentiert.

### Changed
- Pegeltest: 36 schmale Segmente statt 10 breiter, Anzeige so breit wie die Felder. Die Kante gleitet mit jedem
  Bildschirmbild (Teil-Segment leuchtet anteilig) statt in 25-ms-Schritten zu springen. Ohne Bewegung wird nichts
  gezeichnet.

### Added
- `MODELLE.md`: wie Modelle eingebunden werden, alle Katalogfelder, Schritt-für-Schritt-Anleitung, Messmethode und
  Marktüberblick mit Quellen. Sagt offen, dass die App beim Start nur die Größe prüft und die SHA256 beim Laden durch
  `install.sh` geprüft wird.

## [1.6.0] - 2026-11-22

### Added
- Position **Bildschirmmitte** (`placement: "center"`), mittig in der Höhe zwischen den Leisten.

### Changed
- Pegelanzeige reagiert etwa doppelt so schnell. `pw-record` schrieb über den stdio-Puffer nur alle 128 ms
  (4096 Byte). Mit `libstdbuf` aus coreutils (wie `stdbuf -o0`, nur lesend in die Sandbox eingebunden)
  kommt der Ton alle ~43 ms, gemessen durch die Sandbox. Fehlt die Bibliothek, bleibt es bei 128 ms.
- Der Anzeigepuffer richtet sich nach der gemessenen Paketgröße: 75 ms statt fest 150 ms.
- Pegeltest: Balken steigt in ~50 ms (vorher ~75 ms) und fällt in ~200 ms (vorher ~300 ms).

## [1.5.0] - 2026-11-22

### Added
- Einstellung **Position** (Bedienung): Oben Mitte, Unten Mitte oder Letzte Position. Gespeichert als
  `placement`. Fehlt der Wert oder ist er ungültig, gilt Letzte Position (das bisherige Verhalten).
  Zieht man das Fenster bei Oben oder Unten weg, springt die Einstellung auf Letzte Position.
  Vorbild: Handy („Overlay Position“) und die Idee „Custom position“ aus dessen Issue #2390.

### Changed
- Die kleine Ansicht heißt „Mini“ statt „Pille“, wie „Mini Recorder“ bei VoiceInk und „Mini Player“ bei
  Spotube und Cider.
- Umschalt-Knopf: Bild-im-Bild-Symbol ohne Text (wie Spotube/Cider), zurück mit Pfeilen nach außen.
  Symbole liegen jetzt in `icons/` (`whisptastic-mini-symbolic.svg`, `whisptastic-expand-symbolic.svg`). Nur dieser
  Ordner ist Suchpfad für Symbole. `install.sh` entfernt die beiden Dateien aus 1.4.0.

### Fixed
- Ein Klick mit leichtem Verwackeln (bis 4 px) verschiebt nichts mehr und schaltet Oben/Unten nicht auf
  Letzte Position.
- Oben wartet auf die gemessene freie Höhe (ohne Leisten). Bis dahin steht das Fenster unten statt halb über
  der oberen Leiste.
- Die Zeile Position erscheint nur, wenn Whisptastic sich selbst platziert (gtk4-layer-shell), sonst hätte sie
  keine Wirkung.

## [1.4.0] - 2026-11-22

### Added
- Einstellung **Ansicht beim Öffnen** (Bedienung): Standard oder Pille. Gespeichert als `start_view` in
  settings.json. Fehlt der Wert oder ist er ungültig, öffnet Whisptastic wie bisher in der Standardansicht.
  Vorbild: „Recorder Style“ in VoiceInk und „Overlay Style“ in Handy.

### Changed
- Der Knopf zur Pille war ein Pfeil nach unten direkt neben dem Pfeil des Mikrofon-Menüs und las sich wie ein
  zweites Ausklappmenü. Jetzt ein beschrifteter Knopf „Pille“ mit Kapsel-Symbol. In der Pille führt ein
  Fenster-Symbol zurück. Eigene Symbole `whisptastic-pill-symbolic.svg` und `whisptastic-studio-symbolic.svg`.
- Aufnahmeknopf zeigt einen roten Punkt wie in üblichen Aufnahme-Apps. Der Pause-Knopf bleibt neutral.
- Sichtbarer Name „Studio“ heißt jetzt „Standard“ (Code-Name `studio` bleibt).

## [1.3.1] - 2026-11-22

Sicherheits- und Stabilitätskorrekturen.

### Fixed
- Esc bei offenem Mikrofon-Menü schloss die ganze App samt Aufnahme, Space/Enter starteten oder beendeten
  dahinter ein Diktat. Tasten gehören jetzt dem offenen Menü, Esc schließt nur das Menü.
- Menü per Tastatur bedienbar, Tastaturfokus zeigt einen dezenten grauen Ring (nie blau) statt gar nichts.
- `install.sh` lief bei kaputtem `models.json` mit halbem Katalog weiter. Jetzt dieselbe strenge Prüfung wie in
  der App (alle Felder mit Typ, genau ein Standardmodell, keine Doppelten), sonst Abbruch.
- Ein fehlerhafter Katalogeintrag (z. B. Wortfehler als Text) konnte den Start der App verhindern. Er wird jetzt
  übersprungen. `"model": []` in settings.json führte zu einem Absturz beim Transkribieren.
- App nutzt ein Modell nur, wenn seine Größe exakt zum Katalog passt.
- Downloads: Ordner im Modellverzeichnis (atomares Verschieben), Größenlimit, nur HTTPS auch bei Weiterleitung.
- `--herdr`: lehnt Herdr die geänderte Konfiguration ab, wird der alte Stand wiederhergestellt.
- `--model ""` meldet „Unbekanntes Modell“.
- Hardware: unlesbare sysfs-Daten stürzen nicht mehr ab, „Intel Arc Graphics“ statt „Intel Intel …“, bei
  Intel plus AMD wird die AMD-Karte genannt. Erkennung läuft bei jedem Öffnen der Einstellungen. Der
  wirkungslose zusätzliche Aufruf beim Start ist entfernt.
- Pegel: Hochpass startet auf dem Signal (kein Sprung bei Gleichspannungsanteil), Raumrauschen steigt nur
  2 dB/s (Dauersprechen leert den Balken nicht), Taktfehler im FramePacer (0,025/0,025 ergab 0).
- Mikrofon-Menü: eine PipeWire-Abfrage statt drei, Hinweis statt stiller Ablehnung während einer Aufnahme.
- `claude-editor`: gelöschter Arbeitsordner bricht das Diktat nicht mehr ab. Bei SIGTERM/SIGHUP wird Claudes
  Bildschirm trotzdem wiederhergestellt.

### Changed
- Hinweis zu 1.1.0: Whisper Turbo und Klein sind seitdem in der Auswahl sichtbar, wenn installiert (vorher nur
  per settings.json). Die Info-Karte nennt ihre schlechteren Messwerte.

## [1.3.0] - 2026-11-22

### Added
- Hardware-Erkennung automatisch bei jedem Öffnen der Einstellungen: Prozessor mit Kernen und Threads,
  Grafikkarte mit Namen aus `pci.ids` des Systems. Nur `/proc` und `/sys`, kein Fremdprogramm, gemessen 1,3 bis 1,5 ms.
- Einstellungen zeigen zum Beispiel „AMD Radeon 780M · Vulkan“ statt fest „AMD · Vulkan“, und bei anderen Karten den
  Grund, warum sie nicht genutzt wird (nicht unterstützt, Vulkan-Build fehlt, keine Karte).
- Neue Zeile „Prozessor“ mit Modell, Kernen und Threads. Die Thread-Zahl ist einstellbar, wenn die Grafikkarte
  aus ist.

## [1.2.0] - 2026-11-22

### Added
- Mikrofon direkt im Hauptfenster wählen: Klick auf den Mikrofon-Chip öffnet ein Menü mit „Automatisch“ und
  allen verbundenen Mikrofonen (Haken am gewählten), unten „Pegeltest und Einstellungen …“. Während einer
  Aufnahme ist der Chip gesperrt. Ein laufender Abschnitt behält sein Gerät.

### Changed
- Die Mikrofonliste baut Hauptfenster und Einstellungen aus derselben Funktion (`microphone_choices`).

## [1.1.1] - 2026-11-22

### Fixed
- Pegeltest in den Einstellungen sprang zwischen voll und leer. Gemessen: Der Rekorder schreibt Audio in
  128-ms-Blöcken, die Anzeige fragte alle 50 ms und sah in 22 von 38 Abfragen nichts Neues, also „Stille“.
  Jetzt wird jedes neue 25-ms-Stück gelesen und gleichmäßig ausgespielt (150 ms Puffer).
- Pegelbalken passt zur echten Lautstärke: feste dB-Skala (-60 bis -9 dBFS) statt Selbst-Skalierung,
  Sprachpegel (RMS) nach 100-Hz-Hochpass, Rauschsperre 6 dB über dem Raumrauschen, schneller Anstieg,
  weicher Abfall, Spitzenmarke 0,8 s. Die Ampel nutzt dieselben Werte.
- Die Wellenform im Diktatfenster nutzt denselben lückenlosen Datenstrom.

## [1.1.0] - 2026-11-22

### Added
- Mehrere lokale Modelle: Katalog `models.json` (Parakeet Kompakt/Präzise, Whisper Turbo/Mittel/Klein/Basis) mit
  SHA256. Jedes installierte Modell erscheint automatisch in den Einstellungen.
- `./install.sh --list-models` und `./install.sh --model <id>`.

### Changed
- Info-Knopf (i) am Modell: Karte mit Name, Empfehlung und ausgerichteten Fakten (Sprachen, Wortfehler, Tempo,
  Größe) statt eines unformatierten Textblocks. Whisper Turbo und Klein erscheinen jetzt ebenfalls, wenn installiert.
  Nicht gemessene Werte stehen als „noch nicht gemessen“ da.
- Zeilenuntertitel nennt das tatsächlich gewählte Modell statt fest „Parakeet v3“.

## [1.0.1] - 2026-11-22

### Fixed
- Einstellungen: Beim Überfahren mit der Maus färbte sich der Text in jedem Auswahlfeld blau. Ursache war die
  Breeze-Regel `row.activatable:hover`, die auch die Wertzeile im Auswahlfeld trifft. Gemessen: bis zu 6.000 blaue
  Pixel je Feld vorher, 0 nachher (hell und dunkel, alle Zustände).

## [1.0.0] - 2026-11-22

Erste Version.

### Added
- Diktat-Overlay für Pi, OMP und Claude Code, lokale Erkennung mit whisper.cpp (Parakeet TDT 0.6B v3).
- Aufnahme und Erkennung in Sandboxen ohne Netzwerk, Audio nur als namenlose Datei im Arbeitsspeicher.
- Text landet immer als bearbeitbarer Entwurf, nie automatisch gesendet.
- Einstellungen: Mikrofon mit Live-Test, Modell, Grafikkarte (AMD/Vulkan), Threads, Leertasten-Modus, Sprache
  (Deutsch/Englisch).
- `install.sh` mit `--check` und `--herdr`.
