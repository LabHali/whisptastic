# Models

[README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · **Models** · [Security](security.md) · [Troubleshooting](troubleshooting.md) · [Development](development.md)

Terms used here:

- **Model**: the file with the learned weights that turns sound into text. A few hundred MB.
- **Engine**: the program that runs it. Whisptastic uses [whisper.cpp](https://github.com/ggml-org/whisper.cpp) with
  `whisper-cli` for Whisper models and `parakeet-cli` for NVIDIA Parakeet.
- **Word error rate (WER)**: wrong, missing and extra words divided by the words in the correct text. 10 % means about
  one word in ten is off. Lower is better.
- **Quantisation** (`q4_k`, `q5_0`, `q8_0`): weights stored with fewer bits. Smaller and faster, usually barely worse.

## Catalog

The only source of models is `models.json`. Whisptastic does not search the internet and does not load arbitrary files.
A model can be picked in the settings if it has a valid catalog entry and its file is in
`~/.local/share/whisptastic/models/` (or in the legacy fallback `~/.local/src/whisper.cpp/models/` before migration)
with exactly the catalog size.

```sh
./install.sh --list-models          # catalog and what is installed
./install.sh --model whisper-turbo  # download one, used only if size and SHA256 match
```

| ID | File | Size | WER (own measurement) | In the UI |
| --- | --- | --- | --- | --- |
| `parakeet-compact` (default) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` | 416 MB | 9.6 % | Compact (recommended) |
| `parakeet-precise` | `ggml-parakeet-tdt-0.6b-v3-q8_0.bin` | 669 MB | 9.6 % | Precise |
| `whisper-turbo` | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | 11.5 % | Whisper Turbo |
| `whisper-medium` | `ggml-medium-q5_0.bin` | 539 MB | not measured | Whisper Medium |
| `whisper-small` | `ggml-small.bin` | 488 MB | 19.2 % | Whisper Small |
| `whisper-base` | `ggml-base.bin` | 148 MB | not measured | Whisper Base |

Whisptastic uses the saved model if it is installed. Otherwise the default model, if installed. Otherwise the installed
model with the lowest measured WER (unmeasured ones last).

**Why so strict:** a model is a big binary file that an engine parses. A tampered file is an attack path. So only
`install.sh` downloads, only from `https://huggingface.co/`, redirects only over HTTPS, never more bytes than the
catalog size, and the file is moved into place only after size and SHA256 match. The engine also runs in a sandbox, see
[security.md](security.md). A broken catalog entry is skipped by the app and stops `install.sh` completely.

## Catalog entry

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

| Field | Meaning | Rule (`backend.valid_entry`) |
| --- | --- | --- |
| `file` | file name in the model folder | `ggml-….bin`, only letters, digits, `.` `_` `-` |
| `id` | short name for `install.sh --model` | lower case, digits, `-`, max 40 characters |
| `engine` | which program runs it | `whisper` or `parakeet` |
| `name` | display name | 1 to 60 characters |
| `variant`, `languages`, `speed`, `note` | UI texts | keys that exist in `i18n.py`, German and English |
| `wer` | own measured WER in % | number above 0 and below 100, or `null` for not measured |
| `bytes` | exact file size | integer, from the Hugging Face metadata |
| `sha256` | checksum | 64 hex characters, from the Hugging Face metadata |
| `url` | download address | only `https://huggingface.co/…`, ends in `/<file>` |
| `default` | default model | exactly one entry has `true` (checked by `load_catalog`) |

`id` and `file` must be unique. The order in the settings is the order in `models.json`.

## Adding a model

The model must fit one of the two engines: a Whisper model in whisper.cpp's ggml format (for example from
[ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)) or Parakeet TDT in ggml format (for example from
[ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF)). Other families such as Qwen3-ASR, Canary or
Voxtral do not run on whisper.cpp and would need a new engine.

1. Open the file on Hugging Face. "Git LFS Details" shows **SHA256** and **Size** in bytes. Both come from the server, not
   from a downloaded copy.
2. Download address: `https://huggingface.co/<account>/<repo>/resolve/main/<file>`.
3. Add the UI texts to `i18n.py` (German and English) or reuse existing keys.
4. Add the entry to `models.json` with `"wer": null`.
5. Check: `./install.sh --list-models` and `/usr/bin/python3 -B -m unittest -v`.
6. Download: `./install.sh --model <id>`.
7. Measure (below) and fill in `wer`.
8. Bump `VERSION` and `CHANGELOG.md`, commit.

## Reproducible benchmark

The README numbers come from [tools/bench/benchmark.py](../tools/bench/benchmark.py), which downloads 56 clips from [google/fleurs](https://huggingface.co/datasets/google/fleurs) (CC-BY-4.0) by ID into `~/.cache/whisptastic-bench/` and runs each model inside Whisptastic's Bubblewrap sandbox (`nice -n 19`, 4 CPU threads).

- Test set: 26 German clips (5.04 min, 9 with technical terms, male speakers only in the FLEURS `de_de` test split) and 30 English clips (5.00 min, 12 with technical terms, female and male speakers).
- Normalisation: lowercase, punctuation stripped (decimal and thousands separators inside digits kept, hyphens turned into spaces), numbers kept as written.
- Hardware: 8-core x86_64 laptop APU with integrated Vulkan GPU (Mesa RADV).
- Scope: WER and GPU real-time factor cover all 56 clips. CPU real-time factor and CPU peak RAM (Max RSS) were measured on a fixed 10-clip subset (5 German, 5 English).

Run it yourself:

```sh
python3 tools/bench/benchmark.py --prepare --download-models --run --cpu-limit-clips 5
```

Full numbers are stored in [tools/bench/results.csv](../tools/bench/results.csv) and [tools/bench/results.json](../tools/bench/results.json).

The older `wer` field inside `models.json` (used for the settings window) still reflects the earlier 25 s single-speaker dictation test.

## Other models

Four extra laptop-sized models that already run on `whisper.cpp` were measured alongside the catalog:

- **Parakeet TDT 0.6B v3 f16** (1198 MiB, CC-BY-4.0): 6.2 % DE / 3.6 % EN WER, 0.21x CPU, 0.14x GPU, 1326 MiB CPU RAM. No gain over `q4_k`.
- **Whisper large-v3-turbo q8_0** (834 MiB, MIT): 5.7 % DE / 3.6 % EN WER, 1.18x CPU, 0.23x GPU, 1081 MiB CPU RAM. Faster on Vulkan than `q5_0`, same WER.
- **Whisper large-v3 q5_0** (1031 MiB, MIT): 5.3 % DE / 3.3 % EN WER, 1.97x CPU, 0.33x GPU, 1979 MiB CPU RAM. Barely lower WER overall, worse on technical clips, 15 times slower on CPU.
- **Distil-Whisper large-v3.5 f16** (1449 MiB, MIT, English only): 3.9 % EN WER, 2.50x CPU, 0.27x GPU, 1653 MiB CPU RAM. English-only and behind Parakeet on English.

Other current families (NVIDIA Canary, Qwen3-ASR, Moonshine, Voxtral) do not run on `whisper-cli` or `parakeet-cli`. Adding any of them means building, sandboxing, and maintaining a new engine.

Parakeet detects the language itself and cannot be pinned to German. In return it handles German and English in the same sentence, which helps with tech terms.
