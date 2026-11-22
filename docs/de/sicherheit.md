# Sicherheit und Datenschutz

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · [Bedienung](bedienung.md) · [Modelle](modelle.md) · **Sicherheit** · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

Warum überhaupt lokal: Die Stimme ist ein biometrisches Merkmal und verrät mehr über dich als die Worte. Whisptastic
behält die Aufnahme auf deinem Rechner. Bei einem Chat-Dienst kommt nur der Text an, den du gelesen und bewusst
abgeschickt hast. Mit einem Agenten, der ein lokales Modell nutzt, bleibt auch der Text lokal.

Sicherheitslücke gefunden? Siehe [SECURITY.md](../../SECURITY.md).

## Sandboxen (bubblewrap)

**Erkennung (whisper.cpp)**

- Eigener Netzwerk-, PID- und Benutzer-Namespace, `--new-session`.
- Kein Home-Ordner, kein Wayland, kein D-Bus, kein PipeWire.
- Lesbar: nur das Programm, seine Bibliotheken und das Modell.
- Mit Grafikkarte: nur der Render-Knoten (`/dev/dri/renderD*`, nie `card*`), der Ordner der Systembibliotheken, der
  Radeon-Treiber und der passende sysfs-Zweig, alles schreibgeschützt. Shader-Cache aus. Kein beschreibbarer Pfad auf der Festplatte.

**Aufnahme (`pw-record`)**

- Kein Netzwerk, keine Geräte (`/dev/snd` fehlt). Einziger Weg nach draußen ist der lokale PipeWire-Socket.
- Lesbar: `pw-record`, bash, der Datenordner von PipeWire und der Ordner der Systembibliotheken, alles schreibgeschützt.
- `libstdbuf` aus coreutils ist schreibgeschützt eingebunden, damit `pw-record` ungepuffert schreibt.

Der Ordner der Systembibliotheken ist der des Systemladers der Distribution: `/usr/lib64` (Fedora),
`/usr/lib/x86_64-linux-gnu` (Debian, Ubuntu) oder ganz `/usr/lib` (Arch). Alles darin ist öffentliche Systemsoftware und
nur lesbar.

**Grenzen**

- Dateigrößen-Limit je Helfer (`prlimit`): Aufnahme 15 min Audio plus 4 MB, Erkennung 16 MB.
- Watchdog: Aufnahme 15:02, Erkennung 600 s.
- Stirbt Whisptastic, sterben die Helfer mit (`--die-with-parent`).

## Was wo bleibt

- **Netzwerk nur bei der Einrichtung.** `install.sh` lädt whisper.cpp von GitHub und Modelle von Hugging Face. Wie bei
  jedem Download sehen diese Anbieter deine IP-Adresse. Das Diktat selbst nutzt nie das Netzwerk.
- **Audio, Diagnose, Transkript** gibt es nur als namenlose `0600`-Dateien (`O_TMPFILE`) in `$XDG_RUNTIME_DIR`, also im
  Arbeitsspeicher (tmpfs). Wie jeder Speicher kann er im Swap landen, wenn dein System auf die Platte auslagert. Spätestens mit dem Prozessende sind sie weg. Keine Logs mit Transkripten.
- Eine Ausnahme, nur mit der Herdr-Taste: Ein fertiger Text wartet als `0600`-Datei in `$XDG_RUNTIME_DIR/whisptastic-pending/`,
  bis Claude ihn abholt. Gelöscht wird er bei der Übergabe, nach 10 Minuten beim nächsten Strg+Alt+V und spätestens,
  wenn diese Claude-Sitzung endet.
- `claude-voice` setzt `TMPDIR` auf einen privaten Ordner im selben Speicher, weil Claude dort seine Entwurfsdatei
  ablegt. Programme, die Claude startet, erben ihn. `$XDG_RUNTIME_DIR` ist klein (meist 10 % des RAM), ein Build mit
  sehr großen temporären Dateien kann ihn füllen. Für so einen Auftrag `TMPDIR=/tmp` vor den Befehl setzen.
