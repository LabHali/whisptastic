# Changelog

Alle nennenswerten Änderungen an Whisptastic. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionsnummern nach [Semantic Versioning](https://semver.org/lang/de/): MAJOR.MINOR.PATCH.

- PATCH (1.0.x): Fehlerbehebung ohne neues Verhalten.
- MINOR (1.x.0): neue Funktion, alte Einstellungen bleiben gültig.
- MAJOR (x.0.0): Bruch, z. B. geändertes Format von settings.json oder der Übergabe-Pipe.

## [Unreleased]

## [1.3.0] - 2026-11-22

### Added
- Hardware-Erkennung beim Start (und bei jedem Öffnen der Einstellungen): Prozessor mit Kernen und Threads,
  Grafikkarte mit Namen aus `pci.ids` des Systems. Nur `/proc` und `/sys`, kein Fremdprogramm, ~1 ms.
- Einstellungen zeigen „AMD Radeon 780M · Vulkan“ statt fest „AMD · Vulkan“, und bei anderen Karten den Grund,
  warum sie nicht genutzt wird (nicht unterstützt, Vulkan-Build fehlt, keine Karte).
- Neue Zeile „Prozessor“ mit Modell, Kernen und Threads; die Thread-Zahl ist einstellbar, wenn die Grafikkarte
  aus ist.

## [1.2.0] - 2026-11-22

### Added
- Mikrofon direkt im Hauptfenster wählen: Klick auf den Mikrofon-Chip öffnet ein Menü mit „Automatisch“ und
  allen verbundenen Mikrofonen (Haken am gewählten), unten „Pegeltest und Einstellungen …“. Während einer
  Aufnahme ist der Chip gesperrt; ein laufender Abschnitt behält sein Gerät.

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
  Größe) statt eines unformatierten Textblocks. Nicht gemessene Werte stehen als „noch nicht gemessen“ da.
- Zeilenuntertitel nennt das tatsächlich gewählte Modell statt fest „Parakeet v3“.

## [1.0.1] - 2026-11-22

### Fixed
- Einstellungen: Beim Überfahren mit der Maus färbte sich der Text in jedem Auswahlfeld blau. Ursache war die
  Breeze-Regel `row.activatable:hover`, die auch die Wertzeile im Auswahlfeld trifft. Gemessen: bis zu 6.000 blaue
  Pixel je Feld vorher, 0 nachher (hell und dunkel, alle Zustände).

## [1.0.0] - 2026-11-22

Erste Version.

### Added
- Diktat-Overlay für Pi, OMP und Claude Code in HerdR, lokale Erkennung mit whisper.cpp (Parakeet TDT 0.6B v3).
- Aufnahme und Erkennung in Sandboxen ohne Netzwerk, Audio nur als namenlose Datei im Arbeitsspeicher.
- Text landet immer als bearbeitbarer Entwurf, nie automatisch gesendet.
- Einstellungen: Mikrofon mit Live-Test, Modell, Grafikkarte (AMD/Vulkan), Threads, Leertasten-Modus, Sprache
  (Deutsch/Englisch).
- `install.sh` mit `--check` und `--herdr`.
