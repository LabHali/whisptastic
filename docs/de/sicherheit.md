# Sicherheit und Datenschutz

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · [Bedienung](bedienung.md) · [Modelle](modelle.md) · **Sicherheit** · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

Warum überhaupt lokal: Die Stimme ist ein biometrisches Merkmal und verrät mehr über dich als die Worte. Whisptastic
nimmt lokal auf und sendet den Entwurf nicht ab. Das Zielprogramm kann ihn speichern oder verarbeiten. Mit einem Agenten,
der ein lokales Modell nutzt, bleibt auch der Text lokal.

Sicherheitslücke gefunden? Siehe [SECURITY.md](../../SECURITY.md).

## Sandboxen (bubblewrap)

**Erkennung (whisper.cpp)**

- Eigener Netzwerk-, PID- und Benutzer-Namespace, `--new-session`.
- Kein Home-Ordner, kein Wayland, kein D-Bus, kein PipeWire.
- Lesbar: nur das Programm, seine Bibliotheken und das Modell. Whisper bekommt dazu bash und cat, die sein Ergebnis
  herauskopieren.
- Die Aufnahme kommt schreibgeschützt an: Die Engine kann den Ton, den ein zweiter Versuch auf dem Prozessor erneut
  erkennt, nicht verändern.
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
- `/dev` und jedes tmpfs in einer Sandbox sind schreibgeschützt oder größenbegrenzt, ein Helfer kann darüber nicht den
  gemeinsamen Speicher füllen. Sein eigener Arbeitsspeicher (auch namenlose Dateien im Speicher) zählt zu seinem
  Prozess und endet mit ihm, spätestens beim Watchdog.

## Was wo bleibt

- **Netzwerk nur bei der Einrichtung.** `install.sh` lädt whisper.cpp von GitHub und Modelle von Hugging Face. Wie bei
  jedem Download sehen diese Anbieter deine IP-Adresse. Das Diktat selbst nutzt nie das Netzwerk.
- **Audio, Diagnose, Transkript** gibt es nur als namenlose `0600`-Dateien (`O_TMPFILE`) in `$XDG_RUNTIME_DIR`, also im
  Arbeitsspeicher (tmpfs). Wie jeder Speicher kann er im Swap landen, wenn dein System auf die Platte auslagert. Spätestens mit dem Prozessende sind sie weg. Keine Logs mit Transkripten. Aider führt im Projektordner einen eigenen
  Eingabe- und Chatverlauf (`.aider.input.history`, `.aider.chat.history.md`), diktierter Text eingeschlossen, wie
  getippter. Aiders `--input-history-file` und `--chat-history-file` legen fest, wo sie landen.
- Eine Ausnahme bei den Terminal-Agenten (Claude Code, Codex, OpenCode, Aider): Zwischen Diktatende und Editor-Aufruf
  des Agenten wartet der fertige Text als `0600`-Datei in `$XDG_RUNTIME_DIR/whisptastic-pending/` (Ordner 0700, atomar
  geschrieben). Der Editor nimmt ihn nur an, solange das Relay ihn übergibt, höchstens 8 s nach der eigenen Editor-Taste
  des Relays (Strg+G, in OpenCode Strg+Alt+G, in Aider Strg+X Strg+E). Danach öffnet deine eigene Editor-Taste deinen
  normalen Editor, und nur die nächste Diktiertaste bietet den Text erneut an, bis zu 10 Minuten lang. Gelöscht
  wird er bei der Übergabe und wenn das Relay endet, ein älterer beim nächsten Diktatstart oder beim Start eines Relays.
- **Letztes Diktat erneut.** Neben dieser Datei hält das Relay den zuletzt fertigen Text im eigenen Prozessspeicher, damit
  das Fenster ihn noch einmal anbieten kann (Taste R). Whisptastic schreibt ihn nie (keine Datei, kein Log, keine
  Benachrichtigung, auch nicht in einer Zustandszeile ans Fenster), reicht ihn nur wie ein neues Diktat an den Agenten
  weiter und verwirft ihn, wenn das Relay endet. Wie jeder Prozessspeicher kann er im Swap landen, wenn dein System
  auslagert. Das Fenster erfährt nur, dass ein Text da ist, nicht was darin steht.
