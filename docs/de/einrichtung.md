# Einrichtung

[README](../../README.de.md) · **Einrichtung** · [Bedienung](bedienung.md) · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

## Pakete

`./install.sh --check` zeigt den passenden Befehl für deine Distribution. Dieselben Listen hier:

**Fedora**

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake make gcc-c++
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # AMD-Grafik, optional
```

**Debian, Ubuntu**

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 bubblewrap pipewire-bin util-linux curl git cmake make g++
sudo apt install libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0  # schwebende Ebene, ab Debian 13, nicht in Ubuntu 24.04
sudo apt install libvulkan-dev glslc spirv-headers mesa-vulkan-drivers  # AMD-Grafik, optional
```

**Arch Linux**

```sh
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell bubblewrap pipewire pipewire-audio util-linux curl git cmake make gcc
sudo pacman -S --needed vulkan-headers vulkan-icd-loader shaderc spirv-headers vulkan-radeon  # AMD-Grafik, optional
```

Nur für die Integrationstests: `espeak-ng` und `ffmpeg`.

Andere Distributionen: dieselben Bibliotheken unter ihren Namen. `install.sh` prüft Befehle und Dateien, keine
Paketnamen.

**Desktop:** Whisptastic braucht eine Wayland-Sitzung. Unter KDE Plasma schwebt es über dem Chat (getestet). Andere Desktops mit
Layer-Shell-Unterstützung wie Sway oder Hyprland sollten genauso gehen, ungetestet. Sonst, zum Beispiel unter GNOME, öffnet es ein normales Fenster.

