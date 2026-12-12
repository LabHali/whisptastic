<p align="center">
  <img alt="whisptastic: lokales Diktat für Linux" src="docs/assets/banner.png" width="100%">
</p>

<p align="center">
  <strong>Lokales Diktat für Linux — eigenständig oder direkt in Terminal-Agenten.</strong>
</p>

<p align="center">
  PipeWire-Aufnahme in der Sandbox, NVIDIA Parakeet und Whisper über whisper.cpp auf AMD-GPU oder Prozessor,<br>
  bearbeitbare Entwürfe für OpenCode, Aider, Pi, OMP, Claude Code und Codex, unter Wayland.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img alt="Version 1.14.2" src="https://img.shields.io/badge/version-1.14.2-0096d6?style=flat"></a>
  <a href="docs/de/einrichtung.md"><img alt="Doku" src="https://img.shields.io/badge/doku-einrichtung%20%26%20bedienung-2ea44f?style=flat&logo=readthedocs&logoColor=white"></a>
  <a href="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/LabHali/whisptastic/tests.yml?branch=main&style=flat&logo=github&label=CI"></a>
  <img alt="Plattform Linux (Wayland)" src="https://img.shields.io/badge/platform-Linux%20(Wayland)-2563eb?style=flat&logo=linux&logoColor=white">
  <a href="LICENSE"><img alt="Lizenz PolyForm Shield 1.0.0" src="https://img.shields.io/badge/license-PolyForm%20Shield%201.0.0-007ec6?style=flat"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b></p>

## Installieren

Als normaler Benutzer ausführen (nicht mit `sudo`). `./install.sh --check` prüft dein System und nennt den passenden Paketbefehl für deine Distribution, `./install.sh` baut anschließend `whisper.cpp`, lädt und prüft das Standardmodell und richtet alles ein. Paketlisten sind für diese Distributionen und ihre Ableger eingebaut:

<p>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Fedora" src="https://img.shields.io/badge/Fedora-51A2DA?style=flat&logo=fedora&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Debian" src="https://img.shields.io/badge/Debian-A81D33?style=flat&logo=debian&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu-E95420?style=flat&logo=ubuntu&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Arch Linux" src="https://img.shields.io/badge/Arch%20Linux-1793D1?style=flat&logo=archlinux&logoColor=white"></a>
</p>

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check   # zeigt, was fehlt, mit dem Paketbefehl für deine Distribution
./install.sh           # baut whisper.cpp, lädt und prüft das Modell, richtet alles ein
```

Paketlisten für Fedora, Debian/Ubuntu und Arch: [docs/de/einrichtung.md](docs/de/einrichtung.md#pakete). `install.sh` prüft Befehle und Dateien, keine Paketnamen — andere x86_64-Linux-Distributionen funktionieren mit denselben Bibliotheken unter ihren eigenen Paketnamen. `install.sh` darf beliebig oft laufen. Es ändert nie die Einstellungen deines Agenten oder Terminals, außer dass es die Herdr-Tastenbelegung von Versionen vor 1.10.0 entfernt (mit Sicherung). Es legt nur eine eigene Erweiterungsdatei für Pi und OMP an.

### Voraussetzungen

- Linux (x86_64) mit Wayland-Sitzung und PipeWire.
- Getestet: **Fedora 44 mit KDE Plasma 6**: alles, mit echtem Mikro und AMD-Grafikkarte. **Debian 13, Ubuntu 24.04,
  Arch Linux**: Installer, Unit-Tests und Spracherkennung (Prozessor) im Container, noch nicht auf echtem Desktop.
- Grafikkarte optional. Genutzt werden nur **AMD**-Karten (Mesa RADV, Vulkan). Alles andere rechnet auf dem Prozessor.
- Läuft eigenständig als Diktatfenster oder mit einem unterstützten Terminal-Agenten: OpenCode, Aider, Pi, OMP,
  Claude Code oder Codex.

## Was es ist

Whisptastic ist ein **lokales Diktat-Werkzeug für Linux**. Es nimmt deine Stimme auf und macht daraus **auf deinem
eigenen Rechner** Text — ohne Cloud, ohne Netzwerk beim Diktieren.

Du nutzt es eigenständig als Diktatfenster mit Kopieren-Knopf oder verbunden mit einem Terminal-Agenten, in dem der
Text als bearbeitbarer Entwurf landet. Du liest, korrigierst und drückst selbst Enter. Vorher wird nichts gesendet.

Weil Whisptastic nur den Entwurf schreibt, kann auf Wunsch die ganze Kette lokal bleiben: Agenten wie **OpenCode** und
**Aider** lassen sich mit einem lokalen Modell betreiben (zum Beispiel über Ollama, siehe
[Lokale Modelle](docs/de/einrichtung.md#lokale-modelle)), und das eigenständige Fenster arbeitet mit jeder lokalen
Anwendung zusammen. Unterstützte Terminal-Agenten sind heute **OpenCode**, **Aider**, **Pi**, **OMP**, **Claude Code**
und **Codex**. Weitere sind geplant, siehe [Roadmap](#roadmap).

## Features

- **Nur lokal.** Aufnahme und Spracherkennung laufen in Sandboxen ohne Netzwerk. Audio wird nie auf der Festplatte
  gespeichert, es liegt als namenlose Datei im Arbeitsspeicher.
- **Eigenständig oder mit lokalen und Cloud-Agenten.** Nutze das eigene Fenster mit Kopieren-Knopf für beliebige
  Programme, oder übergib Entwürfe direkt an **OpenCode**, **Aider** (beide mit lokalen Modellen nutzbar), **Pi**,
  **OMP**, **Claude Code** und **Codex**.
- **Entwurf, nie senden.** Whisptastic schreibt nur ins Eingabefeld. Abschicken ist immer dein eigenes Enter.
- **Mikro nur auf Ansage.** Das Mikrofon startet nur, wenn du Space, Enter oder den Aufnahmeknopf drückst oder den
  Pegeltest in den Einstellungen startest. Nie von selbst.
- **Schnell auf dem Laptop.** Standardmodell ist NVIDIA Parakeet TDT 0.6B v3 über
  [whisper.cpp](https://github.com/ggml-org/whisper.cpp), auf einer AMD-Grafikkarte (Vulkan) oder auf dem Prozessor.
- **Deutsch und Englisch**, auch gemischt im selben Satz. Die Oberfläche kann beides.
- **Schwebt über dem Chat.** Eine kleine Overlay-Ebene mit großem Timer, Live-Welle und kompakter Mini-Ansicht. Das
  Gespräch dahinter bleibt sichtbar. Ohne Layer-Shell-Unterstützung (zum Beispiel unter GNOME) ein normales Fenster.
- **Sagt, wenn der Text nicht ankam.** Bei den Terminal-Agenten bleibt das Fenster offen, bis der Agent den Text
  übernommen hat, und sagt sonst, warum. Mit Fehlerton, wählbar oder abschaltbar.
- **Geprüfte Modell-Downloads.** Modelle kommen aus einem festen Katalog und werden erst installiert, wenn Größe und
  SHA256 stimmen.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-de-light.png">
    <img alt="Whisptastic während einer Aufnahme: Timer, Welle, Aufnahme- und Fertig-Knopf" src="docs/screenshots/studio-de-dark.png" width="480">
  </picture>
</p>

## Wie gut es erkennt

Gemessen auf einem Laptop mit AMD-APU (integrierte Radeon-Grafik), ein Sprecher, 25 s Deutsch mit englischen
Fachbegriffen:

| Modell | Wortfehlerrate | Zeit für die 25 s |
| --- | --- | --- |
| Parakeet TDT 0.6B v3 q4_k (Standard) | 9,6 % | 1,1 s Prozessor, 0,7 bis 1,1 s Grafikkarte |
| Parakeet TDT 0.6B v3 q8_0 | 9,6 % | 2,0 s Prozessor |
| Whisper large-v3-turbo q5_0 | 11,5 % | 11,2 s Prozessor, etwa 2,5 s Grafikkarte |
| Whisper small | 19,2 % | 3,1 s Prozessor |

Eine Aufnahme, eine Stimme, ein Rechner. Das ist ein Trend, kein Benchmark. Mit deiner Stimme, deinem Mikro und deinen
Fachwörtern kommen andere Zahlen raus. Messen und Modelle ergänzen: [docs/de/modelle.md](docs/de/modelle.md).

## Benutzen

| Ziel | Starten | Diktieren |
| --- | --- | --- |
| Eigenständig (jedes Programm) | Anwendungsmenü › **Whisptastic** (oder `whisptastic`) | Text kommt über den Kopieren-Knopf in die Zwischenablage |
| OpenCode | `opencode-voice` (statt `opencode`, alle Argumente gehen durch) | **Meta+Leertaste** oder **Strg+Alt+V** |
| Aider | `aider-voice` (statt `aider`) | **Meta+Leertaste** oder **Strg+Alt+V** |
| Pi | wie immer, nach `/reload` | `/voice`, **Meta+Leertaste** oder **Strg+Alt+V** |
| OMP | wie immer, nach einem Neustart | `/voice-local`, **Meta+Leertaste** oder **Strg+Alt+V** |
| Claude Code | `claude-voice` (statt `claude`) | **Meta+Leertaste** oder **Strg+Alt+V** |
| Codex | `codex-voice` (statt `codex`) | **Meta+Leertaste** oder **Strg+Alt+V** |

Strg+Alt+V geht in jedem Terminal (xterm braucht `metaSendsEscape: true`). Meta+Leertaste (die Windows-Taste) braucht nur eine Hand, geht, wo das Terminal die
Meta-Taste meldet (getestet in Konsole und WezTerm, `whisptastic --key-test` prüft deins), und lässt sich in den Einstellungen ändern. Wörter, die du auf deine Art
geschrieben haben willst, kommen ins **Wörterbuch** in den Einstellungen, siehe
[einrichtung.md](docs/de/einrichtung.md#wörterbuch).

Im Whisptastic-Fenster:

| Taste | Macht |
| --- | --- |
| **Space** | aufnehmen, pausieren, weiter |
| **Enter** | fertig, Text erkennen |
| **Rücktaste** | Aufnahme verwerfen |
| **P** | zwischen Standard- und Mini-Ansicht wechseln |
| **S** | Einstellungen |
| **Esc** | schließen, nichts wird eingefügt (ab 30 s Audio fragt es vorher) |

Alle Tasten, Ansichten und Einstellungen: [docs/de/bedienung.md](docs/de/bedienung.md).

## So funktioniert's

```
  du sprichst
     │
     ▼
 ┌──────────────────────────┐   beide Helfer laufen in bubblewrap-Sandboxen ohne Netzwerk
 │ Whisptastic-Fenster      │──► pw-record ──► Audio, nur im Arbeitsspeicher
 │ (GTK-4-Overlay)          │──► whisper.cpp (Parakeet oder Whisper) ──► Text
 └────────────┬─────────────┘
              │ private Pipe: {"version":1,"text":"…"}
              ▼
 ┌──────────────────────────┐
 │ Adapter deines Agenten   │   Claude Code, Codex, OpenCode, Aider: Terminal-Relay, dann externer Editor
 │                          │   Pi, OMP: Erweiterung, setEditorText()
 └────────────┬─────────────┘
              ▼
     Entwurf im Eingabefeld, du drückst Enter
