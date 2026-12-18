# Einrichtung

[README](../../README.de.md) · **Einrichtung** · [Bedienung](bedienung.md) · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

## Pakete

`./install.sh --check` zeigt den passenden Befehl für deine Distribution. Dieselben Listen hier:

**Fedora**

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake make gcc-c++ libnotify
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # AMD-Grafik, optional
```

**Debian, Ubuntu**

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 bubblewrap pipewire-bin util-linux curl git cmake make g++ libnotify-bin
sudo apt install libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0  # schwebende Ebene, ab Debian 13, nicht in Ubuntu 24.04
sudo apt install libvulkan-dev glslc spirv-headers mesa-vulkan-drivers  # AMD-Grafik, optional
```

**Arch Linux**

```sh
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell bubblewrap pipewire pipewire-audio util-linux curl git cmake make gcc libnotify
sudo pacman -S --needed vulkan-headers vulkan-icd-loader shaderc spirv-headers vulkan-radeon  # AMD-Grafik, optional
```

Nur für die Integrationstests: `espeak-ng` und `ffmpeg`.

Andere Distributionen sind ungetestet. `install.sh` prüft Befehle und Dateien statt Paketnamen, daher können
entsprechende Bibliotheken dort funktionieren.

**Plattform und Desktop:** Whisptastic braucht x86-64-Linux mit einer Wayland-Sitzung und PipeWire. Es gibt keine
allgemeine GPU- oder X11-Zusage (optionale GPU-Beschleunigung wird nur für AMD Mesa RADV Vulkan gebaut). Unter KDE
Plasma schwebt es über dem Chat (`gtk4-layer-shell`, getestet). Andere Desktops mit Layer-Shell-Unterstützung wie Sway
oder Hyprland sind ungetestet. Sonst, zum Beispiel unter GNOME, öffnet es ein normales Fenster.

**Datenschutz:** Whisptastic nimmt lokal auf und sendet den Entwurf nicht ab. Das Zielprogramm kann ihn speichern oder
verarbeiten. Details dazu, was im Speicher bleibt, was auf Platte landet und was die Zielprogramme behalten, stehen in
[Sicherheit und Datenschutz](sicherheit.md).

## install.sh

