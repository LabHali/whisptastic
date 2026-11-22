# Recognition models in Whisptastic

**English** · [Deutsch](MODELLE.md)

This file explains which models Whisptastic uses, why new models do not show up by themselves and how to add one step
by step. A market overview follows at the end (as of 22 Nov 2026).

Terms:

- **Model**: the file with the learned weights that turns sound into text (a few hundred MB).
- **Engine**: the program that runs a model. Whisptastic uses [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
  with two programs: `whisper-cli` for Whisper models and `parakeet-cli` for NVIDIA Parakeet.
- **Word error rate (WER)**: share of words recognised wrongly, added or dropped. 4 % means about 40 errors in 1,000
  words. Lower is better.
- **Quantisation** (`q4_k`, `q5_0`, `q8_0`): weights stored with fewer bits. Smaller file, faster, usually hardly worse.
- **SHA256**: checksum, a fingerprint of the file. If a single byte differs, it no longer matches.

---

## 1. How Whisptastic finds models

Whisptastic does **not** search the internet and does **not** accept arbitrary files. The only source is the catalog
`models.json` in the program folder. A model can be selected in the app if

1. it has a valid entry in `models.json`, and
2. its file lies in `~/.local/src/whisper.cpp/models/` **with exactly the size from the catalog**.
   `install.sh` checks the SHA256 when downloading; the app itself only checks the size at start (a checksum over
   400 MB on every dictation would be noticeably slow). Someone who can write to the model folder could therefore put
   a different file of the same size there. This folder belongs to your user only.

It then appears automatically under **Settings › Recognition › Model**. The **i** next to it shows languages, measured
word errors (or "not measured yet"), speed and size.

Why so strict:

- A model is a large binary file read by an engine. A manipulated file is an attack path. That is why only
  `install.sh` downloads and checks the SHA256 before accepting the file. The address must start with
  `https://huggingface.co/`, redirects (Hugging Face redirects to its download servers) are only allowed over HTTPS,
  and the file may not grow beyond the catalog size. It is only moved into place once size and SHA256 match exactly.
- Partial downloads or same-named files from other download scripts have a different size and are ignored.
- The engine also runs in a sandbox (bubblewrap) without network, without the home folder and with a size limit on
  written files.

If a catalog entry is broken (wrong type, missing field, duplicate), the app skips it. `install.sh` stops completely in
that case, so it never works with half a catalog.

## 2. Structure of a catalog entry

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

| Field | Meaning | Rule (checked in `backend.valid_entry`) |
|---|---|---|
| `file` | file name in the model folder | `ggml-….bin`, only letters, digits, `.` `_` `-` |
| `id` | short name for `install.sh --model` | lower-case letters, digits, `-`, at most 40 characters |
| `engine` | which program runs the model | `whisper` or `parakeet` |
| `name` | display name | 1 to 60 characters |
| `variant`, `languages`, `speed`, `note` | texts in the interface | keys that exist in `i18n.py` (German and English) |
| `wer` | own measured word error rate in % | number greater than 0 and less than 100, or `null` ("not measured") |
| `bytes` | exact file size | integer, from the Hugging Face metadata |
| `sha256` | checksum | 64 hex characters, from the Hugging Face metadata |
| `url` | download address | only `https://huggingface.co/…`, must end in `/<file>` |
| `default` | default model | `true` or `false`; that there is exactly one is checked by `load_catalog` (the app otherwise takes the first, `install.sh` stops) |

`id` and `file` must also be unique in the whole catalog (also `load_catalog`).

The order in the settings is the order in `models.json`. If the saved model is not installed, Whisptastic takes the
default model, otherwise the installed one with the lowest measured word error rate (unmeasured last).

## 3. Adding a new model, step by step

**Requirement:** the model must fit one of the two engines, i.e.

- a Whisper variant in whisper.cpp's ggml format (e.g. from
  [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp)), or
- Parakeet TDT in whisper.cpp's ggml format (e.g. from [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF)).

Other families (Qwen3-ASR, Canary, Cohere Transcribe, Voxtral, Granite) do **not** run with whisper.cpp. They would
need a new engine, see section 5.

1. **Find the file on Hugging Face.** Open the file on the model page. "Git LFS Details" shows **SHA256** and **Size**
   (in bytes). Both values come from the server, not from a downloaded copy, so a manipulated file is detected.
2. **Build the download address**: `https://huggingface.co/<account>/<repo>/resolve/main/<file>`.
3. **Add texts** for `variant`, `languages`, `speed` and `note` in `i18n.py` (German and English), or reuse existing keys.
4. **Add the entry** to `models.json`, `wer` set to `null` at first.
5. **Check** that the catalog is valid:
   ```sh
   ./install.sh --list-models
   /usr/bin/python3 -B -m unittest -v
   ```
