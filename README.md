<p align="center">
  <img alt="whisptastic: local voice dictation for Linux" src="docs/assets/banner.png" width="100%">
</p>

<p align="center">
  <strong>Local voice dictation for Linux — standalone or directly into terminal agents.</strong>
</p>

<p align="center">
  Sandboxed PipeWire recording, NVIDIA Parakeet and Whisper via whisper.cpp on AMD GPU or CPU,<br>
  editable drafts for OpenCode, Aider, Pi, OMP, Claude Code and Codex, on Wayland.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img alt="Version 1.14.2" src="https://img.shields.io/badge/version-1.14.2-0096d6?style=flat"></a>
  <a href="docs/setup.md"><img alt="Docs" src="https://img.shields.io/badge/docs-setup%20%26%20usage-2ea44f?style=flat&logo=readthedocs&logoColor=white"></a>
  <a href="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/LabHali/whisptastic/tests.yml?branch=main&style=flat&logo=github&label=CI"></a>
  <img alt="Platform Linux (Wayland)" src="https://img.shields.io/badge/platform-Linux%20(Wayland)-2563eb?style=flat&logo=linux&logoColor=white">
  <a href="LICENSE"><img alt="License PolyForm Shield 1.0.0" src="https://img.shields.io/badge/license-PolyForm%20Shield%201.0.0-007ec6?style=flat"></a>
</p>

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a></p>

## Install

Run as your normal user (not with `sudo`). `./install.sh --check` inspects your system and prints the exact package command for your distribution, then `./install.sh` builds `whisper.cpp`, downloads and verifies the default model, and sets everything up. Package hints are built in for these distributions and their derivatives:

<p>
  <a href="docs/setup.md#packages"><img alt="Fedora" src="https://img.shields.io/badge/Fedora-51A2DA?style=flat&logo=fedora&logoColor=white"></a>
  <a href="docs/setup.md#packages"><img alt="Debian" src="https://img.shields.io/badge/Debian-A81D33?style=flat&logo=debian&logoColor=white"></a>
  <a href="docs/setup.md#packages"><img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu-E95420?style=flat&logo=ubuntu&logoColor=white"></a>
  <a href="docs/setup.md#packages"><img alt="Arch Linux" src="https://img.shields.io/badge/Arch%20Linux-1793D1?style=flat&logo=archlinux&logoColor=white"></a>
