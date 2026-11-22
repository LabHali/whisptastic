<p align="center">
  <img alt="whisptastic: lokales Diktat für Coding-Agenten" src="docs/assets/banner.png" width="100%">
</p>

<p align="center">
  <a href="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Plattform" src="https://img.shields.io/badge/platform-Linux%20(Wayland)-blue?style=flat-square">
  <img alt="Lizenz" src="https://img.shields.io/badge/license-PolyForm%20Shield%201.0.0-green?style=flat-square">
</p>

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b></p>

## Was es ist

Sprechen geht schneller als Tippen. Die meisten Diktat-Tools schicken deine Stimme dafür erst in eine Cloud.

Whisptastic nimmt deine Stimme auf, macht daraus **auf deinem eigenen Rechner** Text und legt ihn als bearbeitbaren
Entwurf in deinen Coding-Agenten. Du liest, korrigierst und drückst selbst Enter. Vorher wird nichts gesendet.

Läuft mit **Claude Code**, **Codex**, **Pi** und **OMP** in einer ganz normalen Terminal-Sitzung, und ohne Agent als
Diktatfenster mit Kopieren-Knopf. Kein Terminal-Multiplexer nötig.

## Features

- **Nur lokal.** Aufnahme und Spracherkennung laufen in Sandboxen ohne Netzwerk. Audio wird nie auf der Festplatte
  gespeichert, es liegt als namenlose Datei im Arbeitsspeicher.
- **Entwurf, nie senden.** Whisptastic schreibt nur ins Eingabefeld. Abschicken ist immer dein eigenes Enter.
- **Mikro nur auf Ansage.** Das Mikrofon startet nur, wenn du Space, Enter oder den Aufnahmeknopf drückst oder den
  Pegeltest in den Einstellungen startest. Nie von selbst.
