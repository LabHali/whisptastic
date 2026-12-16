# Entwicklung

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · [Bedienung](bedienung.md) · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · **Entwicklung**

## Tests

```sh
/usr/bin/python3 -B -m unittest -v                      # Unit-Tests, ohne Mikro, ohne Modell
VOICE_INTEGRATION=1 /usr/bin/python3 -B -m unittest -v  # plus echte Erkennung mit eSpeak (Whisper, Parakeet CPU und GPU)
./install.sh --check                                    # Installation prüfen
```

GitHub lässt die Unit-Tests nur bei einem Push laufen ([tests.yml](../../.github/workflows/tests.yml)): Fedora 44,
Debian 13, Ubuntu 24.04 und Arch Linux, jeweils im Container, GTK auf einem Wayland-Compositor ohne Bildschirm
(weston), ohne Mikro, ohne Modelle, ohne Netzwerk aus den Tests. Derselbe Job prüft `install.sh`, alle acht Starter
in `bin/`, das JavaScript-Harness und den Modellkatalog; ein Syntaxfehler in einem Starter lässt den Job fehlschlagen.

Abgedeckt: Space-Modi, Start beim Drücken, Verwerfen mit Rückfrage, Startschutz, Fokusverlust, ausgefallene Abschnitte,
Signalverlust, das 15-Minuten-Limit, Rückfall von Grafikkarte auf Prozessor, Dateigrößen-Limits, Pegelanzeige und
Stumm-Erkennung, die Geräteliste (Systemnamen, USB, intern, Bluetooth-Zustände, Ersatzgerät, feindliche Gerätenamen),
Wahl der Grafikkarte, Prüfung der Einstellungen, Platzierung und Ansichten, der Aufbau der Sandboxen, das Terminal-Relay
(Tastenerkennung, Durchreichen, Enter-Schutz, wartender Text) und die Entwurfsübergabe an die Terminal-Agenten.

## Dateien

| Datei | Zweck |
| --- | --- |
| `voice.py` | Overlay-Fenster (Standard und Mini, Position), Tasten-Zustandsautomat, Pegelanzeige |
| `settings_window.py` | Einstellungsfenster, Mikrotest, Tastenaufnahme, Wörterbuch-Editor |
| `backend.py` | Aufnahme, Sandboxen, Geräteliste, Modellwahl, Grafikkarte |
| `i18n.py` | alle sichtbaren Texte auf Englisch und Deutsch, Sprachwahl |
| `bridge.py` | gemeinsamer Teil der Adapter für den externen Editor: Tabelle der Terminal-Agenten (`AGENTS`), Whisptastic starten, wartender Text, an den Entwurf anhängen |
| `relay.py` | Terminal-Relay der `*-voice`-Starter: nimmt die Diktiertasten heraus, drückt nach dem Diktat die Editor-Taste des Agenten, wartet, solange er beschäftigt ist |
| `hotkey.py` | Namen der Diktiertasten, ihre Terminal-Kodierungen, abgelehnte Tasten, Desktop-Prüfung |
| `keytest.py` | `whisptastic --key-test`: misst, ob die Zusatztaste in diesem Terminal bei Programmen ankommt, und der einmalige Hinweis des Relays |
| `dictionary.py` | persönliches Wörterbuch: Dateiformat, Whisper-Hinweis, Ersetzungen |
| `agent-editor`, `bin/whisptastic-agent` | Adapter und Starter für Claude Code |
| `codex-editor`, `bin/codex-voice` | Adapter und Starter für Codex |
| `draft-editor`, `bin/agent-voice`, `bin/opencode-voice`, `bin/aider-voice` | Adapter und Starter für Agenten, die ihren Entwurf in `$TMPDIR` schreiben (OpenCode, Aider) |
| `harness.mjs` | Adapter für Pi und OMP (`registerVoice`) |
| `bin/whisptastic` | Starter, lädt `gtk4-layer-shell` vor |
| `models.json` | Modellkatalog |
| `voice.css`, `whisptastic.svg`, `whisptastic-mark.svg`, `icons/` | Aussehen (hell und dunkel), App-Icon, Zeichen, symbolische Icons |
| `install.sh` | Einrichtung und Prüfung |
| `test_voice.py` | Unit- und Integrationstests |
| `test_install.py` | Installer-Datensicherheit, Manifest, Engine- und Lebenszyklustests |

Im Code heißt die Standard-Ansicht `studio` und Mini `pill`. Das sind auch die Werte in `settings.json`.

## Weiteren Agenten anbinden

Ein dünner Adapter startet `~/.local/bin/whisptastic --host <Name>` mit privaten stdin- und stdout-Pipes.

- stdin bleibt ohne Daten offen. Schließt es sich, bricht Whisptastic ab.
- Bei Erfolg kommt einmal eine Zeile `{"version":1,"text":"…"}` zurück.
- Der Adapter prüft, dass seine Sitzung noch da ist, und fügt den Text **nur als Entwurf** ein.
- Erlaubte Namen stehen in `voice.HOSTS`.

Kann der Agent für seine Eingabe einen externen Editor (`$VISUAL`) öffnen, erledigen `bridge.py` und `relay.py` den
Großteil. Schreibt er den Entwurf unter festem Namensmuster in `$TMPDIR`, reichen eine Zeile in `bridge.AGENTS`
(Name, Editor-Taste, Entwurfsname) und ein Fall in `bin/agent-voice`, siehe OpenCode und Aider. Ein neues Modell in einem schon angebundenen Agenten braucht keinen Adapter.

## Getestete Versionen

Agenten: Claude Code 2.1.341 (zuvor 2.1.328), codex-cli 0.177.3 (zuvor 0.165.0), Pi 1.8.0 (zuvor 1.6.0),
OMP 19.1.1 (zuvor 19.0.1), OpenCode 2.4.0 (früherer Test), aider 0.86.2 (früherer Test), Herdr 0.9.5,
whisper.cpp v1.9.5. Desktop: Fedora 44, KDE Plasma 6, PipeWire 1.6. Im Container: Fedora 44, Debian 13, Ubuntu 24.04,
Arch Linux (Installer, Unit-Tests unter Headless-Weston und Vollinstallationsprüfungen). Andere Distributionen sind
ungetestet.