Voraussetzungen für die Erstinstallation: `git`, System-Python (`/usr/bin/python3`), C++-Build-Werkzeuge,
Internetzugang für den Erstbezug, der Kompilier-Schritt für `whisper.cpp` **v1.9.5** und ca. **416 MB** für das
Standardmodell (`parakeet-compact`).

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check               # nur prüfen, ändert nichts (unterscheidet Erstinstallation von unvollständig/defekt; Exit-Code 1 bis fertig)
./install.sh                       # installieren oder reparieren, darf beliebig oft laufen (Exit != 0 bei Konflikten oder rotem Selbsttest)
./install.sh --list-models         # Modellkatalog und was installiert ist
./install.sh --model whisper-turbo # weiteres Katalogmodell laden
```

Was es macht:

1. Prüft die Pflichtpakete und diagnostiziert Wayland, PipeWire, Bubblewrap-Benutzer-Namespaces sowie ob `~/.local/bin`
   im `PATH` liegt (zeigt sonst den absoluten Starter-Pfad). Optionale Pakete erscheinen als `info`.
2. Prüft vor dem Kopieren alle Zielpfade und Dateikonflikte. Symlinks und fremde Dateien, deren Herkunft nicht als
   Whisptastic-eigen belegt ist (über `~/.local/share/whisptastic/.install-manifest.sha256` oder bekannte ausgelieferte
   Versionen), werden nie gelöscht oder überschrieben.
3. Klont whisper.cpp **v1.9.5** in Whisptastics eigenes versioniertes Engine-Verzeichnis
   (`~/.local/share/whisptastic/engine/whisper.cpp-v1.9.5-d1be6fde11ac`), prüft Commit und sauberen Arbeitsbaum, baut
   CPU (`build/`) und optional AMD-Vulkan (`build-vulkan/`), speichert Binär-Prüfsummen und schaltet
   `~/.local/share/whisptastic/engine/current` erst nach erfolgreichem Build um. `~/.local/src/whisper.cpp` wird nie
   verändert oder gelöscht.
4. Lädt das Standardmodell in einen leeren Ordner unter `~/.local/share/whisptastic/models/`, prüft genaue Größe und
   SHA256 gegen `models.json` und verschiebt es erst dann schreibgeschützt an seinen Platz (eine bereits vorhandene
   SHA256-geprüfte Kopie unter `~/.local/src/whisper.cpp/models/` wird unverändert übernommen). Eine falsche Prüfsumme
   bricht ab.
5. Kopiert das Programm nach `~/.local/share/whisptastic/` (abweichende Dateien einer älteren Installation ohne Manifest
   werden vorher nach `~/.local/share/whisptastic/.bak.<Zeitstempel>/` gesichert).
6. Legt `whisptastic`, `whisptastic-agent`, `codex-voice`, `opencode-voice`, `aider-voice`, `agy-voice` und `pi-voice` in
   `~/.local/bin/` ab, dazu Icon und Menüeintrag, und entfernt alte VOX-/`herdr-voice`-Dateien nur, wenn sie
   nachweislich von Whisptastic stammen.
7. Schreibt die Pi- und OMP-Erweiterung, wenn `~/.pi/agent` oder `~/.omp/agent` schon existiert. Wenn du Pi oder OMP
   erst später installierst oder startest, `./install.sh` danach erneut ausführen, dann in Pi `/reload` bzw. OMP neu
   starten.
8. Lässt die Unit-Tests als Selbsttest laufen und beendet bei Fehlern mit Exit-Code ungleich 0, Diagnose und
   Wiederholbefehl.

Ohne Coding-Tool: `whisptastic` (oder `~/.local/bin/whisptastic`, falls `~/.local/bin` nicht im `PATH` steht) bzw.
**Whisptastic** im Anwendungsmenü starten, diktieren und auf **Kopieren** klicken.

Die Konfiguration deines Agenten oder Terminals ändert es nie. Einzige Ausnahme: Es entfernt die Herdr-Tastenbelegung, die
Versionen vor 1.10.0 eingetragen haben, mit Sicherung neben der Konfiguration. Optionale Extras zeigt es als `info`, sie
lassen die Installation nie scheitern.

Modelle nicht von einem anderen Rechner kopieren. `install.sh` lädt und prüft sie selbst. Details zu Sandboxen und
Speicherorten stehen in [Sicherheit](sicherheit.md).

## Je Agent

### Claude Code

Der Starter hieß früher `claude-voice`. `install.sh` entfernt ein altes `claude-voice` aus `~/.local/bin`, wenn es
Whisptastics eigene Datei ist (Install-Manifest oder bekannte Prüfsumme). Eine von dir geänderte Datei bleibt mit einem
Hinweis liegen. Sitzungen, die noch mit `claude-voice` gestartet wurden, laufen bis zum Neustart weiter: Ein altes
`claude-editor` in `~/.local/share/whisptastic/` wird zur Weiterleitung auf `agent-editor`, wenn es Whisptastics eigenes
ist. Ein von dir geändertes bleibt unverändert mit einem Hinweis liegen.

Claude mit `whisptastic-agent claude` statt `claude` starten. Alle Argumente gehen durch (`whisptastic-agent claude --resume`). Dann im
Eingabefeld das Standardkürzel **Strg+Alt+V** drücken (oder **Meta+Leertaste**, wo unterstützt; mit
`whisptastic --key-test` prüfen, siehe [Diktiertaste](#diktiertaste)). Das Gespräch bleibt beim Diktieren sichtbar, im
klassischen und im Vollbildmodus (`"tui"`), auch in tmux, zellij, screen oder Herdr.

So funktioniert es: `whisptastic-agent claude` startet Claude hinter einem kleinen Terminal-Relay (`relay.py`). Jede Taste und jede
Ausgabe geht unverändert durch, nur die Diktiertasten werden herausgenommen. Ist der Text fertig, drückt das Relay Strg+G, Claudes
eigene Taste für den externen Editor, und Whisptastics Editor (`$VISUAL`) hängt den Text an deinen Entwurf an. Es tippt
nie Text und drückt nie Enter.

**Strg+G** behält seine normale Bedeutung: Es öffnet den Editor, der vorher in `$VISUAL` oder `$EDITOR` stand (`nano`,
wenn keiner gesetzt war). Strg+Z, Größenänderung und der Exit-Status funktionieren wie ohne Relay.

### Codex

Codex mit `codex-voice` statt `codex` starten. Alle Argumente gehen durch. Im Eingabefeld **Meta+Leertaste** oder
**Strg+Alt+V** drücken. Es
funktioniert wie bei Claude Code (Relay, Strg+G bleibt Codex' normale Editor-Taste). Getestet mit codex-cli 0.165.0.
Codex legt seine Entwurfsdatei in `~/.codex/editor/` auf der Festplatte ab, siehe [sicherheit.md](sicherheit.md).

### OpenCode

OpenCode mit `opencode-voice` statt `opencode` starten. Alle Argumente gehen durch. Im Eingabefeld **Meta+Leertaste**
oder **Strg+Alt+V** drücken. Getestet mit OpenCode 2.4.0.

Nur für diese Sitzung ergänzt `opencode-voice` eine Taste für OpenCodes externen Editor, **Strg+Alt+G**, neben deiner
(Standard Strg+X E). Es übergibt sie in `OPENCODE_CLI_CONFIG_CONTENT`, deine Konfigurationsdateien bleiben unverändert.
Das Relay drückt Strg+Alt+G, deine eigene Taste öffnet weiter den Editor aus `$VISUAL` oder `$EDITOR`.

OpenCode läuft mit einem privaten Server (`--standalone`), der mit der Sitzung endet. Sein Hintergrunddienst würde die
Sitzung überdauern und den privaten Ordner und das Relay der Sitzung behalten. Wer sich selbst mit einem Server verbinden
will, gibt `--server URL` an.

Solange ein Dialog offen ist (Befehlsliste, Rechte-Abfrage, Modellwahl), ignoriert OpenCode die Editor-Taste. Du bekommst
eine Meldung, der Text wartet, und die nächste Diktiertaste bietet ihn erneut an, statt eine neue Aufnahme zu starten.

### Aider

Aider mit `aider-voice` statt `aider` starten. Alle Argumente gehen durch (`aider-voice --model <modell>`).
Im Eingabefeld **Strg+Alt+V** drücken. Getestet mit aider 0.86.2.

Das Relay drückt **Strg+X Strg+E**, Aiders eigene Taste für den externen Editor. Dieselbe Taste öffnet, von dir gedrückt,
den Editor aus `$VISUAL` oder `$EDITOR`. Solange Aider antwortet, einen Befehl ausführt (`/run`, `/test`, ein Lint) oder
eine Ja/Nein-Frage stellt, wartet der Text und kommt in den Entwurf, sobald Aider wieder seine Eingabezeile zeigt.
Nach 10 Minuten hört das Warten auf, die nächste Diktiertaste bietet den Text erneut an.

Aider schaltet das Kitty-Tastaturprotokoll nicht ein. Meta+Leertaste kommt dort nur in Terminals an, die die Taste ohne
das Protokoll melden (Konsole). Mit `whisptastic --key-test` prüfen; `Strg+Alt+V` ist das Standardkürzel (`xterm`
braucht `metaSendsEscape: true`).

### Antigravity CLI

Antigravity CLI mit `agy-voice` statt `agy` starten. Alle Argumente gehen durch. Die Übergabe über den externen Editor ist noch nicht live getestet. Im Eingabefeld **Meta+Leertaste**
oder **Strg+Alt+V** drücken. Das Relay drückt **Strg+G**, Antigravitys eigene Taste für den externen Editor
(`$VISUAL`), und `draft-editor` hängt das Diktat an die Entwurfsdatei im privaten `$TMPDIR` der Sitzung an. Strg+G
von dir gedrückt öffnet weiter deinen normalen Editor.

OpenCode, Aider, Antigravity CLI und Pi (über `pi-voice`) schreiben ihren Entwurf nach `$TMPDIR`. `opencode-voice`,
`aider-voice`, `agy-voice` und `pi-voice` setzen das auf einen privaten Ordner im Arbeitsspeicher (`$XDG_RUNTIME_DIR`,
0700), der am Ende der Sitzung gelöscht wird. Programme, die der Agent startet, nutzen ihn ebenfalls.

### Lokale Modelle

Whisptastic schreibt nur den Entwurf. Welches Modell antwortet, stellst du im Agenten ein. OpenCode und Aider können
auch mit einem Modell auf deinem eigenen Rechner arbeiten, zum Beispiel über [Ollama](https://ollama.com), dann bleibt
auch der Text lokal. Wie das geht, steht in der Doku des Agenten ([OpenCode](https://opencode.ai/docs/models/),
[Aider](https://aider.chat/docs/llms/ollama.html)). Whisptastic testet lokale Modelle nicht regelmäßig: Sie brauchen
starke Hardware, und Tempo und Qualität hängen davon ab. Prüf im Agenten vor dem Abschicken, welches Modell aktiv ist,
ein Cloud-Modell schickt deinen Text nach draußen. Die Agenten selbst gehen unter Umständen trotzdem ins Netz, zum
Beispiel für Update-Prüfungen.

### Pi und OMP

`install.sh` schreibt `~/.pi/agent/extensions/whisptastic.ts` und `~/.omp/agent/extensions/whisptastic.ts`, wenn
`~/.pi/agent` oder `~/.omp/agent` schon existiert. Wenn du Pi oder OMP erst danach zum ersten Mal startest,
`./install.sh` erneut ausführen. Danach in Pi `/reload` tippen oder OMP neu starten.

- Pi: `/voice` in einem freien Chat, oder eine der Diktiertasten. Wenn Pi ohne Erweiterung läuft (zum Beispiel mit
  `--no-extensions`), starte es mit `pi-voice` statt `pi`: Das Terminal-Relay übergibt Diktate dann über Pis eigenen
  externen Editor (**Strg+G**, getestet mit Pi 1.8.0).
- OMP: `/voice-local` in einem freien Chat, oder eine der Diktiertasten.

Nach dem Diktat schließt das Whisptastic-Fenster sofort; die Erweiterung prüft dann, ob Sitzung und Eingabefeld
unverändert sind (andernfalls bricht sie ab), fügt den Entwurf ohne Abschicken ein und zeigt eine Bestätigung im Chat.

Pi und OMP lesen die Tasten beim Start: Nach einer Tastenänderung in den Einstellungen Pi mit `/reload` neu laden und OMP
neu starten. Meta+Leertaste sehen sie nur in Terminals mit Kitty-Tastaturprotokoll (Konsole hat es, getestet mit Pi
1.6.0. WezTerm braucht `config.enable_kitty_keyboard = true` in `wezterm.lua`).

Beide Befehle nehmen optional eine Sprache für Whisper-Modelle: `/voice de`, `/voice en` oder `/voice auto`. Ohne Angabe
erkennt Whisper die Sprache selbst, überall (die Terminal-Agenten, die Taste und das eigene Fenster). Parakeet erkennt sie
immer selbst.

### Ohne Agent

Anwendungsmenü › **Whisptastic**, oder `whisptastic` im Terminal. Der Text erscheint in einer Vorschau. Der
Kopieren-Knopf legt ihn in die Zwischenablage.

## Diktiertaste

Zwei Tasten öffnen Whisptastic:

- **Strg+Alt+V** (Standardkürzel, mit `whisptastic --key-test` prüfen). Sie hat keine Standardbedeutung in GNOME, KDE
  Plasma (Klipper nutzt Meta+V), Xfce, Cinnamon, den üblichen Terminals oder in tmux, screen und zellij und geht auch über
  SSH (`xterm` braucht `metaSendsEscape: true`).
- **Meta+Leertaste** (die Windows-Taste) als Zusatztaste, eine Hand reicht. Ändern unter Einstellungen › Diktiertaste:
  klicken und neue Taste drücken, Rücktaste für keine. Agenten, die mit einem `*-voice`-Starter laufen, nutzen eine neue Taste sofort.

Die Zusatztaste kommt nur beim Agenten an, wenn der Desktop sie nicht belegt und das Terminal sie meldet. Die
Einstellungen warnen, wenn der Desktop eine Taste schon nutzt (GNOME wechselt mit Super+Leertaste die Eingabequelle,
KDE öffnet mit Alt+Leertaste KRunner). Konsole meldet Meta+Leertaste als `C-x @ s` und Leertaste, Terminals mit
Kitty-Tastaturprotokoll als `CSI 32;9u`, sobald der Agent das Protokoll einschaltet. Das Relay versteht beides.
xterm schickt Strg+Alt+V nur mit `metaSendsEscape: true`.

**Eigenes Terminal prüfen:** `whisptastic --key-test` in dem Terminal starten, in dem du diktierst, und die Taste
drücken. Er sagt, ob sie als eigene Taste ankommt, und wenn nicht, welche Schicht sie aufhält und was dort hilft.
Die `*-voice`-Starter schicken außerdem einmal pro Terminal eine Desktop-Meldung, wenn das Terminal dem
Agenten ohne Kitty-Tastaturprotokoll antwortet. In Multiplexern, die selbst antworten (Herdr, zellij), und in Konsole
mit im Profil abgeschaltetem Protokoll sieht diese Meldung das Terminal darum herum nicht, der Tastentest schon.

| Meta+Leertaste | Terminals und Multiplexer |
| --- | --- |
| getestet | Konsole 26.08, WezTerm mit `config.enable_kitty_keyboard = true`, Herdr 0.9.5 in beiden |
| geht laut Hersteller (ungeprüft) | kitty ab 0.20, foot ab 1.10.3, Ghostty, Alacritty ab 0.13, Rio, Contour, VS Code ab 1.109 mit `terminal.integrated.enableKittyKeyboardProtocol`, zellij ab 0.41, wenn das Terminal darum herum die Taste meldet |
| geht nicht | VTE-Terminals (GNOME Terminal, Ptyxis, GNOME Console, Tilix, Terminator, Xfce-Terminal, MATE Terminal, LXTerminal), xterm, urxvt, st, Tabby, Konsole vor 26.08, tmux (aus Meta wird Alt), GNU screen |

Desktops, die Meta+Leertaste von sich aus belegen: GNOME (Ubuntu, Fedora), Cinnamon, Budgie, Pantheon und COSMIC wechseln
das Tastaturlayout, sway schaltet den Fokusmodus um. KDE Plasma, Xfce, MATE und Hyprland lassen sie frei. Nutze das
Standardkürzel `Strg+Alt+V` (mit `whisptastic --key-test` prüfen; `xterm` braucht `metaSendsEscape: true`).

Tasten, die das Terminal selbst braucht, werden abgelehnt: Tasten ohne Strg, Alt oder Meta, Strg+C, Strg+D, Strg+Z, Strg+X,
Strg+S, Strg+Q, Strg+G sowie Strg+I, Strg+J, Strg+M, Strg+H (dieselben Bytes wie Tab, Enter und Rücktaste). Dazu Tasten,
die alte Terminals als eine davon schicken: Strg+Shift mit diesen Buchstaben (Strg+Shift+D kommt als Strg+D an), Strg+Alt
mit ihnen (über SSH dieselben Bytes wie Esc und dann die Taste) und Strg+Alt+I, J, M, H (Alt+Tab, Alt+Enter, Alt+Rücktaste).

## Wörterbuch

Einstellungen › Wörterbuch › Bearbeiten, oder die Datei `~/.config/whisptastic/dictionary.txt` in einem beliebigen
Editor. Ein Eintrag pro Zeile:

```text
# Kommentare beginnen mit #
Codex
Codecs -> Codex
open ai -> OpenAI
Klammeraffe -> @
```

- Ein Wort allein ist ein Schreibhinweis für Whisper-Modelle. Parakeet kennt keine Hinweise, es nutzt nur Ersetzungen.
- `Gehört -> Wort` ersetzt nach der Erkennung, was gehört wurde, bei jedem Modell. Nur ganze Wörter, Groß- und
  Kleinschreibung egal, längere Wendungen zuerst, und ein Ergebnis wird nie noch einmal ersetzt.
- Gesprochene Zeichen sind eingebaut, wie beim Diktat in macOS und Dragon: „Schrägstrich“, „slash“ oder „forward
  slash“ schreiben `/`, „umgekehrter Schrägstrich“ oder „backslash“ schreiben `\`, „Prozentzeichen“ oder „percent
  sign“ schreiben `%`. „Prozent“ allein bleibt ein Wort. Einstellungen › Gesprochene Zeichen schaltet sie ab; ein
  eigener Eintrag für dieselben Wörter geht vor.
- Die geschriebene Seite darf sich nur in der Groß- und Kleinschreibung unterscheiden (`opencode -> OpenCode`) oder
  nur aus Zeichen bestehen (`Klammeraffe -> @`). Ein Schrägstrich verbindet die Wörter daneben wie in einem Pfad:
  „src Schrägstrich main“ wird `src/main`. Andere Zeichen behalten ihre Leerzeichen, ebenso ein Schrägstrich neben
  einem Komma oder anderem Satzzeichen. Text, der mit `/`, `!` oder `#` anfängt, bekommt weiter `Diktat: ` davor,
  siehe [Bedienung](bedienung.md). Ein Wort allein braucht einen Buchstaben oder eine Ziffer.