## install.sh

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check               # nur prüfen, ändert nichts, Exit-Code 1 bei offenen Punkten
./install.sh                       # installieren oder reparieren, darf beliebig oft laufen
./install.sh --list-models         # Modellkatalog und was installiert ist
./install.sh --model whisper-turbo # weiteres Katalogmodell laden
./install.sh --herdr               # optional, siehe „Herdr“ unten
```

Was es macht:

1. Prüft die Pakete.
2. Kopiert das Programm nach `~/.local/share/whisptastic/`.
3. Klont whisper.cpp **v1.9.5** nach `~/.local/src/whisper.cpp`, prüft, ob der Tag auf den erwarteten Commit zeigt, und baut es für den Prozessor (`build/`) und, wenn die
   Vulkan-Pakete da sind, für die Grafikkarte (`build-vulkan/`).
4. Lädt das Standardmodell in einen leeren Ordner, prüft Größe und SHA256 gegen `models.json` und verschiebt es erst
   dann schreibgeschützt an seinen Platz. Eine falsche Prüfsumme bricht ab.
5. Legt `whisptastic`, `claude-voice` und `codex-voice` in `~/.local/bin/` ab, dazu Icon und Menüeintrag.
6. Schreibt die Pi- und OMP-Erweiterung, wenn Pi oder OMP installiert sind.
7. Lässt die Unit-Tests laufen.

Die Konfiguration deines Agenten oder Terminals ändert es nie. Optionale Extras zeigt es als `info`.

Modelle nicht von einem anderen Rechner kopieren. `install.sh` lädt und prüft sie selbst.

## Je Agent

### Claude Code

Claude mit `claude-voice` statt `claude` starten. Alle Argumente gehen durch (`claude-voice --resume`). `claude-voice`
setzt Claudes externen Editor (`$VISUAL`) auf Whisptastic. Dann:

- **Strg+G** geht sofort und hängt nicht von Terminal-Einstellungen ab. Das ist Claudes Standardtaste für den externen Editor.
- **Strg+Alt+V** ist optional. Eintragen in `~/.claude/keybindings.json`:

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

  Dein Terminal muss Strg+Alt+V an das Programm weitergeben. Manche Terminals behalten die Taste für sich oder
  schicken sie in einer Form, die der Agent nicht erkennt. Passiert nichts, prüf die Tasteneinstellungen deines
  Terminals oder bleib bei Strg+G.

**Bleibt das Gespräch sichtbar?** Gemessen mit Claude Code 2.1.328:

- Klassischer Modus (Standard): Claude wechselt für den externen Editor auf einen leeren Bildschirm. Whisptastic
  schaltet während des Diktats zurück aufs Gespräch und vor der Übergabe wieder um. Davon kommt nichts in Claudes
  Eingabe an.
- Vollbildmodus (`"tui": "fullscreen"`): Claude löscht vor dem Editor-Aufruf seinen Bildschirm. Das Terminal bleibt
  leer, solange Whisptastic offen ist. Mit Herdr (unten) bleibt es sichtbar.

### Codex

Codex mit `codex-voice` statt `codex` starten. Alle Argumente gehen durch. Im Eingabefeld **Strg+G** drücken.

Codex zeigt das Gespräch weiter an, solange Whisptastic offen ist. Der Text wird an deinen Entwurf angehängt. Getestet
mit codex-cli 0.165.0. Codex legt seine Entwurfsdatei in `~/.codex/editor/` auf der Festplatte ab, siehe
[sicherheit.md](sicherheit.md).

### Pi und OMP

`install.sh` schreibt `~/.pi/agent/extensions/whisptastic.ts` und `~/.omp/agent/extensions/whisptastic.ts`. Danach in Pi
`/reload` tippen oder OMP neu starten.

- Pi: `/voice` in einem freien Chat, oder **Strg+Alt+V**, wenn dein Terminal die Taste weitergibt.
- OMP: `/voice-local` in einem freien Chat, oder **Strg+Alt+V**, wenn dein Terminal die Taste weitergibt.

Beide Befehle nehmen optional eine Sprache für Whisper-Modelle: `/voice de`, `/voice en` oder `/voice auto`. Ohne Angabe
erkennt Whisper die Sprache selbst, überall (Claude Code, Codex, die Taste und das eigene Fenster). Parakeet erkennt sie
immer selbst.

### Ohne Agent

Anwendungsmenü › **Whisptastic**, oder `whisptastic` im Terminal. Der Text erscheint in einer Vorschau. Der
Kopieren-Knopf legt ihn in die Zwischenablage.

## Herdr (optional)

Wer [Herdr](https://github.com/herdrdev/herdr) als Terminal-Arbeitsfläche nutzt: `./install.sh --herdr` trägt eine
Tastenbelegung in `~/.config/herdr/config.toml` ein (vorher Sicherung, zurückgesetzt, falls Herdr die Konfiguration
ablehnt).

Damit öffnet Strg+Alt+V in einem Claude-Pane Whisptastic, **ohne** vorher Claudes Editor aufzurufen. Claude bleibt so in
beiden Bildschirmmodi komplett sichtbar. Ist der Text fertig, schickt Whisptastic nur Strg+G an genau dieses Pane, und
Claudes Editor-Aufruf holt den Text ab. In Pi, OMP oder einer Shell geht die Taste unverändert weiter.

Zwischen Diktat und Strg+G liegt der Text in `$XDG_RUNTIME_DIR/whisptastic-pending/` (Ordner 0700, Datei 0600, atomar
geschrieben). Angenommen wird er nur innerhalb von 15 s nach Whisptastics eigenem Strg+G.

## Update

```sh
cd whisptastic
git pull
./install.sh
```

Danach in Pi `/reload`, OMP, Claude und Codex neu starten.

**Von einer Version vor 1.7.0** (installiert unter dem alten Namen `herdr-voice`): `install.sh` verschiebt
`~/.config/herdr-voice/` nach `~/.config/whisptastic/`, entfernt den alten Starter und die alten Pi/OMP-Erweiterungen
und stellt die Herdr-Taste auf den neuen Pfad um (mit Sicherung). Starter und Erweiterungen werden nur entfernt, wenn
ihr Inhalt zeigt, dass sie von Whisptastic sind. Im alten Programmordner werden nur Whisptastics eigene Dateinamen
entfernt. Der Ordner bleibt, wenn sonst noch etwas darin liegt, und wird nie angefasst, wenn er ein Git-Checkout ist.

## Deinstallieren

1. Whisptastic schließen.
2. `~/.local/share/whisptastic/` und `~/.config/whisptastic/` löschen.
3. `~/.local/bin/whisptastic`, `~/.local/bin/claude-voice`, `~/.local/bin/codex-voice`,
   `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`,
   `~/.pi/agent/extensions/whisptastic.ts`, `~/.omp/agent/extensions/whisptastic.ts` löschen.
4. Optional: `~/.local/src/whisper.cpp/` löschen (enthält auch die Modelle).
5. Falls eingetragen: den `ctrl+alt+v`-Eintrag in `~/.claude/keybindings.json` und den Whisptastic-Block
   in `~/.config/herdr/config.toml` entfernen.
6. In Pi `/reload`, OMP, Claude und Codex neu starten.

Schon gesendete Nachrichten bleiben im normalen Verlauf der Agenten.