```

Jeder Agent bekommt den Text über seinen eigenen, offiziellen Entwurfsweg. Whisptastic tippt nie Text in dein Terminal
und drückt nie Enter.

## Roadmap

Geplant, noch nicht unterstützt. Jeder Punkt bekommt einen Adapter und gilt erst nach einem echten Test als unterstützt:

- Weitere Agenten: Gemini CLI, Cursor Agent CLI
- Eigene Adapter für Agenten mit lokalen Modellen (Ollama, llama.cpp und ähnliche) — heute geht das über OpenCode oder
  Aider mit lokalem Modell oder über das eigenständige Fenster
- Grafikkarten außer AMD (Vulkan auf Intel und NVIDIA)
- Weitere Distributionen mit echtem Desktop getestet, nicht nur im Container

Ideen und Wünsche gern als Issue.

## Doku

- [docs/de/einrichtung.md](docs/de/einrichtung.md): Installation, Einrichtung je Agent, Tasten, Update, Deinstallation
- [docs/de/bedienung.md](docs/de/bedienung.md): Ansichten, Tasten, Space-Modi, Einstellungen, Mikrofone und Bluetooth
- [docs/de/modelle.md](docs/de/modelle.md): Modellkatalog, Modell ergänzen, wie die Zahlen gemessen werden
- [docs/de/sicherheit.md](docs/de/sicherheit.md): Sandboxen, was wo bleibt, akzeptierte Restrisiken
- [docs/de/fehlerhilfe.md](docs/de/fehlerhilfe.md): häufige Probleme und Lösungen
- [docs/de/entwicklung.md](docs/de/entwicklung.md): Tests, Aufbau, weiteren Agenten anbinden
- [CHANGELOG.md](CHANGELOG.md) (Englisch), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [THIRD_PARTY.md](THIRD_PARTY.md)

## Mitmachen

Fehlerberichte, Ideen und Testberichte sind als Issue willkommen, in eigenen Worten. Code-Beiträge werden nicht
angenommen, siehe [CONTRIBUTING.md](CONTRIBUTING.md#deutsch). Sicherheitslücken bitte privat melden, siehe [SECURITY.md](SECURITY.md).

## Lizenz

[PolyForm Shield 1.0.0](LICENSE), © 2026 LabHali. Frei nutzbar, auch im Job und in bezahlten Projekten. Du darfst es ändern
und weitergeben. Du darfst es nicht als Produkt anbieten, das mit Whisptastic konkurriert, und auch nichts, was daraus
gebaut ist, ob kostenlos oder gegen Geld. Whisptastic ist „source-available“ (Quelltext offen lesbar), keine Open-Source-Lizenz
im Sinne der OSI.

Whisptastic ist ein unabhängiges Projekt und nicht mit Anthropic, OpenAI, Google oder den Machern von OpenCode, Aider, Ollama, Pi,
OMP oder Herdr verbunden oder von ihnen unterstützt. Ihre Namen stehen hier nur, um zu sagen, womit Whisptastic
zusammenarbeitet. Siehe [LICENSE](LICENSE). whisper.cpp und die Modellgewichte sind nicht enthalten. `install.sh`
lädt sie aus der Originalquelle. Ihre Lizenzen und die Namensnennung für NVIDIA Parakeet (CC BY 4.0) stehen in
[THIRD_PARTY.md](THIRD_PARTY.md). Die drei Fehlertöne in `sounds/` stammen unverändert aus KDEs Ocean-Klangthema und stehen
weiter unter CC BY-SA 4.0 (© 2023 Guilherme Marçal Silva), siehe [THIRD_PARTY.md](THIRD_PARTY.md).

Entwickelt mit Hilfe von Claude Code (Anthropic) und Gemini (Google).
