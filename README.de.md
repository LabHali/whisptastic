<div align="center">
  <img alt="whisptastic: lokales Diktat für Linux" src="docs/assets/banner-de.png" width="100%">
</div>

<div align="center">
  <p><strong>Lokales Diktat für Linux mit Wayland und PipeWire.</strong></p>
  <p>
    Kopiere Text aus dem eigenen Fenster oder füge ihn als bearbeitbaren Entwurf in eines von sieben Coding-Tools im Terminal ein.<br>
    PipeWire-Aufnahme in der Sandbox und NVIDIA Parakeet / Whisper über whisper.cpp auf AMD-GPU oder Prozessor.
  </p>

  <p>
    <a href="CHANGELOG.md"><img alt="Version 1.15.0" src="https://img.shields.io/badge/version-1.15.0-0096d6?style=flat"></a>
    <a href="docs/de/einrichtung.md"><img alt="Doku" src="https://img.shields.io/badge/doku-einrichtung%20%26%20bedienung-2ea44f?style=flat&logo=readthedocs&logoColor=white"></a>
    <a href="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml/badge.svg?branch=main"></a>
    <img alt="Plattform Linux (Wayland & PipeWire)" src="https://img.shields.io/badge/platform-Linux%20(Wayland)-2563eb?style=flat&logo=linux&logoColor=white">
    <a href="LICENSE"><img alt="Lizenz: GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-blue?style=flat"></a>
  </p>

  <p>
    <a href="README.md">English</a> · <b>Deutsch</b>
    &nbsp;&nbsp;|&nbsp;&nbsp;
    <a href="#installieren">Installieren</a> ·
    <a href="#ansichten-und-funktionen">Ansichten</a> ·
    <a href="#sieben-coding-tools-im-terminal">Coding-Tools</a> ·
    <a href="#datenschutz-und-sandboxen">Datenschutz</a> ·
    <a href="#fehlerhilfe">Fehlerhilfe</a>
  </p>
</div>

<div align="center">
  <img alt="Stumme Whisptastic-Demo: Kürzel im Terminal auslösen, lokal mit Live-Welle aufnehmen, offline erkennen und bearbeitbaren Entwurf vor Enter einfügen" src="docs/assets/demo-de.gif" width="820">
  <br><sub>Kürzel drücken, sprechen während der Chat sichtbar bleibt, Enter für lokale Erkennung. Der bearbeitbare Entwurf landet im Eingabefeld und wartet auf dein eigenes Enter. (Echtes Whisptastic-GTK-4-Overlay über einer illustrierten Terminalsitzung mit synthetischem Text.)</sub>
</div>

## Installieren

Als normaler Benutzer ausführen (nie mit `sudo`). Die Ersteinrichtung benötigt `git`, das System-Python 3 sowie Internetzugang, um `whisper.cpp` v1.9.5 zu kompilieren und das Standardmodell (~416 MB, geprüft über Größe und SHA256) herunterzuladen.

Eingebaute Paketbefehle gibt es für diese Distributionen:

<p>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Fedora" src="https://img.shields.io/badge/Fedora-51A2DA?style=flat&logo=fedora&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Debian" src="https://img.shields.io/badge/Debian-A81D33?style=flat&logo=debian&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu-E95420?style=flat&logo=ubuntu&logoColor=white"></a>
  <a href="docs/de/einrichtung.md#pakete"><img alt="Arch Linux" src="https://img.shields.io/badge/Arch%20Linux-1793D1?style=flat&logo=archlinux&logoColor=white"></a>