- **Relay.** Die `*-voice`-Starter starten den Agenten auf einem privaten Pseudo-Terminal. Das Relay sieht
  jede Taste, die du dort tippst, wie jedes Terminal und jeder Multiplexer. Es speichert nichts Getipptes, schreibt nichts davon
  auf die Platte und reagiert nur auf die Diktiertasten (Strg+Alt+V und die Zusatztaste aus den Einstellungen). Die einzige Taste, die es selbst erzeugt, ist die Editor-Taste des Agenten, und
  nur nach einem fertigen Diktat. Solange dein eigener Editor aus dieser Taste offen ist, hält er eine Sperre
  (`whisptastic-pending/relay-<id>.editor`), und das Relay wartet mit seiner Taste, bis dieser Editor zu ist. So landet
  die Taste nie in nano oder vim. Bei Aider wartet es außerdem, solange Aider antwortet (sein Terminal ist im
  Zeilenmodus), ein Programm ausführt (`/run`, `/test`, ein Lint) oder eine Ja/Nein-Frage stellt (die zuletzt
  ausgegebene Zeile enthält `(Y)es/(N)o`). So landet die Taste nie in diesem Programm oder in der Antwort. Der Editor
  füllt nur eine Datei, deren Name zum Entwurf des Agenten passt (`<13 Ziffern>.md` bei OpenCode, `tmpXXXXXXXX.md` bei
  Aider), im privaten Ordner der Sitzung. Jede andere Datei öffnet er unverändert in deinem normalen Editor. Eine Einfüge-Startmarke zählt nur, solange der Agent Bracketed Paste eingeschaltet hat,
  eingefügter Text kann den Tastenfilter also nicht abschalten. Eine Grenze bleibt: Über SSH oder in tmux kann Esc mit
  sofort folgendem Strg+V dieselben Bytes ergeben wie Strg+Alt+V und Whisptastic öffnen.
- **Tastenhinweis** (`~/.local/state/whisptastic/key-notice`, `0600`, Ordner 0700, folgt keinem symbolischen Link): eine
  Zeile pro Terminalart, die den Hinweis schon bekam, dass sie die Zusatztaste nicht senden kann, höchstens 64 Zeilen.
  Darin stehen Terminalnamen wie `vte+tmux`, nichts Getipptes. `whisptastic --key-test` zeigt vom Angekommenen nur
  druckbare Zeichen, Escape-Sequenzen erreichen deinen Bildschirm nie.
- `whisptastic-agent claude`, `opencode-voice` und `aider-voice` setzen `TMPDIR` auf einen privaten Ordner im selben Speicher,
  weil der Agent dort seine Entwurfsdatei ablegt. Programme, die der Agent startet, erben ihn. `opencode-voice` startet
  OpenCode mit einem privaten Server (`--standalone`), der mit der Sitzung endet. So behält OpenCodes Hintergrunddienst
  weder diesen Ordner noch die Umgebung des Relays. `$XDG_RUNTIME_DIR` ist klein (meist 10 % des RAM), ein Build mit
  sehr großen temporären Dateien kann ihn füllen. Für so einen Auftrag `TMPDIR=/tmp` vor den Befehl setzen.
- **Wörterbuch** (`~/.config/whisptastic/dictionary.txt`, `0600`, atomar geschrieben). Gelesen wird nur eine normale
  Datei bis 64 KiB, ohne symbolischen Links zu folgen, und Zeilen mit Steuer- oder unsichtbaren Formatzeichen werden
  ignoriert. Ersetzungen laufen vor der Prüfung, die ein führendes `/`, `!` oder `#` zu reinem Diktattext macht, ein
  Eintrag kann den Agenten also nie einen Befehl ausführen lassen. Der Whisper-Hinweis geht als ein Programmargument in
  die Erkennungs-Sandbox, ohne Shell. Während Whisper läuft, können andere Nutzer desselben Rechners dieses Argument in
  der Prozessliste sehen (`/proc/<pid>/cmdline`), wie bei jedem Programmargument. Keine Geheimnisse ins Wörterbuch.