- **Schnell auf dem Laptop.** Standardmodell ist NVIDIA Parakeet TDT 0.6B v3 über
  [whisper.cpp](https://github.com/ggml-org/whisper.cpp), auf einer AMD-Grafikkarte (Vulkan) oder auf dem Prozessor.
- **Deutsch und Englisch**, auch gemischt im selben Satz. Die Oberfläche kann beides.
- **Schwebt über dem Chat.** Eine kleine Overlay-Ebene (KDE Plasma) mit großem Timer, Live-Welle und kompakter
  Mini-Ansicht. Das Gespräch dahinter bleibt sichtbar.
- **Geprüfte Modell-Downloads.** Modelle kommen aus einem festen Katalog und werden erst installiert, wenn Größe und
  SHA256 stimmen.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-de-light.png">
    <img alt="Whisptastic während einer Aufnahme: Timer, Welle, Aufnahme- und Fertig-Knopf" src="docs/screenshots/studio-de-dark.png" width="480">
  </picture>
</p>

## Wie gut es erkennt

Von mir gemessen auf meinem eigenen Laptop (AMD-Prozessor mit integrierter Radeon-Grafik), ein Sprecher, 25 s Deutsch mit englischen
Fachbegriffen, am 21.11.2026:

| Modell | Wortfehlerrate | Zeit für die 25 s |
| --- | --- | --- |
| Parakeet TDT 0.6B v3 q4_k (Standard) | 9,6 % | 1,1 s Prozessor, 0,7 bis 1,1 s Grafikkarte |
| Parakeet TDT 0.6B v3 q8_0 | 9,6 % | 2,0 s Prozessor |
| Whisper large-v3-turbo q5_0 | 11,5 % | 11,2 s Prozessor, etwa 2,5 s Grafikkarte |
| Whisper small | 19,2 % | 3,1 s Prozessor |

Eine Aufnahme, eine Stimme, ein Rechner. Das ist ein Trend, kein Benchmark. Mit deiner Stimme, deinem Mikro und deinen
Fachwörtern kommen andere Zahlen raus. Messen und Modelle ergänzen: [docs/de/modelle.md](docs/de/modelle.md).

## Schnellstart

### Voraussetzungen

- Linux mit Wayland und PipeWire. Entwickelt und getestet auf **Fedora 44 mit KDE Plasma 6**. Andere Systeme sind
  ungetestet. Ohne `gtk4-layer-shell` öffnet Whisptastic ein normales Fenster.
- Grafikkarte optional. Genutzt werden nur **AMD**-Karten (Mesa RADV, Vulkan). Alles andere rechnet auf dem Prozessor.
- Mindestens eins davon: Claude Code, Codex, Pi, OMP. Oder keins, dann nutzt du das eigenständige Fenster.

### Installieren

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake gcc-c++
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # optional, AMD-Grafik

git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check   # zeigt, was fehlt, ändert nichts
./install.sh           # baut whisper.cpp, lädt und prüft das Modell, richtet alles ein
```

`install.sh` darf beliebig oft laufen. Deine Claude- und WezTerm-Konfiguration ändert es nie, die von Herdr nur mit
`--herdr` oder wenn es eine vorhandene Whisptastic-Taste auf den neuen Pfad umstellt (mit Sicherung). Was es nicht für
dich erledigen kann, zeigt es als `TODO`. Details je Agent: [docs/de/einrichtung.md](docs/de/einrichtung.md).

### Benutzen

| Agent | Starten | Diktieren |
| --- | --- | --- |
| Claude Code | `claude-voice` (statt `claude`, alle Argumente gehen durch) | **Strg+G** oder **Strg+Alt+V** |
| Codex | `codex-voice` (statt `codex`) | **Strg+G** |
| Pi | wie immer, nach `/reload` | **Strg+Alt+V** oder `/voice` |
| OMP | wie immer, nach einem Neustart | **Strg+Alt+V** oder `/voice-local` |
| keiner | Anwendungsmenü › **Whisptastic** | Text kommt über den Kopieren-Knopf in die Zwischenablage |

Im Whisptastic-Fenster:

| Taste | Macht |
| --- | --- |
| **Space** | aufnehmen, pausieren, weiter |
| **Enter** | fertig, Text erkennen |
| **Rücktaste** | Aufnahme verwerfen |
| **P** | zwischen Standard- und Mini-Ansicht wechseln |
| **S** | Einstellungen |
| **Esc** | schließen, nichts wird eingefügt |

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
 │ Adapter deines Agenten   │   Claude Code, Codex: externer Editor ($VISUAL)
 │                          │   Pi, OMP: Erweiterung, setEditorText()
 └────────────┬─────────────┘
              ▼
     Entwurf im Eingabefeld, du drückst Enter
```

Jeder Agent bekommt den Text über seinen eigenen, offiziellen Entwurfsweg. Whisptastic tippt nie Text in dein Terminal
und drückt nie Enter.

## Doku

- [docs/de/einrichtung.md](docs/de/einrichtung.md): Installation, Einrichtung je Agent, Herdr-Option, Update, Deinstallation
- [docs/de/bedienung.md](docs/de/bedienung.md): Ansichten, Tasten, Space-Modi, Einstellungen, Mikrofone und Bluetooth
- [docs/de/modelle.md](docs/de/modelle.md): Modellkatalog, Modell ergänzen, wie ich messe
- [docs/de/sicherheit.md](docs/de/sicherheit.md): Sandboxen, was wo bleibt, akzeptierte Restrisiken
- [docs/de/fehlerhilfe.md](docs/de/fehlerhilfe.md): häufige Probleme und Lösungen
- [docs/de/entwicklung.md](docs/de/entwicklung.md): Tests, Aufbau, weiteren Agenten anbinden
- [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md), [THIRD_PARTY.md](THIRD_PARTY.md)

## Mitmachen

Issues und Pull Requests sind willkommen. Bitte vorher die Tests laufen lassen, siehe
[docs/de/entwicklung.md](docs/de/entwicklung.md). Sicherheitslücken bitte privat melden, siehe [SECURITY.md](SECURITY.md).

## Lizenz

PolyForm Shield 1.0.0, © 2026 LabHali. Siehe [LICENSE](LICENSE). whisper.cpp und die Modellgewichte sind nicht enthalten. `install.sh`
lädt sie aus der Originalquelle. Ihre Lizenzen und die Namensnennung für NVIDIA Parakeet (CC BY 4.0) stehen in
[THIRD_PARTY.md](THIRD_PARTY.md).