</p>

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check   # shows what is missing, with the package command for your distribution
./install.sh           # builds whisper.cpp, downloads and verifies the model, sets everything up
```

Package lists for Fedora, Debian/Ubuntu and Arch: [docs/setup.md](docs/setup.md#packages). `install.sh` checks commands and files, not package names, so other x86_64 Linux distributions work with the same libraries under their own names. `install.sh` is safe to run again. It never changes your agent or terminal settings, except that it removes the Herdr key binding of versions before 1.10.0 (with a backup). It only adds its own extension file for Pi and OMP.

### Requirements

- Linux (x86_64) with a Wayland session and PipeWire.
- Tested: **Fedora 44 with KDE Plasma 6**: everything, with a real mic and an AMD GPU. **Debian 13, Ubuntu 24.04,
  Arch Linux**: installer, unit tests and speech recognition (CPU) in containers, not yet on a real desktop.
- GPU optional. Only **AMD** cards (Mesa RADV, Vulkan) are used. Everything else runs on the CPU.
- Works on its own as a standalone dictation window, or with a supported terminal agent: OpenCode, Aider, Pi, OMP,
  Claude Code or Codex.

## What it is

Whisptastic is a **local voice dictation tool for Linux**. It records your voice and turns it into text **on your own
machine** — no cloud, no network during dictation.

Use it on its own as a dictation window with a copy button, or connect it to a terminal agent where the text lands as
an editable draft. You read it, fix it, and press Enter yourself. Nothing is sent before that.

Because Whisptastic only writes the draft, the whole chain can stay local if you want: agents such as **OpenCode** and
**Aider** can be configured with a local model (for example via Ollama, see [Local models](docs/setup.md#local-models)),
and the standalone window works with any local app. Supported terminal agents today are **OpenCode**, **Aider**, **Pi**,
**OMP**, **Claude Code** and **Codex**. More are planned, see [Roadmap](#roadmap).

## Features

- **Local only.** Recording and speech recognition run in sandboxes without network access. Audio is never saved to
  disk, it lives in a nameless file in memory.
- **Standalone or with local and cloud agents.** Use the standalone window with a copy button for any app, or hand
  drafts directly to **OpenCode**, **Aider** (both configurable with local models), **Pi**, **OMP**, **Claude Code** and
  **Codex**.
- **Draft, never send.** Whisptastic only writes into the input field. Sending is always your own Enter.
- **Mic only when you ask.** The microphone starts only when you press Space, Enter or the record button, or run the
  level test in the settings. Never on its own.
- **Fast on a laptop.** Default model is NVIDIA Parakeet TDT 0.6B v3 via [whisper.cpp](https://github.com/ggml-org/whisper.cpp),
  on an AMD GPU (Vulkan) or on the CPU.
- **German and English**, also mixed in one sentence. The interface speaks both.
- **Floats over the chat.** A small overlay layer with a big timer, a live waveform and a compact mini mode. The
  conversation behind it stays visible. Without layer-shell support (for example on GNOME) it is a normal window.
- **Says when the text did not arrive.** In the terminal agents the window stays until the agent took the text and
  says why if it did not, with an error sound you can pick or turn off.
- **Checked model downloads.** Models come from a fixed catalog and are only installed after size and SHA256 match.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-en-light.png">
    <img alt="Whisptastic while recording: timer, waveform, record and done buttons" src="docs/screenshots/studio-en-dark.png" width="480">
  </picture>
</p>

## How well it recognises

Measured on a laptop with an AMD APU (integrated Radeon graphics), one speaker, 25 s of German speech with English tech
terms:

| Model | Word error rate | Time for the 25 s |
| --- | --- | --- |
| Parakeet TDT 0.6B v3 q4_k (default) | 9.6 % | 1.1 s CPU, 0.7 to 1.1 s GPU |
| Parakeet TDT 0.6B v3 q8_0 | 9.6 % | 2.0 s CPU |
| Whisper large-v3-turbo q5_0 | 11.5 % | 11.2 s CPU, about 2.5 s GPU |
| Whisper small | 19.2 % | 3.1 s CPU |

One recording, one voice, one machine. Treat it as a trend, not a benchmark. Your voice, mic and vocabulary will give
different numbers. How to measure and add models: [docs/models.md](docs/models.md).

## Use it

| Target | Start | Dictate |
| --- | --- | --- |
| Standalone (any app) | app menu › **Whisptastic** (or `whisptastic`) | text goes to the clipboard via the copy button |
| OpenCode | `opencode-voice` (instead of `opencode`, all arguments pass through) | **Meta+Space** or **Ctrl+Alt+V** |
| Aider | `aider-voice` (instead of `aider`) | **Meta+Space** or **Ctrl+Alt+V** |
| Pi | as usual, after `/reload` | `/voice`, **Meta+Space** or **Ctrl+Alt+V** |
| OMP | as usual, after a restart | `/voice-local`, **Meta+Space** or **Ctrl+Alt+V** |
| Claude Code | `claude-voice` (instead of `claude`) | **Meta+Space** or **Ctrl+Alt+V** |
| Codex | `codex-voice` (instead of `codex`) | **Meta+Space** or **Ctrl+Alt+V** |

Ctrl+Alt+V works in every terminal (xterm needs `metaSendsEscape: true`). Meta+Space (the Windows key) needs one hand, works where the terminal reports the
Meta key (tested in Konsole and WezTerm), `whisptastic --key-test` checks yours, and it can be changed in the settings. Words you want spelled your way go
into the **dictionary** in the settings, see [setup.md](docs/setup.md#dictionary).

In the Whisptastic window:

| Key | Does |
| --- | --- |
| **Space** | record, pause, continue |
| **Enter** | finish and transcribe |
| **Backspace** | throw the recording away |
| **P** | switch between standard and mini view |
| **S** | settings |
| **Esc** | close, nothing is inserted (from 30 s of audio it asks first) |

All keys, views and settings: [docs/usage.md](docs/usage.md).

## How it works

```
  you speak
     │
     ▼
 ┌──────────────────────────┐   both helpers run in bubblewrap sandboxes without network
 │ Whisptastic window       │──► pw-record ──► audio, in memory only
 │ (GTK 4 overlay)          │──► whisper.cpp (Parakeet or Whisper) ──► text
 └────────────┬─────────────┘
              │ private pipe: {"version":1,"text":"…"}
              ▼
 ┌──────────────────────────┐
 │ adapter of your agent    │   Claude Code, Codex, OpenCode, Aider: terminal relay, then external editor
 │                          │   Pi, OMP: extension, setEditorText()
 └────────────┬─────────────┘
              ▼
     draft in the input field, you press Enter