</p>

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check   # prüft Pakete und Installationsstand (Status 1, solange Punkte offen sind)
./install.sh           # baut whisper.cpp, lädt und prüft das Standardmodell, führt Selbsttests aus
```

Wenn `./install.sh --check` fehlende Pakete meldet, installiere sie mit dem angezeigten Befehl (siehe [docs/de/einrichtung.md#pakete](docs/de/einrichtung.md#pakete)) und starte danach `./install.sh`.

- **Beliebig oft ausführbar:** `install.sh` prüft Pakete und Dateibesitz vor Änderungen, löscht oder überschreibt nie fremde Dateien oder Symlinks, baut `whisper.cpp` im eigenen versionierten Verzeichnis (`~/.local/share/whisptastic/engine/`, `~/.local/src/whisper.cpp` bleibt unberührt) und endet mit Fehlerstatus, wenn Selbsttests fehlschlagen. Es verändert nie die Konfiguration deines Coding-Tools oder Terminals (außer dass es die Herdr-Tastenbelegung von Versionen vor 1.10.0 mit Sicherung entfernt) und legt für Pi und OMP nur seine eigene Erweiterungsdatei an.
- **Suchpfad (`PATH`):** Die Starter landen in `~/.local/bin/`. Liegt der Ordner nicht im `PATH`, starte `~/.local/bin/whisptastic` direkt (oder nimm `~/.local/bin` in den `PATH` auf).
- **Pi und OMP:** Deren Erweiterungen werden nur angelegt, wenn `~/.pi/agent` bzw. `~/.omp/agent` bereits vorhanden sind. Nach dem ersten Start von Pi oder OMP einfach `./install.sh` erneut ausführen, dann in Pi `/reload` eingeben bzw. OMP neu starten.

### Voraussetzungen und getestete Plattformen

| Bereich | Stand |
| --- | --- |
| **Architektur & Basis** | Linux `x86_64`, Wayland-Sitzung, PipeWire, GTK 4, privates tmpfs-`$XDG_RUNTIME_DIR`, unprivilegiertes Bubblewrap. |
| **Fedora 44 (KDE Plasma 6, PipeWire 1.6)** | Auf echtem Desktop getestet, mit echtem Mikrofon und AMD-Grafikkarte (Mesa RADV, Vulkan). |
| **Debian 13, Ubuntu 24.04, Arch Linux** | Im Container getestet: Installer, Unit-Tests und Spracherkennung auf der CPU. Noch nicht auf echtem Desktop geprüft. |
| **Andere `x86_64`-Distributionen** | Ungetestet. ARM und X11 werden nicht unterstützt. |
| **Desktop-Overlay** | Schwebende Ebene (`gtk4-layer-shell`) auf **KDE Plasma 6** getestet. Unter **GNOME** öffnet es als normales Fenster. **Sway** und **Hyprland** sind ungetestet. |
| **GPU-Beschleunigung** | Optional. Genutzt werden nur **AMD**-Karten (Mesa RADV, Vulkan). Alles andere rechnet auf dem Prozessor. |

## Was es ist

Whisptastic ist ein **lokales Diktat-Werkzeug für Linux**. Es nimmt deine Stimme auf und macht daraus **auf deinem eigenen Rechner** Text, ohne Cloud-Transkription und ohne Netzwerkzugriff beim Diktieren.

Whisptastic nimmt lokal auf und sendet den Entwurf nicht ab. Nutze es eigenständig als Diktatfenster mit Kopieren-Knopf oder verbunden mit einem von sieben Coding-Tools im Terminal, in denen der Text als bearbeitbarer Entwurf im Eingabefeld landet. Du liest, korrigierst und drückst selbst Enter. Das Zielprogramm, in das du einfügst, kann den Text nach dem Einfügen oder Abschicken speichern, protokollieren oder versenden.

„Coding-Tools im Terminal“ meint hier gezielt die Eingabefelder von **OpenCode**, **Aider**, **Pi**, **OMP**, **Claude Code**, **Codex** und **Antigravity CLI**, also keine allgemeine Agenten-Schnittstelle, keine Sprachsteuerung für Befehle und keinen eigenen Modell-Client. Weil Whisptastic nur den Entwurf schreibt, kann die gesamte Kette auf Wunsch lokal bleiben: **OpenCode** und **Aider** lassen sich mit einem lokalen Modell betreiben (zum Beispiel über Ollama, siehe [Lokale Modelle](docs/de/einrichtung.md#lokale-modelle)), und das eigenständige Fenster arbeitet mit jeder lokalen Anwendung zusammen. Weitere Integrationen sind geplant, siehe [Roadmap](#roadmap).

## Ansichten und Funktionen

### Standardfenster und Live-Wellenform

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-de-light.png">
    <img alt="Whisptastic-Standardfenster während der Aufnahme mit Timer, Live-Wellenform, Space-Modi sowie Aufnahme- und Fertig-Knopf" src="docs/screenshots/studio-de-dark.png" width="480">
  </picture>
  <br><sub>Standardansicht während der Aufnahme: großer Monospace-Timer (bis 15 Min.), Live-Cairo-Welle, Mikrofonauswahl und Space-Modus</sub>
</div>

- **Mikrofon nur auf Ansage:** Die Aufnahme startet erst nach Space, Enter, Klick auf Aufnahme oder manuellem Pegeltest in den Einstellungen, nie von selbst.
- **Drei Space-Modi:** *Space pausiert* (Standard: Pause/Weiter per Space, Erkennen per Enter), *Space beendet* (zweites Space erkennt direkt) oder *Space halten* (Push-to-Talk).
- **Schutz vor versehentlichem Verlust:** Warnt nach 2 s ohne Signal (Mikro stumm oder Pegel auf Null), rettet frühere Segmente bei Abbruch und fragt ab 30 s Audio vor dem Verwerfen nach einem zweiten Tastendruck.
- **Deutsch und Englisch:** Beide Sprachen funktionieren gemischt im selben Satz, und die Oberfläche spricht ebenfalls beides.

### Kompakte Mini-Ansicht

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/mini-de-light.png">
    <img alt="Kompakte Mini-Ansicht von Whisptastic mit Live-Punkt, Timer, Welle, Pause-, Fertig- und Erweitern-Knopf" src="docs/screenshots/mini-de-dark.png" width="380">
  </picture>
  <br><sub>Mini-Ansicht (Wechsel mit P): schmale schwebende Leiste, die den Chat dahinter sichtbar lässt</sub>
</div>

- **Schwebt über dem Chat:** Nutzt `gtk4-layer-shell` auf unterstützten Wayland-Desktops (getestet unter KDE Plasma 6) ohne Taskleisteneintrag. Anderswo (etwa unter GNOME) öffnet es als normales Fenster.
- **Merkt sich den Platz:** Beliebige freie Fläche ziehen zum Verschieben. Bei Warnungen oder Fehlern wechselt Whisptastic automatisch in die Standardansicht, damit Hinweise lesbar bleiben.
- **Folgt Hell- und Dunkelmodus:** Passt sich unter GTK 4.20+ live an das Systemdesign an.

### Eigenständige Vorschau und Zwischenablage

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/preview-de-light.png">
    <img alt="Eigenständige Whisptastic-Vorschau mit erkanntem Text und Knopf Alles temporär kopieren (45 s)" src="docs/assets/preview-de-dark.png" width="460">
  </picture>
  <br><sub>Eigenständiger Modus (whisptastic oder Anwendungsmenü): Text prüfen, Teilbereiche markieren oder komplett kopieren (45 s automatisches Leeren)</sub>
</div>

- **Für jedes Programm nutzbar:** `whisptastic` (oder **Whisptastic** aus dem Anwendungsmenü) startet unabhängig von Coding-Tools.
- **Kurzlebige Zwischenablage:** Der Kopieren-Knopf setzt KDEs Passwort-Hinweis (`x-kde-passwordManagerHint`) und leert die Zwischenablage nach 45 Sekunden automatisch (Zwischenablage-Manager können dennoch Kopien behalten, siehe [Datenschutz und Sandboxen](#datenschutz-und-sandboxen)).

### Einstellungen, Mikrofontest und Wörterbuch

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/settings-de-light.png">
        <img alt="Whisptastic-Einstellungen mit Mikrofonauswahl, Pegeltest, Modellwahl, Hardware-Zeile und Diktatkürzel" src="docs/screenshots/settings-de-dark.png" width="430">
      </picture>
      <br><sub>Einstellungen (Taste S): Ampel-Mikrofontest, geprüfte Katalogmodelle, Hardware-Schalter und eigenes Diktatkürzel</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <picture>
        <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/dictionary-de-light.png">
        <img alt="Whisptastic-Wörterbuch mit eigenen Ersetzungen und Whisper-Hinweisen" src="docs/screenshots/dictionary-de-dark.png" width="430">
      </picture>
      <br><sub>Persönliches Wörterbuch: Fachbegriffe und Ersetzungen für jedes Modell</sub>
    </td>
  </tr>
</table>

- **Live-Mikrofontest:** Ampel-Pegelanzeige (Grün gut, Gelb zu leise, Rot stumm oder übersteuert) stoppt nach 30 s von selbst. Nichts wird gespeichert.
- **Eigenes Wörterbuch & gesprochene Zeichen:** Schreibhinweise für Whisper oder Ersetzungen `gehört -> Wort` für alle Modelle (`~/.config/whisptastic/dictionary.txt`). Eingebaute gesprochene Zeichen (`Schrägstrich` → `/`, `umgekehrter Schrägstrich` → `\`, `Prozentzeichen` → `%`) lassen sich abschalten.
- **Hardware & Fehlertöne:** Unter *Hardware* zwischen AMD-Vulkan-GPU und CPU-Threads umschalten und die mitgelieferten KDE-Ocean-Fehlertöne wählen oder stumm schalten.

## Sieben Coding-Tools im Terminal

Jedes unterstützte Coding-Tool erhält den Text über seinen eigenen offiziellen Entwurfsweg. Whisptastic tippt nie Zeichen ins Terminal und drückt nie Enter.

**Ehrliche Grenzen der Übergabe:**

- **Claude Code, Codex, OpenCode und Aider (PTY-Relay + externer Editor):** Auf einer schwebenden Wayland-Ebene (`gtk4-layer-shell`) bleibt das Fenster nach Enter offen, bis der Editor-Adapter bestätigt, dass die **Entwurfsdatei geschrieben wurde** (das belegt das Schreiben der Datei, noch nicht die spätere Darstellung in der Ziel-Oberfläche). Blockiert ein Dialog die Editor-Taste oder ist Aider mit einem Befehl bzw. einer `(Y)es/(N)o`-Rückfrage beschäftigt, warnt Whisptastic (mit wählbarem Fehlerton) und hält den Text 10 Minuten lang für das nächste Diktatkürzel bereit. Mit <kbd>R</kbd> im frisch geöffneten Fenster lässt sich das letzte Diktat des Relays noch einmal anbieten. Ohne Layer-Shell (etwa unter GNOME) schließt das Fenster direkt nach Enter und Desktop-Benachrichtigungen melden Übergabefehler.
- **Pi und OMP (Erweiterungen über `setEditorText()`):** Das Whisptastic-Fenster schließt direkt nach Enter. Erst nach dem Prozessende prüft die Erweiterung, ob die Sitzung noch frei und der Entwurf unverändert ist. Hat sich dazwischen etwas geändert, **bricht sie das Einfügen ab** und meldet es im Chat, statt Text zu überschreiben. Bei Erfolg erscheint eine Bestätigung im Chat (*„Diktat eingefügt. Nicht gesendet.“*).

<table>
  <tr>
    <td width="50%" align="center">
      <img alt="Claude-Code-Integration: whisptastic-agent claude mit Whisptastic-Übergabe-Overlay und synthetischem Entwurf im Eingabefeld" src="docs/assets/integrations/claude-code-de.png" width="100%"><br>
      <b>Claude Code</b><br><sub><code>whisptastic-agent claude</code> · Strg+G externer Editor</sub>
    </td>
    <td width="50%" align="center">
      <img alt="Codex-Integration: codex-voice mit Whisptastic-Übergabe-Overlay und synthetischem Entwurf im Eingabefeld" src="docs/assets/integrations/codex-de.png" width="100%"><br>
      <b>Codex</b><br><sub><code>codex-voice</code> · Strg+G externer Editor</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img alt="OpenCode-Integration: opencode-voice mit lokalem Ollama-Modell, Whisptastic-Overlay und synthetischem Entwurf" src="docs/assets/integrations/opencode-de.png" width="100%"><br>
      <b>OpenCode</b><br><sub><code>opencode-voice</code> · Strg+Alt+G externer Editor</sub>
    </td>
    <td width="50%" align="center">
      <img alt="Aider-Integration: aider-voice mit Whisptastic-Übergabe-Overlay und synthetischem Entwurf im Eingabefeld" src="docs/assets/integrations/aider-de.png" width="100%"><br>
      <b>Aider</b><br><sub><code>aider-voice</code> · Strg+X Strg+E externer Editor</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img alt="Pi-Integration: /voice-Erweiterung fügt synthetischen Entwurf über setEditorText ein, mit Whisptastic-Mini-Overlay" src="docs/assets/integrations/pi-de.png" width="100%"><br>
      <b>Pi</b><br><sub><code>/voice</code> oder Kürzel · <code>setEditorText()</code></sub>
    </td>
    <td width="50%" align="center">
      <img alt="OMP-Integration: /voice-local-Erweiterung fügt synthetischen Entwurf über setEditorText ein, mit Whisptastic-Mini-Overlay" src="docs/assets/integrations/omp-de.png" width="100%"><br>
      <b>OMP</b><br><sub><code>/voice-local</code> oder Kürzel · <code>setEditorText()</code></sub>
    </td>
  </tr>
</table>

<p align="center">
  <sub>Echte Whisptastic-GTK-4-Overlays über illustrierten Terminalsitzungen mit synthetischen Entwürfen, die vor Enter anhalten. Dokumentierte getestete Versionen: Claude Code 2.1.341, codex-cli 0.177.3, OpenCode 2.4.0, aider 0.86.2, Pi 1.8.0, OMP 19.1.1.</sub>
</p>

## Schnellstart und Steuerung

### Starten und Diktat auslösen

| Ziel | Starten | Diktat auslösen | Entwurfsweg |
| --- | --- | --- | --- |
| **Eigenständig** (jedes Programm) | Anwendungsmenü › **Whisptastic** (oder `whisptastic`) | Aufnehmen & Kopieren klicken | Vorschaufenster → 45-s-Zwischenablage |
| **OpenCode** | `opencode-voice` (alle Argumente gehen durch) | <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Relay → `Strg+Alt+G` externer Editor |
| **Aider** | `aider-voice` | <kbd>Strg+Alt+V</kbd> (oder <kbd>Meta+Leertaste</kbd> in Konsole) | Relay → `Strg+X` `Strg+E` externer Editor |
| **Pi** | `pi` (nach `/reload`) oder `pi-voice` | `/voice`, <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Erweiterung → `setEditorText()`, oder Relay → `Strg+G` externer Editor |
| **OMP** | `omp` (nach Neustart) | `/voice-local`, <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Erweiterung → `setEditorText()` |
| **Claude Code** | `whisptastic-agent claude` | <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Relay → `Strg+G` externer Editor |
| **Codex** | `codex-voice` | <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Relay → `Strg+G` externer Editor |
| **Antigravity CLI** | `agy-voice` (Übergabe noch nicht live getestet) | <kbd>Strg+Alt+V</kbd> oder <kbd>Meta+Leertaste</kbd> | Relay → `Strg+G` externer Editor |

**Zu den Diktatkürzeln (mit `whisptastic --key-test` prüfen):**

- **Standardkürzel <kbd>Strg+Alt+V</kbd>** vermeidet Standardbelegungen in GNOME, KDE Plasma, Xfce, Cinnamon, tmux, screen und zellij und funktioniert auch über SSH. Bekannte Grenzen: `xterm` benötigt `metaSendsEscape: true`. Über SSH oder in `tmux` kann `Esc` direkt gefolgt von `Strg+V` dieselben Bytes senden, und eigene Desktop- oder Terminalkürzel können die Taste weiterhin abfangen.
- **Optionales Einhand-Kürzel <kbd>Meta+Leertaste</kbd>** funktioniert nur, wenn der Desktop die Taste frei lässt (frei unter KDE Plasma, Xfce, MATE und Hyprland, standardmäßig belegt unter GNOME, Cinnamon, Budgie, Pantheon, COSMIC und Sway) und das Terminal Meta bzw. das Kitty-Tastaturprotokoll meldet (getestet in Konsole 26.08, WezTerm mit `config.enable_kitty_keyboard = true` und Herdr 0.9.5, nicht unterstützt in VTE-Terminals, xterm, tmux und GNU screen, und in Aider meldet nur Konsole die Taste).
- Führe `whisptastic --key-test` direkt in deinem Terminal aus, um zu prüfen, was wirklich ankommt und welche Schicht eine Taste abfängt, oder wähle unter **Einstellungen › Diktiertaste** eine andere Zusatztaste (siehe [docs/de/einrichtung.md#diktiertaste](docs/de/einrichtung.md#diktiertaste)).

### Tasten im Whisptastic-Fenster

| Taste | Aktion |
| --- | --- |
| <kbd>Space</kbd> | Aufnehmen, pausieren, weiter (je nach gewähltem Space-Modus) |
| <kbd>Rechte Strg</kbd> | Im bereiten Fenster ohne vorherige Abschnitte: kurz tippen startet freihändig, der nächste Einzeldruck beendet; ab 250 ms halten nimmt bis zum Loslassen auf und erkennt einmal |
| <kbd>Enter</kbd> | Freihändig starten oder beenden und Text erkennen |
| <kbd>Rücktaste</kbd> | Aufnahme verwerfen (ab 30 s Audio zweimal binnen 2,5 s drücken) |
| <kbd>M</kbd> | Space-Modus wechseln |
| <kbd>P</kbd> | Zwischen Standard- und Mini-Ansicht wechseln |
| <kbd>S</kbd> | Einstellungen öffnen (bei ausgeschaltetem Mikrofon) |
| <kbd>R</kbd> | Letztes Diktat des Relays erneut anbieten (Relay-Tools auf schwebender Ebene) |
| <kbd>Esc</kbd> | Schließen ohne Einfügen (ab 30 s Audio zweimal binnen 2,5 s drücken) |

Alle Tasten, Ansichten und Einstellungen: [docs/de/bedienung.md](docs/de/bedienung.md).

## Erkennung und Modelle

Gemessen auf einem Laptop mit 8-Kern-x86_64-APU (4 CPU-Threads, `nice -n 19`) und integrierter Vulkan-Grafik (Mesa RADV). Der Testsatz umfasst 56 Clips aus [google/fleurs](https://huggingface.co/datasets/google/fleurs) (CC-BY-4.0): 26 deutsche Clips (5,04 Min., davon 9 mit Fachbegriffen) und 30 englische Clips (5,00 Min., davon 12 mit Fachbegriffen). Jeder Clip läuft in einer frischen Bubblewrap-Sandbox, genau wie beim Diktieren im Alltag. Die Wortfehlerrate (WER) wird nach Kleinschreibung und ohne Satzzeichen berechnet, Zahlen bleiben wie geschrieben.

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/benchmark-de-light.svg">
    <img alt="FLEURS-Vergleich von CPU-Echtzeitfaktor und Wortfehlerrate für Deutsch und Englisch bei Parakeet TDT und Whisper" src="docs/assets/benchmark-de-dark.svg" width="100%">
  </picture>
</div>

| Modell | Katalog-ID | Größe | WER DE | WER EN | RTF CPU | RTF GPU | RAM-Spitze (CPU) | Lizenz |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Parakeet TDT 0.6B v3 q4_k** *(Standard)* | `parakeet-compact` | 396 MiB | 5,5 % | 3,5 % | 0,13x | 0,18x | 533 MiB | CC-BY-4.0 |
| Parakeet TDT 0.6B v3 q8_0 | `parakeet-precise` | 638 MiB | 6,2 % | 3,6 % | 0,22x | 0,19x | 765 MiB | CC-BY-4.0 |
| Parakeet TDT 0.6B v3 f16 | *nicht im Katalog* | 1198 MiB | 6,2 % | 3,6 % | 0,21x | 0,14x | 1326 MiB | CC-BY-4.0 |
| Whisper medium q5_0 | `whisper-medium` | 514 MiB | 5,7 % | 3,5 % | 1,16x | 0,23x | 1119 MiB | MIT |
| Whisper large-v3-turbo q5_0 | `whisper-turbo` | 547 MiB | 5,7 % | 3,5 % | 1,27x | 0,43x | 795 MiB | MIT |
| Whisper large-v3-turbo q8_0 | *nicht im Katalog* | 834 MiB | 5,7 % | 3,6 % | 1,18x | 0,23x | 1081 MiB | MIT |
| Whisper large-v3 q5_0 | *nicht im Katalog* | 1031 MiB | 5,3 % | 3,3 % | 1,97x | 0,33x | 1979 MiB | MIT |
| Whisper small f16 | `whisper-small` | 465 MiB | 12,1 % | 4,5 % | 0,43x | 0,20x | 752 MiB | MIT |
| Whisper base f16 | `whisper-base` | 141 MiB | 20,7 % | 8,3 % | 0,13x | 0,13x | 285 MiB | MIT |
| Distil-Whisper large-v3.5 f16 *(nur EN)* | *nicht im Katalog* | 1449 MiB | k. A. | 3,9 % | 2,50x | 0,27x | 1653 MiB | MIT |

**Warum der Katalog unverändert bleibt:** `parakeet-compact` (Parakeet TDT 0.6B v3 q4_k) bleibt der Standard. Auf diesem Laptop erreicht es 5,5 % WER im Deutschen und 3,5 % im Englischen (3,7 % und 2,1 % bei den Fachbegriff-Sätzen) bei 0,13x Echtzeit auf der CPU und 533 MiB RAM-Spitze. `Whisper large-v3 q5_0` liegt insgesamt 0,2 Prozentpunkte niedriger, schneidet aber bei Fachbegriffen schlechter ab (4,7 % DE, 3,8 % EN), rechnet auf der CPU 15-mal langsamer und belegt knapp 2 GiB RAM. `Distil-Whisper large-v3.5` versteht nur Englisch und liegt selbst dort hinter Parakeet. Andere aktuelle Modellfamilien wie NVIDIA Canary, Qwen3-ASR, Moonshine oder Voxtral laufen nicht auf dem `whisper.cpp`-Backend (`whisper-cli` und `parakeet-cli`) und bräuchten eine eigene, separat gesandboxte Engine.

**Grenzen dieser Messung:** FLEURS besteht aus vorgelesenen Sätzen, nicht aus freiem Diktat. Der deutsche FLEURS-Testsatz enthält nur männliche Sprecher (der englische enthält weibliche und männliche Stimmen). WER und GPU-Geschwindigkeit decken alle 56 Clips ab, CPU-Geschwindigkeit und CPU-RAM wurden an einer festen Teilmenge von 10 Clips gemessen (5 Deutsch, 5 Englisch). Da Whisptastic für jedes Diktat eine frische Sandbox startet, kostet der Vulkan-Start bei kurzen Clips rund 1 s, sodass die CPU bei kurzen Parakeet-Aufnahmen etwas schneller ist als die GPU. Bei längeren Aufnahmen liegt die GPU vorn.

Wer die Messung lokal wiederholen oder die Rohdaten prüfen möchte, findet Skript und Tabelle in [tools/bench/benchmark.py](tools/bench/benchmark.py) und [tools/bench/results.csv](tools/bench/results.csv) (Audiodateien liegen nicht im Repository). Geprüfte Katalogmodelle zeigen und laden: `./install.sh --list-models` und `./install.sh --model <id>`. Modelle stammen ausschließlich aus `models.json` und werden erst nach exakter Größen- und SHA256-Prüfung installiert. Details: [docs/de/modelle.md](docs/de/modelle.md).

## Datenschutz und Sandboxen

> [!NOTE]
> **Whisptastic nimmt lokal auf deinem Rechner auf, erkennt lokal und sendet den Entwurf nicht ab.** Das Zielprogramm, in das du einfügst (Cloud-Coding-Tool, lokaler Modell-Client oder Zwischenablage-Manager), kann den Text nach dem Einfügen oder Abschicken speichern, protokollieren oder übertragen.

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-de-light.svg">
    <img alt="Whisptastic-Aufbau: GTK-4-Overlay, Offline-Bubblewrap-Sandboxen für pw-record und whisper.cpp, private JSON-Pipe und offizielle Entwurfsübergabe an Coding-Tools oder Vorschau" src="docs/assets/architecture-de-dark.svg" width="100%">
  </picture>
</div>

- **Kein Netzwerk beim Diktieren:** Aufnahme (`pw-record`) und Erkennung (`whisper.cpp`) laufen in Bubblewrap-Sandboxen mit isoliertem Netzwerk-Namespace. Netzwerkzugriff erfolgt nur bei der Einrichtung (`install.sh` lädt `whisper.cpp` von GitHub und geprüfte Modelle von Hugging Face).
- **Audio im Arbeitsspeicher:** Audio liegt als namenlose `0600`-Datei (`O_TMPFILE`) in `$XDG_RUNTIME_DIR` (tmpfs) und wird nicht bewusst auf Platte gespeichert. *Ehrliche Grenze:* Wie jeder Arbeitsspeicher oder tmpfs kann das Betriebssystem Inhalte in den Swap auslagern, falls Swap aktiv ist.
- **Grenzen bei Zielprogrammen und System:** **Codex** schreibt seine temporäre Editor-Datei auf Platte nach `~/.codex/editor/`. **Aider** führt eigene Verlaufsdateien (`.aider.input.history`, `.aider.chat.history.md`). **Zwischenablage-Manager** können kopierten Text im eigenständigen Modus trotz 45-s-Leerung und KDE-Passwort-Hinweis behalten. **Whisper-Wörterbuchhinweise** stehen während der Erkennung als Prozessargument in `/proc/<pid>/cmdline`, daher gehören keine Geheimnisse ins Wörterbuch oder in Fehlerberichte.

Vollständiges Sicherheitsmodell, Sandbox-Aufbau und akzeptierte Restrisiken: [docs/de/sicherheit.md](docs/de/sicherheit.md).

## Fehlerhilfe

Erster Schritt bei fast jedem Problem: `./install.sh --check` (zeigt fehlende Pakete und den Installationsstand, ohne etwas zu verändern).

| Problem | Ursache und Lösung |
| --- | --- |
| *„Kaum Signal“* oder roter Mikrofontest | Mikrofon stummgeschaltet (Hardware-Schalter/LED) oder Eingangspegel auf Null. |
| <kbd>Strg+Alt+V</kbd> bewirkt nichts | Tool wurde ohne `*-voice`-Starter gestartet (auch bei `--resume`) oder Desktop/Terminal fängt die Taste ab. `whisptastic --key-test` ausführen. |
| <kbd>Meta+Leertaste</kbd> tippt ein Leerzeichen oder tut nichts | Desktop belegt `Super+Leertaste` (z. B. GNOME) oder Terminal meldet kein Meta-/Kitty-Protokoll. `whisptastic --key-test` prüfen oder <kbd>Strg+Alt+V</kbd> nutzen. |
| *„Nicht übernommen“* im Fenster oder als Hinweis | Im Tool war ein Dialog offen. <kbd>Esc</kbd> schließt ihn, danach Diktatkürzel erneut drücken (Entwurf wartet bis 10 Min.). |
| *„Wartet auf Aider“* | Aider antwortet, führt einen Befehl aus oder stellt eine `(Y)es/(N)o`-Frage. Frage beantworten bzw. Befehl abwarten, dann folgt der Entwurf am nächsten Prompt. |
| Langsame Erkennung, CPU bei 100 % | GPU in den Einstellungen deaktiviert, keine AMD-GPU oder Vulkan-Build fehlt (`./install.sh --check` prüfen). |

Weitere Lösungen (Bluetooth-HFP-Profil, OpenCode-Strg+V-Timing, Upstream-PyGObject-Warnung): [docs/de/fehlerhilfe.md](docs/de/fehlerhilfe.md).

<details>
<summary>Aktualisieren und Deinstallieren</summary>

**Aktualisieren:**

```sh
cd whisptastic
git pull
./install.sh
```

Danach in Pi `/reload` ausführen, OMP neu starten und Sitzungen mit `*-voice`-Starter neu starten.

**Deinstallieren:**

1. Whisptastic schließen.
2. `~/.local/share/whisptastic/` (enthält auch Whisptastics Engine-Build und Modelle), `~/.config/whisptastic/` und `~/.local/state/whisptastic/` entfernen.
3. `~/.local/bin/whisptastic`, `~/.local/bin/whisptastic-agent`, `~/.local/bin/codex-voice`, `~/.local/bin/opencode-voice`, `~/.local/bin/aider-voice`, `~/.local/bin/agy-voice`, `~/.local/bin/pi-voice`, `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`, `~/.pi/agent/extensions/whisptastic.ts` und `~/.omp/agent/extensions/whisptastic.ts` entfernen.
4. Optional: Falls eine ältere Version `~/.local/src/whisper.cpp/` angelegt hat, nur entfernen, wenn darin keine eigenen Daten liegen.
5. In Pi `/reload` ausführen sowie OMP und alle `*-voice`-Sitzungen neu starten.

Vollständige Hinweise zu Migration und Deinstallation: [docs/de/einrichtung.md#deinstallieren](docs/de/einrichtung.md#deinstallieren).

</details>

## Doku

| Leitfaden | Inhalt |
| --- | --- |
| [docs/de/einrichtung.md](docs/de/einrichtung.md) | Paketlisten je Distribution, `install.sh`, Einrichtung je Tool, Diktatkürzel, Wörterbuch, Update, Deinstallation |
| [docs/de/bedienung.md](docs/de/bedienung.md) | Standard- und Mini-Ansicht, Tasten, Space-Modi, Einstellungen, Mikrofone und Bluetooth |
| [docs/de/modelle.md](docs/de/modelle.md) | Geprüfter Modellkatalog, Modelle ergänzen, Messmethode |
| [docs/de/sicherheit.md](docs/de/sicherheit.md) | Bubblewrap-Sandboxen, Speicherorte, akzeptierte Restrisiken |
| [docs/de/fehlerhilfe.md](docs/de/fehlerhilfe.md) | Häufige Probleme, Diagnose und Lösungen |
| [docs/de/entwicklung.md](docs/de/entwicklung.md) | Unit- und Integrationstests, Dateiaufbau, weiteren Adapter anbinden, getestete Versionen |
| Projektdateien | [CHANGELOG.md](CHANGELOG.md) (Englisch) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [THIRD_PARTY.md](THIRD_PARTY.md) |

## Roadmap

Geplant, noch nicht unterstützt. Jeder Punkt gilt erst nach einem echten Test als unterstützt:

- Weitere Coding-Tools im Terminal: Gemini CLI, Cursor Agent CLI
- Eigene Adapter für Tools mit lokalen Modellen (Ollama, llama.cpp und ähnliche). Heute geht das über OpenCode oder Aider mit lokalem Modell oder über das eigenständige Fenster
- GPU-Beschleunigung über AMD hinaus (Vulkan auf Intel und NVIDIA)
- Weitere Linux-Distributionen auf echten Desktops statt nur im Container geprüft

Ideen und Hardware-Testberichte sind gern als Issue willkommen.

## Mitmachen und Sicherheit

Fehlerberichte, Ideen und Desktop-/Hardware-Testberichte sind als Issue in eigenen Worten willkommen. Code-Beiträge werden nicht angenommen, siehe [CONTRIBUTING.md](CONTRIBUTING.md#deutsch). Sicherheitslücken bitte privat melden, siehe [SECURITY.md](SECURITY.md).

## Lizenz und Danksagung

Whisptastic ist freie Open-Source-Software unter der [GNU General Public License v3.0 oder neuer](LICENSE) (`GPL-3.0-or-later`), © 2026 LabHali. Du darfst sie frei nutzen, ändern, forken und weitergeben, auch im Job und in kommerziellen Projekten. Wer geänderte Versionen weitergibt, muss deren Quelltext unter derselben Lizenz veröffentlichen. Der Name *Whisptastic* und das Logo gehören dem Maintainer. Forks bitte umbenennen, damit Nutzer sie unterscheiden können.

Whisptastic ist ein unabhängiges Projekt und nicht mit Anthropic, OpenAI, NVIDIA, Google, KDE oder den Machern von OpenCode, Aider, Ollama, Pi, OMP, Cursor oder Herdr verbunden oder von ihnen unterstützt. Ihre Namen dienen nur dazu zu beschreiben, womit Whisptastic zusammenarbeitet. `whisper.cpp` und die Modellgewichte sind nicht enthalten, `install.sh` lädt sie aus den Originalquellen. Ihre Lizenzen und die Namensnennung für NVIDIA Parakeet (`CC-BY-4.0`) stehen in [THIRD_PARTY.md](THIRD_PARTY.md). Die drei Fehlertöne in `sounds/` stammen unverändert aus KDEs Ocean-Klangthema und stehen weiter unter `CC-BY-SA-4.0` (© 2023 Guilherme Marçal Silva), siehe [THIRD_PARTY.md](THIRD_PARTY.md).

Entwickelt mit Hilfe von Claude Code (Anthropic).

<p align="center">
  <a href="docs/de/einrichtung.md">Einrichtung</a>
  &nbsp;&middot;&nbsp;
  <a href="docs/de/bedienung.md">Bedienung</a>
  &nbsp;&middot;&nbsp;
  <a href="docs/de/sicherheit.md">Sicherheit</a>
  &nbsp;&middot;&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
  &nbsp;&middot;&nbsp;
  <a href="https://github.com/LabHali/whisptastic/issues">Issues</a>
</p>