- **Desktop-Prüfung** in den Einstellungen: Um vor einer belegten Taste zu warnen, fragt Whisptastic KDE (`gdbus`,
  kglobalaccel) oder GNOME (`gsettings`), welches Kürzel sie nutzt. Nur lesend, höchstens 2 s, nichts wird geändert.
- Das Diktierfenster und das Relay markieren sich als „not dumpable“ und schalten Core-Dumps ab. Andere Programme
  können ihren Speicher und ihre Dateien nicht über `/proc` lesen, und ein Absturz schreibt keinen Prozessspeicher auf
  die Platte. Das Relay tut dies erst nach dem Start des Agenten, sodass der Agent selbst unberührt bleibt.
- Live-Pegel und Mikrotest lesen dieselbe Aufnahme. Es gibt keinen zweiten Mikrofonzugriff.
- **Fensterzustand** (whisptastic-agent claude, codex-voice, opencode-voice, aider-voice): Das Relay meldet dem Fenster, wenn ein
  letztes Diktat bereitliegt (`{"state":"again"}`), und nach der Textzeile, wie die Übergabe läuft, als JSON-Zeilen auf
  dessen stdin (`{"state":"late"}`). Das Fenster nimmt nur sieben bekannte Zustände und zwei Gründe an, höchstens
  256 Byte pro Zeile und 4 KiB pro Lesen; alles andere wird verworfen.
  Den Agentennamen, den es zeigt, kennt es aus seinem eigenen `--host`, nie aus diesen Zeilen. Das Relay schreibt, ohne
  zu blockieren: Ein Fenster, das nicht liest, gilt als geschlossen, dann übernimmt eine Desktop-Meldung. Das Fenster
  läuft in eigener Sitzung, Strg+Z im Agenten kann es also nicht mit gehaltener Mikrofon-Sperre anhalten; Sperre und
  Mikrofon gibt es ab, sobald der Text draußen ist.
- **Fehlerton:** `/usr/bin/pw-play` spielt eine von drei mitgelieferten `.oga`-Dateien, außerhalb von bubblewrap. Es
  bekommt einen festen Pfad, gebildet nur aus den drei bekannten Auswahlen (nie aus Text in `settings.json`), keine
  Shell, `/` als Arbeitsordner, aus der Umgebung nur `XDG_RUNTIME_DIR` und `PIPEWIRE_RUNTIME_DIR`, kein Netz, keine
  Nutzerdaten.
- **Übergabe** an den Agenten über eine private Pipe als JSON `{"version":1,"text":"…"}` (oder
  `{"version":1,"again":true}`, um das letzte Diktat des Relays erneut anzufordern). Pi und OMP fügen sie mit
  `ctx.ui.setEditorText()` ein. Die Terminal-Agenten lesen sie aus ihrer Datei für den externen Editor. Abschicken ist
  immer deine Taste.
- Solange Whisptastic offen ist und bis der Text übergeben ist, entfernt das Relay Enter aus dem, was du ins Terminal
  tippst (außerhalb von Einfügungen). Der Agent kann seinen Entwurf so nicht versehentlich abschicken. Andere Tasten
  kommen wie gewohnt an. `agent-editor`, `codex-editor` und `draft-editor` verwerfen zusätzlich Tasten, die während der
  Übergabe selbst ankommen (`tcflush`).
- Gerätenamen erscheinen ohne Steuer- und Bidi-Zeichen. Ein Gerätename kann also keinen Text umsortieren oder
  verstecken. Ähnlich aussehende Namen sind weiter möglich.
- Herdrs `agent.prompt` und `pane.send_text` schreiben Text **und Enter**, ohne den Sitzungszustand zu prüfen.
  Whisptastic nutzt sie nicht.