6. **Download**:
   ```sh
   ./install.sh --model <id>
   ```
   Downloads into its own empty folder, checks size and SHA256 and only then moves the file into place.
7. **Measure** (see section 4) and enter the value in `wer`.
8. **Bump the version** (`VERSION`, `CHANGELOG.md`) and commit.

## 4. How we measure

Public rankings measure read-aloud, cleanly recorded sentences, and remove punctuation and case before counting. For
dictation, your own voice, microphone and technical terms matter. That is why Whisptastic measures itself:

- Recording: one real speaker, 25 s of German with English technical terms, through the normal microphone.
- Reference: the correct text written by hand.
- Word error rate: wrongly recognised, missing and extra words divided by the number of words in the reference.
- Time: once on the processor only, once on the graphics card.

Result of 21 Nov 2026 (laptop, AMD processor with integrated Radeon graphics):

| Model | Word errors | Time |
|---|---|---|
| Parakeet TDT 0.6B v3 q4_k | 9.6 % | 1.1 s processor, about 0.7–1.1 s graphics card |
| Parakeet TDT 0.6B v3 q8_0 | 9.6 % | 2.0 s processor |
| Whisper large-v3-turbo q5_0 | 11.5 % | 11.2 s processor, about 2.5 s graphics card |
| Whisper small | 19.2 % | 3.1 s processor |

This is **one** recording of **one** speaker, a trend rather than a verdict. For a fair comparison of new models, use the
same recording with the same reference.

## 5. Market overview: are there better models? (as of 22 Nov 2026)

**In short:** for a laptop without a large graphics card, Parakeet TDT 0.6B v3 is still one of the best choices for
German and English. Clearly better open models exist, but they have 24 to 30 billion parameters and need graphics cards
with 48 to 80 GB of memory. Within reach, several models lie within about one percentage point; which one is best for
you is decided by your own measurement.

German word error rate according to the Open ASR Leaderboard (Hugging Face), mirrored by Papers with Code, November
2026. Read-aloud sentences, punctuation removed:

| Model | German WER | Size / needs | Runs in Whisptastic? |
|---|---|---|---|
| Voxtral Small 24B (Mistral) | 2.58 % | about 55 GB video memory | no, far too large |
| Nemotron 3.5 Transcribe 30B-A4B (NVIDIA) | 2.79 % | 48–80 GB video memory | no, far too large |
| Qwen3-ASR-1.7B (Alibaba) | 3.88 % | about 2 GB (Q8) | no, needs another engine |
| Whisper large-v3 (OpenAI) | 4.00 % | about 1.5 GB (Q8), much slower | yes, not in the catalog |
| **Parakeet TDT 0.6B v3 (NVIDIA)** | **4.02 %** | **0.4–0.7 GB, fast even on the processor** | **yes, default** |
| Canary 1B v2 (NVIDIA) | 4.06 % | about 1 GB, language must be given | no, needs another engine |
| Voxtral Mini 3B (Mistral) | 4.27 % | about 9.5 GB video memory | no |
| Cohere Transcribe 03-2026 | 3.8–5.1 % depending on the measurement | about 2.3 GB (Q8), expects one language per recording | no, needs another engine |
| Whisper large-v3-turbo | 6.12 % | about 0.6 GB | yes, in the catalog |

Important caveats:

- Depending on who measures, values for the same model vary by about one point (quantisation, normalisation, test
  sentences). The Handy app's benchmark (FLEURS, Q8_0), for example, has Whisper large-v3 at 4.13 % and Parakeet v3 at
  5.24 %; the Open ASR Leaderboard has both at about 4 %.
- Parakeet detects the language itself and cannot be fixed to German. In return it handles German and English in the
  same sentence, which often matters more for dictation with technical terms. Cohere Transcribe and Canary expect one
  fixed language per recording.
- Dialect, technical terms and room acoustics usually change the result more than switching between the models of the
  4 % group.

**Worth testing, if at all:**

1. **Whisper large-v3 (full, not Turbo)**: already runs with the existing engine and only needs a catalog entry.
   According to the rankings about as good as Parakeet, but many times slower.
2. **Qwen3-ASR-1.7B**: slightly ahead of Parakeet in the rankings. Needs a second engine, e.g.
   [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) (by the makers of the dictation app Handy, 16 model
   families, GGUF, Vulkan). That would be a larger change: build the engine, integrate it into the sandbox, test it.

Sources: Open ASR Leaderboard (huggingface.co/spaces/hf-audio/open_asr_leaderboard), Papers with Code "Open ASR
Leaderboard (German)", arXiv 2510.06961 (leaderboard paper), Handy model comparison (models.handy.computer), Tokenstrom
"German speech recognition" (13 Nov 2026). All read on 22 Nov 2026.
