# Modelle

[README](../../README.de.md) · [Einrichtung](einrichtung.md) · [Bedienung](bedienung.md) · **Modelle** · [Sicherheit](sicherheit.md) · [Fehlerhilfe](fehlerhilfe.md) · [Entwicklung](entwicklung.md)

Begriffe:

- **Modell**: die Datei mit den gelernten Gewichten, die aus Ton Text macht. Ein paar hundert MB.
- **Engine**: das Programm, das es ausführt. Whisptastic nutzt [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
  mit `whisper-cli` für Whisper-Modelle und `parakeet-cli` für NVIDIA Parakeet.
- **Wortfehlerrate (WER)**: falsche, fehlende und zusätzliche Wörter geteilt durch die Wörter im richtigen Text. 10 %
  heißt, etwa jedes zehnte Wort stimmt nicht. Niedriger ist besser.
- **Quantisierung** (`q4_k`, `q5_0`, `q8_0`): Gewichte mit weniger Bits gespeichert. Kleiner und schneller, meist kaum
  schlechter.

## Katalog

Einzige Quelle für Modelle ist `models.json`. Whisptastic sucht nicht im Internet und lädt keine beliebigen Dateien. Ein
Modell ist in den Einstellungen wählbar, wenn es einen gültigen Katalogeintrag hat und seine Datei mit genau der
Katalog-Größe in `~/.local/share/whisptastic/models/` liegt (oder vor einer Migration als Fallback in
`~/.local/src/whisper.cpp/models/`).

```sh
./install.sh --list-models          # Katalog und was installiert ist
./install.sh --model whisper-turbo  # eins laden, benutzt nur bei passender Größe und SHA256
```

| ID | Datei | Größe | WER (eigene Messung) | In der Oberfläche |
| --- | --- | --- | --- | --- |
| `parakeet-compact` (Standard) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` | 416 MB | 9,6 % | Kompakt (empfohlen) |
| `parakeet-precise` | `ggml-parakeet-tdt-0.6b-v3-q8_0.bin` | 669 MB | 9,6 % | Präzise |
| `whisper-turbo` | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | 11,5 % | Whisper Turbo |
| `whisper-medium` | `ggml-medium-q5_0.bin` | 539 MB | nicht gemessen | Whisper Mittel |
| `whisper-small` | `ggml-small.bin` | 488 MB | 19,2 % | Whisper Klein |
| `whisper-base` | `ggml-base.bin` | 148 MB | nicht gemessen | Whisper Basis |

Whisptastic nimmt das gespeicherte Modell, wenn es installiert ist. Sonst das Standardmodell, wenn installiert. Sonst
das installierte Modell mit der niedrigsten gemessenen WER (ungemessene zuletzt).

**Warum so streng:** Ein Modell ist eine große Binärdatei, die eine Engine einliest. Eine manipulierte Datei ist ein
Angriffsweg. Deshalb lädt nur `install.sh`, nur von `https://huggingface.co/`, Weiterleitungen nur über HTTPS, nie mehr
Bytes als die Katalog-Größe, und die Datei kommt erst an ihren Platz, wenn Größe und SHA256 stimmen. Die Engine läuft
außerdem in einer Sandbox, siehe [sicherheit.md](sicherheit.md). Einen kaputten Katalogeintrag überspringt die App,
`install.sh` bricht dann komplett ab.

## Katalogeintrag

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

| Feld | Bedeutung | Regel (`backend.valid_entry`) |
| --- | --- | --- |
| `file` | Dateiname im Modellordner | `ggml-….bin`, nur Buchstaben, Ziffern, `.` `_` `-` |
| `id` | Kurzname für `install.sh --model` | Kleinbuchstaben, Ziffern, `-`, höchstens 40 Zeichen |
| `engine` | welches Programm es ausführt | `whisper` oder `parakeet` |
| `name` | Anzeigename | 1 bis 60 Zeichen |
| `variant`, `languages`, `speed`, `note` | Texte in der Oberfläche | Schlüssel, die es in `i18n.py` gibt, Deutsch und Englisch |
| `wer` | selbst gemessene WER in % | Zahl über 0 und unter 100, oder `null` für nicht gemessen |
| `bytes` | genaue Dateigröße | ganze Zahl, aus den Hugging-Face-Metadaten |
| `sha256` | Prüfsumme | 64 Hex-Zeichen, aus den Hugging-Face-Metadaten |
| `url` | Download-Adresse | nur `https://huggingface.co/…`, endet auf `/<Datei>` |
| `default` | Standardmodell | genau ein Eintrag hat `true` (prüft `load_catalog`) |

`id` und `file` müssen eindeutig sein. Die Reihenfolge in den Einstellungen ist die in `models.json`.

## Modell ergänzen

Das Modell muss zu einer der beiden Engines passen: ein Whisper-Modell im ggml-Format von whisper.cpp (zum Beispiel von
[ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)) oder Parakeet TDT im ggml-Format (zum Beispiel
von [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF)). Andere Familien wie Qwen3-ASR, Canary
oder Voxtral laufen nicht mit whisper.cpp und bräuchten eine neue Engine.

1. Die Datei auf Hugging Face öffnen. „Git LFS Details“ zeigt **SHA256** und **Size** in Bytes. Beides kommt vom Server,
   nicht aus einer heruntergeladenen Kopie.
2. Download-Adresse: `https://huggingface.co/<Konto>/<Repo>/resolve/main/<Datei>`.
3. Die Texte für die Oberfläche in `i18n.py` ergänzen (Deutsch und Englisch) oder vorhandene Schlüssel nutzen.
4. Den Eintrag in `models.json` ergänzen, mit `"wer": null`.
5. Prüfen: `./install.sh --list-models` und `/usr/bin/python3 -B -m unittest -v`.
6. Laden: `./install.sh --model <id>`.
7. Messen (unten) und `wer` eintragen.
8. `VERSION` und `CHANGELOG.md` hochzählen, committen.

## Wiederholbarer Vergleich

Die Zahlen in der README stammen aus [tools/bench/benchmark.py](../../tools/bench/benchmark.py). Das Skript lädt 56 Clips aus [google/fleurs](https://huggingface.co/datasets/google/fleurs) (CC-BY-4.0) nach ID in `~/.cache/whisptastic-bench/` und lässt jedes Modell in Whisptastics Bubblewrap-Sandbox laufen (`nice -n 19`, 4 CPU-Threads).

- Testsatz: 26 deutsche Clips (5,04 Min., 9 mit Fachbegriffen, im FLEURS-`de_de`-Testsatz nur männliche Sprecher) und 30 englische Clips (5,00 Min., 12 mit Fachbegriffen, weibliche und männliche Stimmen).
- Normalisierung: Kleinschreibung, Satzzeichen entfernt (Trennzeichen in Zahlen bleiben erhalten, Bindestriche werden zu Leerzeichen), Zahlen wie geschrieben.
- Hardware: 8-Kern-x86_64-Laptop-APU mit integrierter Vulkan-GPU (Mesa RADV).
- Umfang: WER und GPU-Echtzeitfaktor decken alle 56 Clips ab. CPU-Echtzeitfaktor und CPU-RAM-Spitze (Max RSS) wurden an einer festen Teilmenge von 10 Clips gemessen (5 Deutsch, 5 Englisch).

Selbst ausführen:

```sh
python3 tools/bench/benchmark.py --prepare --download-models --run --cpu-limit-clips 5
```

Alle Messwerte stehen in [tools/bench/results.csv](../../tools/bench/results.csv) und [tools/bench/results.json](../../tools/bench/results.json).

Das ältere Feld `wer` in `models.json` (für das Einstellungsfenster) stammt noch aus der früheren 25-s-Einzelmessung.

## Andere Modelle

Vier weitere laptop-taugliche Modelle, die direkt mit `whisper.cpp` laufen, wurden neben dem Katalog gemessen:

- **Parakeet TDT 0.6B v3 f16** (1198 MiB, CC-BY-4.0): 6,2 % DE / 3,6 % EN WER, 0,21x CPU, 0,14x GPU, 1326 MiB CPU-RAM. Kein Vorteil gegenüber `q4_k`.
- **Whisper large-v3-turbo q8_0** (834 MiB, MIT): 5,7 % DE / 3,6 % EN WER, 1,18x CPU, 0,23x GPU, 1081 MiB CPU-RAM. Auf Vulkan schneller als `q5_0`, gleiche WER.
- **Whisper large-v3 q5_0** (1031 MiB, MIT): 5,3 % DE / 3,3 % EN WER, 1,97x CPU, 0,33x GPU, 1979 MiB CPU-RAM. Kaum niedrigere WER insgesamt, schlechter bei Fachbegriffen, 15-mal langsamer auf der CPU.
- **Distil-Whisper large-v3.5 f16** (1449 MiB, MIT, nur Englisch): 3,9 % EN WER, 2,50x CPU, 0,27x GPU, 1653 MiB CPU-RAM. Nur Englisch und dort hinter Parakeet.

Andere aktuelle Familien (NVIDIA Canary, Qwen3-ASR, Moonshine, Voxtral) laufen nicht mit `whisper-cli` oder `parakeet-cli`. Jede davon bräuchte eine neue, separat gesandboxte und gepflegte Engine.

Parakeet erkennt die Sprache selbst und lässt sich nicht auf Deutsch festlegen. Dafür kann es Deutsch und Englisch im selben Satz, was bei Fachbegriffen hilft.
