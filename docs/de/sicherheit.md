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
- Eine Ausnahme bei Claude Code und Codex: Zwischen Diktatende und Editor-Aufruf des Agenten wartet der fertige Text als
  `0600`-Datei in `$XDG_RUNTIME_DIR/whisptastic-pending/` (Ordner 0700, atomar geschrieben). Der Editor nimmt ihn nur
  an, solange das Relay ihn übergibt, höchstens 8 s nach dem eigenen Strg+G des Relays. Danach öffnet dein eigenes Strg+G
  deinen normalen Editor, und nur die nächste Diktiertaste bietet den Text erneut an, bis zu 10 Minuten lang. Gelöscht
  wird er bei der Übergabe und wenn das Relay endet, ein älterer beim nächsten Diktatstart oder beim Start eines Relays.
- **Relay.** `claude-voice` und `codex-voice` starten den Agenten auf einem privaten Pseudo-Terminal. Das Relay sieht
  jede Taste, die du dort tippst, wie jedes Terminal und jeder Multiplexer. Es speichert nichts Getipptes, schreibt nichts davon
  auf die Platte und reagiert nur auf die Diktiertasten (Strg+Alt+V und die Zusatztaste aus den Einstellungen). Die einzige Taste, die es dem Agenten je schickt, ist Strg+G, und nur nach
  einem fertigen Diktat. Solange dein eigener Editor aus Strg+G offen ist, hält er eine Sperre
  (`whisptastic-pending/relay-<id>.editor`), und das Relay wartet mit seinem Strg+G, bis dieser Editor zu ist. So landet
  die Taste nie in nano oder vim. Eine Einfüge-Startmarke zählt nur, solange der Agent Bracketed Paste eingeschaltet hat,
  eingefügter Text kann den Tastenfilter also nicht abschalten. Eine Grenze bleibt: Über SSH oder in tmux kann Esc mit
  sofort folgendem Strg+V dieselben Bytes ergeben wie Strg+Alt+V und Whisptastic öffnen.
- **Tastenhinweis** (`~/.local/state/whisptastic/key-notice`, `0600`, Ordner 0700, folgt keinem symbolischen Link): eine
  Zeile pro Terminalart, die den Hinweis schon bekam, dass sie die Zusatztaste nicht senden kann, höchstens 64 Zeilen.
  Darin stehen Terminalnamen wie `vte+tmux`, nichts Getipptes. `whisptastic --key-test` zeigt vom Angekommenen nur
  druckbare Zeichen, Escape-Sequenzen erreichen deinen Bildschirm nie.
- `claude-voice` setzt `TMPDIR` auf einen privaten Ordner im selben Speicher, weil Claude dort seine Entwurfsdatei
  ablegt. Programme, die Claude startet, erben ihn. `$XDG_RUNTIME_DIR` ist klein (meist 10 % des RAM), ein Build mit
  sehr großen temporären Dateien kann ihn füllen. Für so einen Auftrag `TMPDIR=/tmp` vor den Befehl setzen.
- **Wörterbuch** (`~/.config/whisptastic/dictionary.txt`, `0600`, atomar geschrieben). Gelesen wird nur eine normale
  Datei bis 64 KiB, ohne symbolischen Links zu folgen, und Zeilen mit Steuer- oder unsichtbaren Formatzeichen werden
  ignoriert. Ersetzungen laufen vor der Prüfung, die ein führendes `/`, `!` oder `#` zu reinem Diktattext macht, ein
  Eintrag kann den Agenten also nie einen Befehl ausführen lassen. Der Whisper-Hinweis geht als ein Programmargument in
  die Erkennungs-Sandbox, ohne Shell. Während Whisper läuft, können andere Nutzer desselben Rechners dieses Argument in
  der Prozessliste sehen (`/proc/<pid>/cmdline`), wie bei jedem Programmargument. Keine Geheimnisse ins Wörterbuch.
- **Desktop-Prüfung** in den Einstellungen: Um vor einer belegten Taste zu warnen, fragt Whisptastic KDE (`gdbus`,
  kglobalaccel) oder GNOME (`gsettings`), welches Kürzel sie nutzt. Nur lesend, höchstens 2 s, nichts wird geändert.
- Whisptastic markiert sich als „not dumpable“. Andere Programme können seinen Speicher und seine Dateien nicht über
  `/proc` lesen.
- Live-Pegel und Mikrotest lesen dieselbe Aufnahme. Es gibt keinen zweiten Mikrofonzugriff.
- **Übergabe** an den Agenten über eine private Pipe als JSON `{"version":1,"text":"…"}`. Pi und OMP fügen sie mit
  `ctx.ui.setEditorText()` ein. Claude Code und Codex lesen sie aus ihrer Datei für den externen Editor. Abschicken ist
  immer deine Taste.
- Solange Whisptastic offen ist und bis der Text übergeben ist, entfernt das Relay Enter aus dem, was du ins Terminal
  tippst (außerhalb von Einfügungen). Der Agent kann seinen Entwurf so nicht versehentlich abschicken. Andere Tasten
  kommen wie gewohnt an. `claude-editor` und `codex-editor` verwerfen zusätzlich Tasten, die während der Übergabe selbst
  ankommen (`tcflush`).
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
  **auf der Festplatte**. Sie enthält deinen bisherigen Entwurf und den diktierten Text nur für den Moment der Übergabe,
  oder solange dein eigener Editor nach deinem eigenen Strg+G offen ist. Danach löscht Codex die Datei. Stürzt Codex ab, kann
  sie liegen bleiben. Auf Copy-on-Write- oder Journaling-Dateisystemen können gelöschte Daten auf der Platte
  bleiben, bis sie überschrieben werden. Wenn dir das wichtig ist: Festplattenverschlüsselung. Audio landet nie dort,
  nur der Text.
- Grafikzugriff vergrößert die Angriffsfläche um den amdgpu-Kerneltreiber. Kernel und Mesa aktuell halten.
- Ohne Agent: Text in der Vorschau markieren setzt die Wayland-Primärauswahl. Ob Klipper sie speichert, ist nicht
  geprüft. Der Kopieren-Knopf setzt Klippers Passwort-Hinweis und leert die Zwischenablage nach 45 s.
- Die App prüft bei jedem Start die Größe eines Modells. Die SHA256 prüft nur `install.sh` (400 MB bei jedem Diktat zu
  hashen wäre langsam). Wer in `~/.local/src/whisper.cpp/models/` schreiben kann, könnte eine gleich große Datei
  unterschieben. Der Ordner gehört nur deinem Benutzer.
