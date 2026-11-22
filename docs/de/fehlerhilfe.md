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
| Strg+Alt+V tut nichts | die Claude-Tastenbelegung fehlt oder dein Terminal gibt die Taste nicht weiter, siehe [einrichtung.md](einrichtung.md#claude-code). Strg+G, `/voice` und `/voice-local` gehen immer |
| Strg+G öffnet in Claude oder Codex einen normalen Editor oder nichts | der Agent wurde mit `claude` oder `codex` gestartet, nicht mit `claude-voice` oder `codex-voice` |
| Claudes Terminal bleibt beim Diktat leer | Claude läuft im Vollbildmodus, siehe [einrichtung.md](einrichtung.md#claude-code) |
| Pi will, dass der bestehende Entwurf erst gespeichert wird | alte Erweiterung noch geladen, `/reload` in Pi |
| Pi oder OMP meldet „Tastenkürzel bereits belegt“ | eine andere Erweiterung nutzt Strg+Alt+V. `/voice` oder `/voice-local` nehmen. Nach einem Update von vor 1.7.0 einmal `./install.sh` ausführen, das entfernt die alte `herdr-voice.ts` |
| „Ein Sprachfenster ist bereits geöffnet.“ | es läuft immer nur ein Whisptastic |