- Claude Codes eingebautes `/voice` lädt Audio hoch ([Anthropic-Doku](https://code.claude.com/docs/en/voice-dictation)).
  Whisptastic nutzt es nicht.

## Akzeptierte Restrisiken

- Das Diktatfenster schreibt seine Textzeile blockierend ans Relay. Ein Text über dem Pipe-Puffer (64 KiB), während das
  Relay von außen angehalten ist (SIGSTOP, nicht Strg+Z, das schließt das Fenster vorher), friert das Fenster ein, bis
  das Relay weiterläuft; dann reagiert auch × wieder.
- Über den PipeWire-Socket erreicht die Aufnahme das ganze Audiosystem. PipeWire läuft im Legacy-Zugriffsmodus, und das
  einzuschränken würde jedes Programm treffen.
- Programme desselben Benutzers liegen innerhalb der Vertrauensgrenze. Helferprozesse sind nach `exec` wieder
  „dumpable“. Ihre Audio-Dateideskriptoren wären für solche Programme über `/proc/<pid>/fd` lesbar.
- **Claude Code, OpenCode und Aider** brauchen eine Entwurfsdatei mit Namen. Sie liegt in einem privaten Ordner (0700)
  im Arbeitsspeicher und wird beim Schließen gelöscht. Die Starter räumen verwaiste Ordner beim nächsten Start weg, aber
  nur, wenn kein Prozess mehr ihre Sperre hält (`flock`). OpenCode benennt die Datei nach der Uhrzeit, das ist
  vorhersagbar, aber nur du kannst in den Ordner schreiben.
- **Aider:** Zwischen der Prüfung des Relays, ob Aider an seiner Eingabezeile wartet, und der Editor-Taste vergehen
  wenige Millisekunden. Startet Aider genau dann ein Programm oder stellt eine Frage, erreicht die Taste diese. In einem
  Programm tut sie, was Strg+X Strg+E dort tut (bash öffnet deinen normalen Editor für die aktuelle Zeile), der diktierte
  Text landet nie in einer anderen Datei. Aiders Ja/Nein-Fragen erkennt das Relay an ihrem Text `(Y)es/(N)o`: Eine Frage
  in anderer Form, etwa aus einer späteren Aider-Version, bekäme den Text als Antwort. Abgeschickt wird nichts, Enter
  bleibt deine Taste.
- **Codex** bestimmt den Ort seiner Entwurfsdatei selbst: `~/.codex/editor/.tmpXXXXXX.md` (codex-cli 0.165.x) oder
  `<Projekt>/.codex/editor/.tmpXXXXXX.md` (codex-cli 0.177+), Ordner von `codex-editor` auf 0700 verengt, Datei 0600,
  **auf der Festplatte**. Sie enthält deinen bisherigen Entwurf und den diktierten Text nur für den Moment der Übergabe,
  oder solange dein eigener Editor nach deinem eigenen Strg+G offen ist. Danach löscht Codex die Datei. Stürzt Codex ab, kann
  sie liegen bleiben. Auf Copy-on-Write- oder Journaling-Dateisystemen können gelöschte Daten auf der Platte
  bleiben, bis sie überschrieben werden. Wenn dir das wichtig ist: Festplattenverschlüsselung. Audio landet nie dort,
  nur der Text.
- Grafikzugriff vergrößert die Angriffsfläche um den amdgpu-Kerneltreiber. Kernel und Mesa aktuell halten.
- Ohne Agent: Text in der Vorschau markieren setzt die Wayland-Primärauswahl. Ob Klipper sie speichert, ist nicht
  geprüft. Der Kopieren-Knopf setzt Klippers Passwort-Hinweis und leert die Zwischenablage nach 45 s.
- Die App prüft bei jedem Start die Größe eines Modells. Die SHA256 prüft nur `install.sh` (400 MB bei jedem Diktat zu
  hashen wäre langsam). Wer in `~/.local/share/whisptastic/models/` (oder das frühere `~/.local/src/whisper.cpp/models/`)
  schreiben kann, könnte eine gleich große Datei unterschieben. Der Ordner gehört nur deinem Benutzer.