```

Every agent gets the text through its own official draft mechanism. Whisptastic never types text into your terminal and
never presses Enter.

## Roadmap

Planned, not supported yet. Each one gets an adapter and is only listed as supported after a real test:

- More agents: Gemini CLI, Cursor Agent CLI
- Dedicated adapters for local-model agents (Ollama, llama.cpp and similar) — today this works via OpenCode or Aider
  with a local model, or via the standalone window
- GPUs other than AMD (Vulkan on Intel and NVIDIA)
- More distributions tested with a real desktop, not only in containers

Ideas and requests are welcome as issues.

## Docs

- [docs/setup.md](docs/setup.md): install, per-agent setup, keys, update, uninstall
- [docs/usage.md](docs/usage.md): views, keys, Space modes, settings, microphones and Bluetooth
- [docs/models.md](docs/models.md): model catalog, how to add a model, how the numbers are measured
- [docs/security.md](docs/security.md): sandboxes, what stays where, accepted risks
- [docs/troubleshooting.md](docs/troubleshooting.md): common problems and fixes
- [docs/development.md](docs/development.md): tests, architecture, connecting another agent
- [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [THIRD_PARTY.md](THIRD_PARTY.md)

## Contributing

Bug reports, ideas and test reports are welcome as issues, in plain words. Code contributions are not accepted, see
[CONTRIBUTING.md](CONTRIBUTING.md). Security issues privately, see [SECURITY.md](SECURITY.md).

## License

[PolyForm Shield 1.0.0](LICENSE), © 2026 LabHali. Free to use, also at work and for paid projects. You may change it and
pass it on. You may not offer it, or anything built from it, as a product that competes with Whisptastic, paid or free.
Whisptastic is source-available, not open source in the OSI sense.

Whisptastic is an independent project, not affiliated with or endorsed by Anthropic, OpenAI, Google, or
the makers of OpenCode, Aider, Ollama, Pi, OMP or Herdr. Their names are only used to say what Whisptastic works with. See [LICENSE](LICENSE). whisper.cpp and the model weights are not bundled. `install.sh` downloads
them from the original source. Their licenses and the attribution for NVIDIA Parakeet (CC BY 4.0) are in
[THIRD_PARTY.md](THIRD_PARTY.md). The three error sounds in `sounds/` come unchanged from KDE's Ocean sound theme and stay
under CC BY-SA 4.0 (© 2023 Guilherme Marçal Silva), see [THIRD_PARTY.md](THIRD_PARTY.md).

Developed with the help of Claude Code (Anthropic) and Gemini (Google).
