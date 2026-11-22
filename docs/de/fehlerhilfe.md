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
| Strg+Alt+V tut nichts | der Agent wurde mit `claude` oder `codex` statt `claude-voice` oder `codex-voice` gestartet, oder dein Desktop oder Terminal belegt die Taste, siehe [einrichtung.md](einrichtung.md#diktiertaste). In Pi und OMP gehen `/voice` und `/voice-local` immer |
| Meta+Leertaste tippt ein Leerzeichen oder tut nichts | `whisptastic --key-test` in diesem Terminal starten, er nennt Ursache und Abhilfe. Häufige Ursachen: das Terminal meldet die Meta-Taste nicht (GNOME Terminal, xterm, WezTerm erst mit `config.enable_kitty_keyboard = true` in `wezterm.lua`) oder der Desktop nutzt sie (GNOME: Eingabequelle). Strg+Alt+V nehmen oder in den Einstellungen eine andere Taste wählen, siehe [einrichtung.md](einrichtung.md#diktiertaste). Pi und OMP brauchen nach einer Tastenänderung `/reload` oder einen Neustart |
| Ein Wörterbuch-Wort wird weiter falsch geschrieben | mit Parakeet bewirkt ein Wort allein nichts, `Gehört -> Wort` eintragen. Einstellungen › Wörterbuch zeigt ignorierte Zeilen |
| Strg+Alt+V öffnet in Claude einen Editor | die Sitzung wurde vor 1.10.0 gestartet. Neu mit `claude-voice` starten |
| „Der Agent hat den Text nicht übernommen“ | im Agenten war ein Dialog offen. Schließen und die Diktiertaste erneut drücken, der Text wird 10 Minuten lang erneut angeboten |
| Pi will, dass der bestehende Entwurf erst gespeichert wird | alte Erweiterung noch geladen, `/reload` in Pi |
| Pi oder OMP meldet „Tastenkürzel bereits belegt“ | eine andere Erweiterung nutzt Strg+Alt+V oder deine Zusatztaste. `/voice` oder `/voice-local` nehmen. Nach einem Update von vor 1.7.0 einmal `./install.sh` ausführen, das entfernt die alte `herdr-voice.ts` |
| „Ein Sprachfenster ist bereits geöffnet.“ | es läuft immer nur ein Whisptastic |
