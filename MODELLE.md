# Erkennungsmodelle in Whisptastic

[English](MODELS.md) · **Deutsch**

Diese Datei erklärt, welche Modelle Whisptastic nutzt, warum neue Modelle nicht von selbst auftauchen und wie man
eines Schritt für Schritt aufnimmt. Am Ende steht ein Marktüberblick (Stand 22.11.2026).

Begriffe:

- **Modell**: die Datei mit den gelernten Gewichten, die aus Ton Text macht (einige hundert MB).
- **Engine**: das Programm, das ein Modell ausführt. Whisptastic nutzt [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
  mit zwei Programmen: `whisper-cli` für Whisper-Modelle und `parakeet-cli` für NVIDIA Parakeet.
- **Wortfehlerrate (WER)**: Anteil der Wörter, die falsch, zusätzlich oder gar nicht erkannt werden.
  4 % heißt: in 1000 Wörtern etwa 40 Fehler. Kleiner ist besser.
- **Quantisierung** (`q4_k`, `q5_0`, `q8_0`): Gewichte mit weniger Bits gespeichert. Kleinere Datei, schneller, meist
  kaum schlechter.
- **SHA256**: Prüfsumme, ein Fingerabdruck der Datei. Weicht ein einziges Byte ab, passt sie nicht mehr.

---

## 1. Wie Whisptastic Modelle findet

Whisptastic sucht **nicht** im Internet und übernimmt **keine** beliebigen Dateien. Einzige Quelle ist der Katalog
`models.json` im Programmordner. Ein Modell ist in der App auswählbar, wenn

1. es einen gültigen Eintrag in `models.json` hat und
2. seine Datei in `~/.local/src/whisper.cpp/models/` liegt **und exakt die Größe aus dem Katalog hat**.
   Die SHA256 prüft `install.sh` beim Laden; die App selbst prüft beim Start nur die Größe (eine Prüfsumme über
   400 MB bei jedem Diktat würde spürbar bremsen). Wer in den Modellordner schreiben kann, könnte also eine gleich
   große andere Datei hineinlegen. Dieser Ordner gehört nur deinem Benutzer.

Dann erscheint es automatisch in **Einstellungen › Erkennung › Modell**. Das **i** daneben zeigt Sprachen,
gemessene Wortfehler (oder „noch nicht gemessen“), Tempo und Größe.

Warum so streng:

- Ein Modell ist eine große Binärdatei, die von einer Engine eingelesen wird. Eine manipulierte Datei ist ein
  Angriffsweg. Deshalb lädt nur `install.sh` und prüft die SHA256 vor dem Übernehmen. Die Adresse muss mit `https://huggingface.co/` beginnen,
  Weiterleitungen (Hugging Face leitet auf seine Download-Server um) sind nur über HTTPS erlaubt, und die Datei darf
  nicht größer als im Katalog werden. Übernommen wird sie erst, wenn Größe und SHA256 exakt stimmen.
- Halb geladene Dateien oder gleichnamige Dateien aus anderen Download-Skripten haben eine andere Größe und werden
  ignoriert.
- Die Engine läuft zusätzlich in einer Sandbox (bubblewrap) ohne Netz, ohne Home-Ordner und mit Größenlimit für
  geschriebene Dateien.

Ist ein Katalogeintrag fehlerhaft (falscher Typ, fehlendes Feld, Duplikat), überspringt die App ihn. `install.sh`
bricht in diesem Fall ganz ab, damit es nie mit einem halben Katalog arbeitet.

## 2. Aufbau eines Katalogeintrags

```json
{
  "file": "ggml-parakeet-tdt-0.6b-v3-q4_k.bin",
  "id": "parakeet-compact",
  "engine": "parakeet",
  "name": "Parakeet TDT 0.6B v3",
  "variant": "model.variant.compact",
  "languages": "model.lang.parakeet",
  "wer": 9.6,
  "speed": "model.speed.compact",
  "note": "model.note.compact",
  "bytes": 415611879,
  "sha256": "8b205b8b39c6535e153de6fb11c51db46125d45c4f16ba496fe41a0fe71b885e",
  "url": "https://huggingface.co/ggml-org/parakeet-GGUF/resolve/main/ggml-parakeet-tdt-0.6b-v3-q4_k.bin",
  "default": true
}
```

| Feld | Bedeutung | Regel (geprüft in `backend.valid_entry`) |
|---|---|---|
| `file` | Dateiname im Modellordner | `ggml-…​.bin`, nur Buchstaben, Ziffern, `.` `_` `-` |
| `id` | Kurzname für `install.sh --model` | Kleinbuchstaben, Ziffern, `-`, höchstens 40 Zeichen, eindeutig |
| `engine` | welches Programm das Modell ausführt | `whisper` oder `parakeet` |
| `name` | Anzeigename | 1 bis 60 Zeichen |
| `variant`, `languages`, `speed`, `note` | Texte in der Oberfläche | Schlüssel, die in `i18n.py` stehen (Deutsch und Englisch) |
| `wer` | eigene gemessene Wortfehlerrate in % | Zahl größer 0 und kleiner 100 oder `null` („nicht gemessen“) |
| `bytes` | exakte Dateigröße | ganze Zahl, aus den Hugging-Face-Daten |
| `sha256` | Prüfsumme | 64 Hex-Zeichen, aus den Hugging-Face-Daten |
| `url` | Download-Adresse | nur `https://huggingface.co/…`, muss auf `/<file>` enden |
| `default` | Standardmodell | `true` oder `false`; dass es genau eines gibt, prüft `load_catalog` (die App nimmt sonst das erste, `install.sh` bricht ab) |

`id` und `file` müssen außerdem im ganzen Katalog eindeutig sein (ebenfalls `load_catalog`).

Die Reihenfolge in der Auswahl der Einstellungen ist die Reihenfolge in `models.json`. Ist das gespeicherte Modell
nicht installiert, nimmt Whisptastic das Standardmodell, sonst das installierte mit der kleinsten gemessenen
Wortfehlerrate (ungemessene zuletzt).

## 3. Ein neues Modell aufnehmen, Schritt für Schritt

**Voraussetzung:** Das Modell muss zu einer der beiden Engines passen. Das heißt:

- eine Whisper-Variante im ggml-Format von whisper.cpp (z. B. aus
  [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)), oder
- Parakeet TDT im ggml-Format von whisper.cpp (z. B. aus
  [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF)).

Andere Familien (Qwen3-ASR, Canary, Cohere Transcribe, Voxtral, Granite) laufen **nicht** mit whisper.cpp. Für sie
bräuchte Whisptastic eine neue Engine, siehe Abschnitt 5.

1. **Datei auf Hugging Face finden.** Auf der Modellseite die Datei öffnen. Unter „Git LFS Details“ stehen
   **SHA256** und **Size** (in Byte). Diese beiden Werte stammen vom Server, nicht aus einer heruntergeladenen
   Kopie; so fällt eine manipulierte Datei auf.
2. **Download-Adresse** bilden: `https://huggingface.co/<konto>/<repo>/resolve/main/<datei>`.
3. **Texte** für `variant`, `languages`, `speed` und `note` in `i18n.py` ergänzen (Deutsch und Englisch), oder
   vorhandene Schlüssel wiederverwenden.
4. **Eintrag** in `models.json` ergänzen, `wer` zunächst auf `null`.
5. **Prüfen**, ob der Katalog gültig ist:
   ```sh
   ./install.sh --list-models
   /usr/bin/python3 -B -m unittest -v
   ```
6. **Laden**:
   ```sh
   ./install.sh --model <id>
   ```
   Lädt in einen eigenen leeren Ordner, prüft Größe und SHA256 und verschiebt erst dann an die richtige Stelle.
7. **Messen** (siehe Abschnitt 4) und den Wert in `wer` eintragen.
8. **Version** erhöhen (`VERSION`, `CHANGELOG.md`) und committen.

## 4. Wie wir messen

Öffentliche Ranglisten messen vorgelesene, sauber aufgenommene Sätze. Satzzeichen und Groß-/Kleinschreibung werden
dort vor dem Zählen entfernt. Für Diktat zählen aber die eigene Stimme, das eigene Mikrofon und Fachwörter.
Deshalb misst Whisptastic selbst:

- Aufnahme: echte Stimme eines Sprechers, 25 s Deutsch mit englischen Fachwörtern, über das normale Mikrofon.
- Referenz: der von Hand geschriebene richtige Text.
- Wortfehlerrate: falsch erkannte, fehlende und zusätzliche Wörter geteilt durch die Wortzahl der Referenz.
- Zeit: einmal nur auf dem Prozessor, einmal auf der Grafikkarte.

Ergebnis vom 21.11.2026 (Laptop, AMD-Prozessor mit integrierter Radeon-Grafik):

| Modell | Wortfehler | Zeit |
|---|---|---|
| Parakeet TDT 0.6B v3 q4_k | 9,6 % | 1,1 s Prozessor, ca. 0,7–1,1 s Grafikkarte |
| Parakeet TDT 0.6B v3 q8_0 | 9,6 % | 2,0 s Prozessor |
| Whisper large-v3-turbo q5_0 | 11,5 % | 11,2 s Prozessor, ca. 2,5 s Grafikkarte |
| Whisper small | 19,2 % | 3,1 s Prozessor |

Das ist **eine** Aufnahme von **einem** Sprecher, also eine Tendenz und kein sicheres Urteil. Für einen fairen
Vergleich neuer Modelle sollte dieselbe Aufnahme mit derselben Referenz benutzt werden.

## 5. Marktüberblick: Gibt es bessere Modelle? (Stand 22.11.2026)

**Kurz:** Für einen Laptop ohne große Grafikkarte ist Parakeet TDT 0.6B v3 weiterhin eine der besten Wahlen für
Deutsch und Englisch. Spürbar bessere offene Modelle gibt es, aber sie brauchen 24 bis 30 Milliarden Parameter und
Grafikkarten mit 48 bis 80 GB Speicher. Im erreichbaren Bereich liegen mehrere Modelle innerhalb von etwa einem
Prozentpunkt; welches davon für dich am besten ist, entscheidet die eigene Messung.

Deutsche Wortfehlerrate laut Open ASR Leaderboard (Hugging Face), gespiegelt von Papers with Code, Stand November
2026. Vorgelesene Sätze, Satzzeichen entfernt:

| Modell | Deutsch WER | Größe / Bedarf | läuft in Whisptastic? |
|---|---|---|---|
| Voxtral Small 24B (Mistral) | 2,58 % | ca. 55 GB Grafikspeicher | nein, viel zu groß |
| Nemotron 3.5 Transcribe 30B-A4B (NVIDIA) | 2,79 % | 48–80 GB Grafikspeicher | nein, viel zu groß |
| Qwen3-ASR-1.7B (Alibaba) | 3,88 % | ca. 2 GB (Q8) | nein, andere Engine nötig |
| Whisper large-v3 (OpenAI) | 4,00 % | ca. 1,5 GB (Q8), deutlich langsamer | ja, nicht im Katalog |
| **Parakeet TDT 0.6B v3 (NVIDIA)** | **4,02 %** | **0,4–0,7 GB, auch auf dem Prozessor schnell** | **ja, Standard** |
| Canary 1B v2 (NVIDIA) | 4,06 % | ca. 1 GB, Sprache muss vorgegeben werden | nein, andere Engine nötig |
| Voxtral Mini 3B (Mistral) | 4,27 % | ca. 9,5 GB Grafikspeicher | nein |
| Cohere Transcribe 03-2026 | 3,8–5,1 % je nach Messung | ca. 2,3 GB (Q8), erwartet eine Sprache pro Aufnahme | nein, andere Engine nötig |
| Whisper large-v3-turbo | 6,12 % | ca. 0,6 GB | ja, im Katalog |

Wichtige Einschränkungen:

- Je nach Messstelle schwanken die Werte desselben Modells um 1 Prozentpunkt (Quantisierung, Normalisierung,
  Testsätze). Der Benchmark der Handy-App (FLEURS, Q8_0) sieht z. B. Whisper large-v3 bei 4,13 % und Parakeet v3 bei
  5,24 %, das Open ASR Leaderboard beide bei etwa 4 %.
- Parakeet erkennt die Sprache selbst und lässt sich nicht fest auf Deutsch stellen. Dafür kann es Deutsch und
  Englisch im selben Satz, was für Diktat mit Fachwörtern oft wichtiger ist. Cohere Transcribe und Canary erwarten
  dagegen eine feste Sprache pro Aufnahme.
- Dialekt, Fachbegriffe und Raumakustik ändern das Ergebnis meist stärker als der Wechsel zwischen den Modellen der
  4-%-Gruppe.

**Was sich zu testen lohnt:**

1. **Whisper large-v3 (voll, nicht Turbo)**: läuft schon mit der vorhandenen Engine, braucht nur einen
   Katalogeintrag. Laut Ranglisten etwa gleich gut wie Parakeet, aber vielfach langsamer. Mit der eigenen Aufnahme
   messen.
2. **Qwen3-ASR-1.7B**: in den Ranglisten knapp vor Parakeet. Braucht eine zweite Engine, z. B.
   [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) (von den Machern der Diktat-App Handy, 16
   Modellfamilien, GGUF, Vulkan). Das wäre ein größerer Umbau: neue Engine bauen, in die Sandbox einbinden, testen.

Quellen: Open ASR Leaderboard (huggingface.co/spaces/hf-audio/open_asr_leaderboard), Papers with Code „Open ASR
Leaderboard (German)“, arXiv 2510.06961 (Leaderboard-Paper), Handy-Modellvergleich (models.handy.computer),
Tokenstrom „German speech recognition“ (13.11.2026). Alle gelesen am 22.11.2026.