- Whisptastic markiert sich als „not dumpable“. Andere Programme können seinen Speicher und seine Dateien nicht über
  `/proc` lesen.
- Live-Pegel und Mikrotest lesen dieselbe Aufnahme. Es gibt keinen zweiten Mikrofonzugriff.
- **Übergabe** an den Agenten über eine private Pipe als JSON `{"version":1,"text":"…"}`. Pi und OMP fügen sie mit
  `ctx.ui.setEditorText()` ein. Claude Code und Codex lesen sie aus ihrer Datei für den externen Editor. Abschicken ist
  immer deine Taste.
- `claude-editor` und `codex-editor` verwerfen Tasten, die während des Diktats ins Terminal getippt wurden (`tcflush`).
  Ein gepuffertes Enter schickt also nichts ab. Live geprüft mit codex-cli 0.165.0: währenddessen getippte Tasten kommen nicht an.
- Gerätenamen erscheinen ohne Steuer- und Bidi-Zeichen. Ein Gerätename kann also keinen Text umsortieren oder
  verstecken. Ähnlich aussehende Namen sind weiter möglich.
- Herdrs `agent.prompt` und `pane.send_text` schreiben Text **und Enter**, ohne den Sitzungszustand zu prüfen.
  Whisptastic nutzt sie nicht.
- Claude Codes eingebautes `/voice` lädt Audio hoch ([Anthropic-Doku](https://code.claude.com/docs/en/voice-dictation)).
  Whisptastic nutzt es nicht.

## Akzeptierte Restrisiken

- Über den PipeWire-Socket erreicht die Aufnahme das ganze Audiosystem. PipeWire läuft im Legacy-Zugriffsmodus, und das
  einzuschränken würde jedes Programm treffen.
- Programme desselben Benutzers liegen innerhalb der Vertrauensgrenze. Helferprozesse sind nach `exec` wieder
  „dumpable“. Ihre Audio-Dateideskriptoren wären für solche Programme über `/proc/<pid>/fd` lesbar.
- **Claude Code** braucht eine Promptdatei mit Namen. Sie liegt mit Rechten `0600` in einem privaten Ordner im
  Arbeitsspeicher und wird beim Schließen gelöscht. `claude-voice` räumt verwaiste Ordner beim nächsten Start weg, aber
  nur, wenn kein Prozess mehr ihre Sperre hält (`flock`).
- **Codex** bestimmt den Ort seiner Entwurfsdatei selbst: `~/.codex/editor/.tmpXXXXXX.md`, Ordner 0700, Datei 0600,
  **auf der Festplatte**. Sie enthält deinen bisherigen Entwurf, solange Whisptastic offen ist, und den diktierten Text
  für den Moment zwischen Whisptastics Schreiben und Codex' Einlesen. Danach löscht Codex die Datei. Stürzt Codex ab,
  kann sie liegen bleiben. Auf Copy-on-Write- oder Journaling-Dateisystemen können gelöschte Daten auf der Platte
  bleiben, bis sie überschrieben werden. Wenn dir das wichtig ist: Festplattenverschlüsselung. Audio landet nie dort,
  nur der Text.
- Grafikzugriff vergrößert die Angriffsfläche um den amdgpu-Kerneltreiber. Kernel und Mesa aktuell halten.
- Ohne Agent: Text in der Vorschau markieren setzt die Wayland-Primärauswahl. Ob Klipper sie speichert, ist nicht
  geprüft. Der Kopieren-Knopf setzt Klippers Passwort-Hinweis und leert die Zwischenablage nach 45 s.
- Die App prüft bei jedem Start die Größe eines Modells. Die SHA256 prüft nur `install.sh` (400 MB bei jedem Diktat zu
  hashen wäre langsam). Wer in `~/.local/src/whisper.cpp/models/` schreiben kann, könnte eine gleich große Datei
  unterschieben. Der Ordner gehört nur deinem Benutzer.
