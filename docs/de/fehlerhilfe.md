# Fehlerhilfe

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · [Bedienung](bedienung.md) · [Modelle](modelle.md) · [Sicherheit](sicherheit.md) · **Fehlerhilfe** · [Entwicklung](entwicklung.md)

Erster Schritt bei fast allem: `./install.sh --check`. Zeigt, was fehlt, und ändert nichts.

| Problem | Ursache und Lösung |
| --- | --- |
| „Kaum Signal“, rotes Licht im Mikrotest | Mikro stummgeschaltet (Taste oder LED am Mikro) oder Verstärkung auf null |
| „Kein Mikrofon gefunden“ | eins anschließen. `wpctl status` zeigt, was PipeWire sieht |
| Headset fehlt in der Liste | nur das Musikprofil läuft, Profil Headset wählen. „Mikrofon im System deaktiviert“ heißt, eine WirePlumber-Regel sperrt es, siehe [bedienung.md](bedienung.md#mikrofone-und-bluetooth) |
| „Kein Erkennungsmodell installiert“ | `./install.sh` ausführen, lädt und prüft Parakeet |
| Langsam, Prozessor bei 100 % | Grafikkarte in den Einstellungen aus oder Vulkan-Build fehlt, siehe `./install.sh --check` |
| Fenster bekommt keinen Fokus | einmal hineinklicken (KWin-Schutz gegen Fokus-Diebstahl) |
| Strg+Alt+V tut nichts | der Agent wurde mit `claude`, `codex`, `opencode`, `aider` oder `agy` statt mit seinem Starter (`whisptastic-agent claude`, `codex-voice`, `opencode-voice`, `aider-voice`, `agy-voice` oder `pi-voice`, wenn Pi ohne Erweiterung läuft) gestartet, oder dein Desktop oder Terminal belegt die Taste, siehe [einrichtung.md](einrichtung.md#diktiertaste). Auch eine neu gestartete Sitzung zählt: `claude --resume` läuft ohne Relay, als `whisptastic-agent claude --resume` starten. `whisptastic --key-test` in der Shell des Bereichs sagt, wenn diese Shell kein Relay hat (andere Bereiche sieht er nicht). In Pi und OMP gehen `/voice` und `/voice-local` immer |
| Meta+Leertaste tippt ein Leerzeichen oder tut nichts | `whisptastic --key-test` in diesem Terminal starten, er nennt Ursache und Abhilfe. Häufige Ursachen: das Terminal meldet die Meta-Taste nicht (GNOME Terminal, xterm, WezTerm erst mit `config.enable_kitty_keyboard = true` in `wezterm.lua`) oder der Desktop nutzt sie (GNOME: Eingabequelle). Der Test sagt auch, wenn die Shell kein Relay hat: Eine Taste, die dort ankommt, tut in einem mit `claude` statt `whisptastic-agent claude` gestarteten Agenten trotzdem nichts. Aider schaltet das Kitty-Tastaturprotokoll nicht ein, dort kommt sie nur in Konsole an. Strg+Alt+V nehmen oder in den Einstellungen eine andere Taste wählen, siehe [einrichtung.md](einrichtung.md#diktiertaste). Pi und OMP brauchen nach einer Tastenänderung `/reload` oder einen Neustart |
| Ein Wörterbuch-Wort wird weiter falsch geschrieben | mit Parakeet bewirkt ein Wort allein nichts, `Gehört -> Wort` eintragen. Einstellungen › Wörterbuch zeigt ignorierte Zeilen |
| Strg+Alt+V öffnet in Claude einen Editor | die Sitzung wurde vor 1.10.0 gestartet. Neu mit `whisptastic-agent claude` starten |
| „Nicht übernommen“ im Fenster (oder als Desktop-Meldung, wenn du es schon geschlossen hattest) | im Agenten war ein Dialog offen. Esc schließt Dialog und Fenster, eingefügt wird nichts. Danach die Diktiertaste drücken: Sie fügt den Text ein, 10 Minuten lang |
| „Wartet auf Aider“ | Aider antwortet, führt ein Programm aus oder stellt eine Ja/Nein-Frage. Der Text kommt in den Entwurf, sobald Aider wieder seine Eingabezeile zeigt (bis zu 10 Minuten, danach bietet die nächste Diktiertaste ihn erneut an), vorher die Frage beantworten. × schließt das Fenster, der Text kommt trotzdem |
| In OpenCode kam die Zwischenablage statt eines Diktats | OpenCode fügt bei Strg+V ein. Bei sehr schnellem Strg+Alt+V lässt man Alt manchmal zuerst los, dann schickt das Terminal Strg+V. Meta+Leertaste nutzen oder Strg+Alt halten, bis V unten ist |
| Kein Fehlerton | Einstellungen › Fehlerton prüfen (nicht Aus) und ob `pw-play` da ist (`/usr/bin/pw-play`, PipeWire) |
| Pi will, dass der bestehende Entwurf erst gespeichert wird | alte Erweiterung noch geladen, `/reload` in Pi |
| Pi oder OMP meldet „Tastenkürzel bereits belegt“ | eine andere Erweiterung nutzt Strg+Alt+V oder deine Zusatztaste. `/voice` oder `/voice-local` nehmen. Nach einem Update von vor 1.7.0 einmal `./install.sh` ausführen, das entfernt die alte `herdr-voice.ts` |
| „Ein Sprachfenster ist bereits geöffnet.“ | es läuft immer nur ein Whisptastic |
| `PyGIDeprecationWarning: GLib.unix_signal_add_full is deprecated` | bekannter Fehler in PyGObject 3.56.3 (entsteht direkt in `gi/overrides/GLib.py` beim Import von `GLib`, nicht in Whisptastic — Whisptastic nutzt bereits `GLibUnix.signal_add`). Ohne Whisptastic reproduzierbar mit `python3 -W error::DeprecationWarning -c "from gi.repository import GLib"`. Harmlos; es wird kein Warnungsfilter gesetzt, damit echte Warnungen sichtbar bleiben |
