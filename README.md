<p align="center">
  <img alt="whisptastic: local voice dictation for coding agents" src="docs/assets/banner.png" width="100%">
</p>

<p align="center">
  <a href="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/LabHali/whisptastic/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Platform" src="https://img.shields.io/badge/platform-Linux%20(Wayland)-blue?style=flat-square">
  <img alt="License" src="https://img.shields.io/badge/license-PolyForm%20Shield%201.0.0-green?style=flat-square">
</p>

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a></p>

## What it is

You talk faster than you type. Most dictation tools send your voice to a cloud service first.

Whisptastic records your voice, turns it into text **on your own machine** and drops the text into your coding agent
as an editable draft. You read it, fix it, press Enter yourself. Nothing is sent before that.

It works with **Claude Code**, **Codex**, **Pi** and **OMP** in a normal terminal session, and on its own as a
dictation window with a copy button. No terminal multiplexer needed.

## Features

- **Local only.** Recording and speech recognition run in sandboxes without network access. Audio is never saved to
  disk, it lives in a nameless file in memory.
- **Draft, never send.** Whisptastic only writes into the input field. Sending is always your own Enter.
- **Mic only when you ask.** The microphone starts only when you press Space, Enter or the record button, or run the
  level test in the settings. Never on its own.
- **Fast on a laptop.** Default model is NVIDIA Parakeet TDT 0.6B v3 via [whisper.cpp](https://github.com/ggml-org/whisper.cpp),
  on an AMD GPU (Vulkan) or on the CPU.
- **German and English**, also mixed in one sentence. The interface speaks both.
- **Floats over the chat.** A small overlay layer (KDE Plasma) with a big timer, a live waveform and a compact mini mode.
  The conversation behind it stays visible.
- **Checked model downloads.** Models come from a fixed catalog and are only installed after size and SHA256 match.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-en-light.png">
    <img alt="Whisptastic while recording: timer, waveform, record and done buttons" src="docs/screenshots/studio-en-dark.png" width="480">
  </picture>
</p>

## How well it recognises

Measured by me on my own laptop (AMD processor with integrated Radeon graphics), one speaker, 25 s of German speech with English tech
terms, on 21 Nov 2026:

| Model | Word error rate | Time for the 25 s |
| --- | --- | --- |
| Parakeet TDT 0.6B v3 q4_k (default) | 9.6 % | 1.1 s CPU, 0.7 to 1.1 s GPU |
| Parakeet TDT 0.6B v3 q8_0 | 9.6 % | 2.0 s CPU |
| Whisper large-v3-turbo q5_0 | 11.5 % | 11.2 s CPU, about 2.5 s GPU |
| Whisper small | 19.2 % | 3.1 s CPU |

One recording, one voice, one machine. Treat it as a trend, not a benchmark. Your voice, mic and vocabulary will give
different numbers. How to measure and add models: [docs/models.md](docs/models.md).

## Quick start

### Requirements

- Linux with Wayland and PipeWire. Developed and tested on **Fedora 44 with KDE Plasma 6**. Other setups are untested.
  Without `gtk4-layer-shell` Whisptastic opens as a normal window.
- GPU optional. Only **AMD** cards (Mesa RADV, Vulkan) are used. Everything else runs on the CPU.
- At least one of: Claude Code, Codex, Pi, OMP. Or none, then you use the standalone window.

### Install

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake gcc-c++
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # optional, AMD GPU

git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check   # shows what is missing, changes nothing
./install.sh           # builds whisper.cpp, downloads and verifies the model, sets everything up
```

`install.sh` is safe to run again. It never edits your Claude or WezTerm config, and Herdr's only with `--herdr` or
when it moves an existing Whisptastic binding to the new path (with backup). What it cannot do for you it prints as `TODO`. Details per agent: [docs/setup.md](docs/setup.md).

### Use it

| Agent | Start | Dictate |
| --- | --- | --- |
| Claude Code | `claude-voice` (instead of `claude`, all arguments pass through) | **Ctrl+G** or **Ctrl+Alt+V** |
| Codex | `codex-voice` (instead of `codex`) | **Ctrl+G** |
| Pi | as usual, after `/reload` | **Ctrl+Alt+V** or `/voice` |
| OMP | as usual, after a restart | **Ctrl+Alt+V** or `/voice-local` |
| none | app menu › **Whisptastic** | text goes to the clipboard via the copy button |

In the Whisptastic window:

| Key | Does |
| --- | --- |
| **Space** | record, pause, continue |
| **Enter** | finish and transcribe |
| **Backspace** | throw the recording away |
| **P** | switch between standard and mini view |
| **S** | settings |
| **Esc** | close, nothing is inserted |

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
 │ adapter of your agent    │   Claude Code, Codex: external editor ($VISUAL)
 │                          │   Pi, OMP: extension, setEditorText()
 └────────────┬─────────────┘
              ▼
     draft in the input field, you press Enter
```

Every agent gets the text through its own official draft mechanism. Whisptastic never types text into your terminal and
never presses Enter.

## Docs

- [docs/setup.md](docs/setup.md): install, per-agent setup, Herdr option, update, uninstall
- [docs/usage.md](docs/usage.md): views, keys, Space modes, settings, microphones and Bluetooth
- [docs/models.md](docs/models.md): model catalog, how to add a model, how I measure
- [docs/security.md](docs/security.md): sandboxes, what stays where, accepted risks
- [docs/troubleshooting.md](docs/troubleshooting.md): common problems and fixes
- [docs/development.md](docs/development.md): tests, architecture, connecting another agent
- [CHANGELOG.md](CHANGELOG.md) (German), [SECURITY.md](SECURITY.md), [THIRD_PARTY.md](THIRD_PARTY.md)

## Contributing

Issues and pull requests are welcome. Please run the tests first, see [docs/development.md](docs/development.md).
Security issues privately, see [SECURITY.md](SECURITY.md).

## License

PolyForm Shield 1.0.0, © 2026 LabHali. See [LICENSE](LICENSE). whisper.cpp and the model weights are not bundled. `install.sh` downloads
them from the original source. Their licenses and the attribution for NVIDIA Parakeet (CC BY 4.0) are in
[THIRD_PARTY.md](THIRD_PARTY.md).
