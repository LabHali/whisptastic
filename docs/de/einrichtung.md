# Einrichtung

[README](../../README.de.md) · **Einrichtung** · [Bedienung](bedienung.md) · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

## Pakete

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake gcc-c++
# Grafikkarte (nur AMD):
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers
# nur für die Integrationstests:
sudo dnf install espeak-ng ffmpeg
```

Die Paketnamen sind die von Fedora. Andere Distributionen haben dieselben Bibliotheken unter anderen Namen. Das ist
ungetestet.

## install.sh

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check               # nur prüfen, ändert nichts
./install.sh                       # installieren oder reparieren, darf beliebig oft laufen
./install.sh --list-models         # Modellkatalog und was installiert ist
./install.sh --model whisper-turbo # weiteres Katalogmodell laden
./install.sh --herdr               # optional, siehe „Herdr“ unten
```

Was es macht:

1. Prüft die Pakete.
2. Kopiert das Programm nach `~/.local/share/whisptastic/`.
3. Klont whisper.cpp **v1.9.5** nach `~/.local/src/whisper.cpp` und baut es für den Prozessor (`build/`) und, wenn die
   Vulkan-Pakete da sind, für die Grafikkarte (`build-vulkan/`).
4. Lädt das Standardmodell in einen leeren Ordner, prüft Größe und SHA256 gegen `models.json` und verschiebt es erst
   dann schreibgeschützt an seinen Platz. Eine falsche Prüfsumme bricht ab.
5. Legt `whisptastic`, `claude-voice` und `codex-voice` in `~/.local/bin/` ab, dazu Icon und Menüeintrag.
6. Schreibt die Pi- und OMP-Erweiterung, wenn Pi oder OMP installiert sind.
7. Lässt die Unit-Tests laufen.

`~/.claude/keybindings.json` und deine WezTerm-Konfiguration ändert es nie. Was dort fehlt, zeigt es als `TODO`.

Modelle nicht von einem anderen Rechner kopieren. `install.sh` lädt und prüft sie selbst.

## Je Agent

### Claude Code

Claude mit `claude-voice` statt `claude` starten. Alle Argumente gehen durch (`claude-voice --resume`). `claude-voice`
setzt Claudes externen Editor (`$VISUAL`) auf Whisptastic. Dann:

- **Strg+G** geht sofort. Das ist Claudes Standardtaste für den externen Editor.
- **Strg+Alt+V** braucht zwei Einträge. Die Belegung in `~/.claude/keybindings.json`:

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

  WezTerm gibt Strg+Alt+V von sich aus nicht ans Terminal weiter. Diese Zeile in die `keys`-Liste in
  `~/.config/wezterm/wezterm.lua`. Sie schickt nur die Tastenfolge, kein Enter:

  ```lua
  { key = 'v', mods = 'CTRL|ALT', action = act.SendString '\x1b[118;7u' },
  ```

  Andere Terminals: ungetestet. Strg+G geht überall.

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

- Pi: **Strg+Alt+V** in einem freien Chat, oder `/voice`.
- OMP: **Strg+Alt+V** in einem freien Chat, oder `/voice-local`.

Beide Befehle nehmen optional eine Sprache für Whisper-Modelle: `/voice de`, `/voice en` oder `/voice auto`. Parakeet
erkennt die Sprache selbst.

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
5. Den `ctrl+alt+v`-Eintrag aus `~/.claude/keybindings.json`, die WezTerm-Zeile und, falls gesetzt, den
   Whisptastic-Block in `~/.config/herdr/config.toml` entfernen.
6. In Pi `/reload`, OMP, Claude und Codex neu starten.

Schon gesendete Nachrichten bleiben im normalen Verlauf der Agenten.