- Höchstens 500 Einträge, 100 Zeichen je Seite, 64 KiB. Zeilen, die nicht passen, werden ignoriert und in den
  Einstellungen angezeigt.
- Der Hinweis wird auf 500 Zeichen gekürzt, mehr beachtet Whisper nicht. Eine fast stille Aufnahme bekommt keinen
  Hinweis, damit Whisper nicht die Wortliste statt deiner Worte schreibt.

## Update

```sh
cd whisptastic
git pull
./install.sh
```

Danach in Pi `/reload`, OMP und die mit einem `*-voice`-Starter gestarteten Agenten neu starten.

**Von einer Version vor 1.10.0**: Das Diktat in Claude und Codex liegt jetzt auf Meta+Leertaste und Strg+Alt+V statt Strg+G. Laufende
Sitzungen neu mit `whisptastic-agent claude` oder `codex-voice` starten. `install.sh` entfernt die Herdr-Tastenbelegung älterer
Versionen (Sicherung neben der Konfiguration), sie wird nicht mehr gebraucht. Der Eintrag
`"ctrl+alt+v": "chat:externalEditor"` in `~/.claude/keybindings.json` aus älteren Anleitungen kann ebenfalls weg.

**Von einer Version vor 1.7.0** (installiert unter dem alten Namen `herdr-voice`): `install.sh` verschiebt
`~/.config/herdr-voice/` nach `~/.config/whisptastic/`, entfernt den alten Starter und die alten Pi/OMP-Erweiterungen. Starter und Erweiterungen werden nur entfernt, wenn ihr
Inhalt zeigt, dass sie von Whisptastic sind. Im alten Programmordner werden Dateien nur entfernt oder der alte Editor
ersetzt, wenn Pfad und Inhalt zu einer bekannten Version vor 1.7 passen. Geänderte und unbekannte Dateien, Links und
Caches bleiben zur eigenen Prüfung erhalten. Ein Git-Checkout wird nicht bereinigt.

## Deinstallieren

Nur eindeutig eigene Whisptastic-Dateien entfernen (die genaue Liste der auf diesem Rechner installierten Dateien steht
in `~/.local/share/whisptastic/.install-manifest.sha256`):

1. Whisptastic schließen.
2. `~/.local/share/whisptastic/` (enthält das Programm, die eigene whisper.cpp-Engine unter `engine/` und die Modelle
   unter `models/`), `~/.config/whisptastic/` und `~/.local/state/whisptastic/` löschen.
3. Die eigenen installierten Starter und Einträge löschen: `~/.local/bin/whisptastic`, `~/.local/bin/whisptastic-agent`,
   `~/.local/bin/codex-voice`, `~/.local/bin/opencode-voice`, `~/.local/bin/aider-voice`, `~/.local/bin/agy-voice`, `~/.local/bin/pi-voice`,
   `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`,
   `~/.pi/agent/extensions/whisptastic.ts`, `~/.omp/agent/extensions/whisptastic.ts`.
4. Falls früher eine ältere Version mit `~/.local/src/whisper.cpp/` genutzt wurde: vor dem Löschen prüfen, dass kein
   anderes Programm und keine eigenen Dateien oder Modelle darin liegen.
5. Falls für eine ältere Version eingetragen: den `ctrl+alt+v`-Eintrag in `~/.claude/keybindings.json` entfernen.
6. In Pi `/reload`, OMP und die mit einem `*-voice`-Starter gestarteten Agenten neu starten.

Schon gesendete Nachrichten bleiben im normalen Verlauf der Agenten.
