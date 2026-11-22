# Whisptastic – local dictation for HerdR

**English** · [Deutsch](README.de.md)

[![Tests](https://github.com/LabHali/whisptastic/actions/workflows/tests.yml/badge.svg)](https://github.com/LabHali/whisptastic/actions/workflows/tests.yml)

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/studio-en-light.png">
    <img alt="Whisptastic while recording: timer, waveform, record and done buttons" src="docs/screenshots/studio-en-dark.png" width="480">
  </picture>
</p>

Whisptastic is a dictation overlay for Pi, OMP and Claude Code in HerdR (Fedora, KDE Plasma, Wayland). You speak,
Whisptastic recognises the text **on your own computer** and puts it into the chat as an **editable draft**.

Promises the code keeps and the tests check:

- **Audio stays local.** Recording and recognition run in sandboxes without network access. Audio only exists as a
  nameless file in memory.
- **Never sends on its own.** Whisptastic only inserts a draft. Only your own Enter in the chat sends it.
- **Microphone only on explicit action.** It runs only after Space/Enter in Whisptastic or after "Test" in the settings.

Why local: your voice is biometric data and says more about you than the text. Whisptastic keeps the recording on your
machine. What you then send to a chat service is the text you have read and chosen to send, and it works the same with
harnesses that run local language models.

As of 22 Nov 2026 · whisper.cpp v1.9.5 · default model Parakeet TDT 0.6B v3 (q4_k) on the graphics card.

---

## 1. Set up on a new machine

Requirements: Fedora with KDE Plasma (Wayland), PipeWire. Graphics card optional; supported is **AMD** (Mesa RADV).
Without an AMD card Whisptastic runs on the processor.

**Step 1 – Download.**

```sh
git clone https://github.com/LabHali/whisptastic.git
```

Do not copy models from another machine; the install script downloads and verifies them.

**Step 2 – Install packages** (once, needs `sudo`):

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake gcc-c++
# for the graphics card (recommended with AMD):
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers
# only for the integration tests:
sudo dnf install espeak-ng ffmpeg
```

**Step 3 – Check and install:**

```sh
cd whisptastic
./install.sh --check   # only shows what is missing; changes nothing
./install.sh           # sets everything up; running it again is safe
```

The script:

- checks the packages;
- copies the program files to `~/.local/share/herdr-voice/`;
- fetches whisper.cpp **v1.9.5** into `~/.local/src/whisper.cpp` and builds it for the processor (`build/`) and, if
  possible, for the graphics card (`build-vulkan/`);
- downloads the default model (Parakeet q4_k), and with `--model <id>` further models from `models.json`, into an empty
  folder, checks **size and SHA256** and only then moves it read-only (`444`) into place;
- installs launcher, icon and menu entry with this machine's paths;
- creates the Pi/OMP extensions if Pi or OMP are installed;
- runs the tests.

If a checksum differs or `models.json` is broken, it stops and uses none of it. The app itself checks the size against
the catalog on every start (free, catches partial copies); the SHA256 is checked by `install.sh` and
`./install.sh --check`.

**Step 4 – Add two entries by hand.** The script deliberately does not overwrite existing configuration and reports
these as `TODO`.

- `~/.claude/keybindings.json`, in the `Chat` context:
  ```json
  {
    "$schema": "https://json.schemastore.org/claude-code-keybindings.json",
    "bindings": [
      { "context": "Chat",
        "bindings": { "ctrl+g": "chat:externalEditor", "ctrl+x ctrl+e": "chat:externalEditor",
                      "ctrl+alt+v": "chat:externalEditor" } }
    ]
  }
  ```
- WezTerm (`~/.config/wezterm/wezterm.lua`), in the `keys` list. The line only sends a key sequence, no Enter:
  ```lua
  { key = 'v', mods = 'CTRL|ALT', action = act.SendString '\x1b[118;7u' },
  ```

**Step 5 – Reload.** In Pi type `/reload`, restart OMP, start Claude with `claude-voice` from now on. Afterwards
`./install.sh --check` reports that Whisptastic is fully set up.

**Step 6 – Quick test.** Open Whisptastic (see below), press **S**, choose "Test" and speak. The level bar must turn green.

---

## 2. Usage

**Open:**

| Where | How |
|---|---|
| Pi / OMP | in an idle chat **Ctrl+Alt+V**, or `/voice` (Pi) / `/voice-local` (OMP) |
| Claude Code | start Claude with `claude-voice` (arguments such as `--resume` are passed on), then **Ctrl+Alt+V**; fallback **Ctrl+G** |
| Without a harness | application menu › **Whisptastic**. The text appears in a preview and only goes to the clipboard via the copy button |

**View:** Whisptastic floats as a layer above the chat (KDE overlay layer via `gtk4-layer-shell`), without a taskbar
entry. The chat behind it stays visible.

- **Standard** (`studio` in the code): large timer, live dot (pulses once sound arrives), waveform, footer with keys and
  two round buttons: record (red dot) or pause, and **Done** (check mark).
- **Mini** (`pill` in the code): compact bar with timer, waveform, record/pause and done.

  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/mini-en-light.png">
    <img alt="Whisptastic mini view" src="docs/screenshots/mini-en-dark.png" width="460">
  </picture>

  On an error or a warning (silent microphone, fallback microphone, time left, confirmation) Whisptastic switches to the
  standard view by itself.
- Settings › **Controls**: **View on open** (`start_view`: `studio`/`pill`, default Standard) and **Position**
  (`placement`: `top` top centre, `center` screen centre, `bottom` bottom centre, `last` last position, default).
  Dragging the window away from top or bottom switches to last position; the spot is remembered for the next start.
- **Move**: click a free area (the hand closes) and drag in any direction. The position is saved (`position`, `lift`)
  and kept within the area between the panels.
- **Light/dark** follows the system setting, also while Whisptastic is open.
- Without `gtk4-layer-shell` a normal window with the same interface opens.
- **Claude stays visible** (measured on 22 Nov 2026 with Claude Code 2.1.328):
  - **Classic mode** (default, without `"tui": "fullscreen"`), any terminal: for the external editor Claude switches to
    an empty alternate screen; `claude-editor` switches back to the conversation during dictation (`ESC[?1049l`) and
    returns before handing over. None of this reaches Claude's input.
  - **Fullscreen mode** (`"tui": "fullscreen"`): Claude clears its screen before the editor (`ESC[2J`), so without help
    the terminal stays empty while Whisptastic is open.
  - **With Herdr** (both modes): `./install.sh --herdr` maps Ctrl+Alt+V to `claude-editor --overlay` (with a backup of
    the config). Whisptastic opens without touching Claude. Only when the text is ready, **just Ctrl+G** goes to exactly
    that pane, and Claude's editor call takes the text as a draft. In between the text sits in
    `$XDG_RUNTIME_DIR/whisptastic-pending/` (0700/0600, written atomically, accepted only within 15 s of the own
    Ctrl+G). No text and no Enter go to the terminal. In Pi, OMP or a shell, Ctrl+Alt+V is passed through unchanged.

**Keys in Whisptastic:**

| Key | Effect |
|---|---|
| **Space** | depends on the mode (see below); starts on key-down |
| **Enter** | starts hands-free or finishes the recording and transcribes |
| **Backspace** | discards the recording, also during transcription; from 30 s of audio press twice (within 2.5 s) |
| **M** | switch the Space mode |
| **P** / picture-in-picture icon top right, in Mini the outward arrows | Standard ↔ Mini |
| **S** / gear | settings (only with the microphone off; the layer steps aside meanwhile) |
| Microphone chip | menu with all microphones, check mark on the chosen one; "Level test and settings …" at the bottom. Switching only between recordings |
| **Esc** / × | close and discard |

**Space modes** (top of the window, saved; named after what Space does):

- **Space pauses** (default): Space starts, Space pauses, Space continues, only Enter transcribes.
- **Space finishes**: Space starts, a second Space finishes and transcribes.
- **Hold Space**: hold Space to speak, release pauses, Enter transcribes.

**Interface language:** Settings › General › Language: *Automatic* (follows the system), *English* or *Deutsch*. Applies
at once, also to error messages and the hints in Pi/OMP. Saved as `ui_language`.

**Everyday behaviour:**

- The live dot only pulses once sound really arrives (the recorder needs about 0.2 s). Speak from then on.
- In the first 0.4 s after the window opens, keys are ignored, so a space still being typed into the terminal does not
  start the microphone.
- **Switching windows**: recording (pause/finish modes) and transcription continue in the background and the draft
  still arrives. The live dot stays visible above the chat. In **Hold** mode switching windows pauses at once, because
  releasing means "off".
- The clock shows the total length. At most **15 minutes** per dictation: a hint 1 minute before, at 15 minutes
  Whisptastic pauses and Enter transcribes. Paused recordings do not expire.
- If a segment fails (device disconnected, signal lost), **only that segment** is lost. Earlier ones remain.
- After 2 s of almost no signal (below −72 dBFS): "Hardly any signal · microphone muted or gain at zero?".
- The draft is appended to existing text in the input (with a blank line in between), as often as you like.
- Text recognised as starting with `/`, `!` or `#` gets "Dictation: " in front, so spoken text is never run as a command.

---

## 3. Settings

Open with **S** or the gear. Changes apply at once and are saved in `~/.config/herdr-voice/settings.json` (mode `600`).
Invalid values are ignored and the default applies.

| Field | Values | Default |
|---|---|---|
| `microphone` | `"auto"` or a PipeWire node name | `"auto"` = system default from the KDE sound settings |
| `model` | file name from the fixed catalog (see section 5) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` |
| `gpu` | `true` / `false` | `true` (falls back to the processor without a suitable card) |
| `threads` | 1–64 (limited to the core count) | 4; only used without the graphics card |
| `space_mode` | `"pause"`, `"tap"`, `"hold"` | `"pause"` |
| `position` | 0–1, horizontal centre of the layer as a share of the screen width | `0.5` |
| `lift` | 0–1, bottom margin as a share of the free height | 28 px above the panel |
| `ui_language` | `"auto"`, `"en"`, `"de"` | `"auto"` |
| `start_view` | `"studio"` (Standard), `"pill"` (Mini) | `"studio"` |
| `placement` | `"top"`, `"center"`, `"bottom"`, `"last"` | `"last"` (where the window was last dragged to) |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/settings-en-light.png">
    <img alt="Whisptastic settings window" src="docs/screenshots/settings-en-dark.png" width="460">
  </picture>
</p>

The settings window is organised like the system settings (Input, Recognition, Controls, General) and offers:

- a **microphone test** as a level meter in traffic-light colours: green = good, amber = too quiet, red = no signal or
  clipping from −0.5 dBFS. It ends after 30 s or on closing; nothing is saved;
- the model choice with an **i** button that briefly describes each model;
- the graphics-card switch; the core count only appears when the graphics card is off.

---

## 4. Microphones and Bluetooth

- Whisptastic reads the device list fresh from PipeWire on every start, in the settings window every 2 s. Only metadata
  is read (`pw-dump`), no sound. New devices appear without a restart.
- The **system names** are shown as in the KDE sound settings, with the connection type, e.g.
  "USB Microphone Analog Stereo · USB" or "Ryzen HD Audio Controller Digital Microphone · Internal".
- **Automatic** follows the system default (`default.audio.source`). Without one, the device with the highest system
  priority is used.
- If a **fixed** device is not connected, Whisptastic uses the system default and says so clearly next to the timer.
- **Bluetooth headsets** appear once they offer a microphone (profile "Headset"/HFP). If only the music profile (A2DP)
  runs, the settings window shows how to switch. If the voice profile is blocked in the system, it says
  "Microphone disabled in the system".
- Some systems block the voice profile on purpose with a WirePlumber rule (e.g. because of noise in some headsets'
  music stream). Whisptastic detects this, shows the hint and uses another microphone. Tested with Bluetooth headphones.

---

## 5. Speech recognition and performance

**Models.** The only source is the catalog `models.json` (file, download address, SHA256 from the Hugging Face LFS
metadata, size, measurements). Only catalog entries whose file lies in `~/.local/src/whisper.cpp/models/` with exactly
the catalog size can be selected; every installed model appears in the settings automatically.

```sh
./install.sh --list-models                 # catalog and what is installed
./install.sh --model whisper-turbo         # download another model, only with a matching SHA256
```

| ID | File | Size | Word error rate (measurement below) | In the interface |
|---|---|---|---|---|
| `parakeet-compact` (default) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` | 416 MB | 9.6 % | "Compact (recommended)" |
| `parakeet-precise` | `ggml-parakeet-tdt-0.6b-v3-q8_0.bin` | 669 MB | 9.6 % | "Precise" |
| `whisper-turbo` | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | 11.5 % | "Whisper Turbo" |
| `whisper-medium` | `ggml-medium-q5_0.bin` | 539 MB | not measured | "Whisper Medium" |
| `whisper-small` | `ggml-small.bin` | 488 MB | 19.2 % | "Whisper Small" |
| `whisper-base` | `ggml-base.bin` | 148 MB | not measured | "Whisper Base" |

**How models are added, every catalog field, the measuring method and a market overview: [MODELS.md](MODELS.md).**

**Measurement** (laptop, AMD processor with integrated Radeon graphics, one real speaker, 25 s of German with English technical terms):

| Model | Word errors | Time |
|---|---|---|
| Parakeet q4_k | 9.6 % | 1.1 s processor, about 0.7–1.1 s graphics card |
| Parakeet q8_0 | 9.6 % | 2.0 s processor |
| Whisper large-v3-turbo q5_0 | 11.5 % | 11.2 s processor, about 2.5 s graphics card |
| Whisper small | 19.2 % | 3.1 s processor |

For 5 minutes of speech Parakeet needs 13.7 s on the graphics card and only 4 s of processor time; on the processor
alone it takes 37 s with 286 s of processor time. This is one recording of one speaker, a trend rather than a verdict.
Parakeet recognises German and English, also mixed in one sentence. The language option `/voice en|auto` only affects
Whisper.

**Graphics card.** Whisptastic picks the **AMD** card with the most video memory. If a run on the graphics card fails
(e.g. after a Mesa update), Whisptastic repeats it once on the processor. The recording is kept until the text is
checked.

---

## 6. Security and privacy

**Sandboxes (bubblewrap):**

- **Recognition:** own network, PID and user namespace, `--new-session`, no home directory, no Wayland, D-Bus or
  PipeWire access. Only the program, libraries and model are readable. With the graphics card: only the render node
  (`/dev/dri/renderD*`, never `card*`), `/usr/lib64`, the Radeon driver and the matching sysfs branch, all read-only.
  The shader cache is off; there is no writable path on disk.
- **Recorder (`pw-record`):** no network, no devices (`/dev/snd` missing). The only way out is the local PipeWire
  socket. coreutils' `libstdbuf` is mounted read-only as well, so `pw-record` writes unbuffered.
- **Limits:** every helper process has a file size limit (`prlimit`: recorder 15 min + 4 MB, recognition 16 MB) and a
  watchdog (recorder 15:02, recognition 600 s). If Whisptastic crashes, they die with it (`--die-with-parent`).

**Data:**

- **Network only during setup.** Dictation never uses the network. Only `install.sh` downloads whisper.cpp from GitHub
  and models from Hugging Face once; like any download, these providers see your IP address.
- Audio, diagnostics and transcript only live in nameless `0600` files (`O_TMPFILE`) in memory under
  `$XDG_RUNTIME_DIR`. They disappear at the latest when the process ends. No logs with transcripts.
- Whisptastic itself is "not dumpable": other programs cannot read its memory and files via `/proc`.
- Live level and microphone test read the same recording; there is no second microphone access.
- Hand-over runs through a private pipe as JSON `{"version":1,"text":"…"}`. Pi and OMP insert the text with
  `ctx.ui.setEditorText()`, Claude Code reads it via its external editor. Sending is always your own key press.
- `claude-editor` discards keys typed into the Claude terminal during dictation (`tcflush`), so a buffered Enter sends
  nothing.
- Device names are shown without control and bidi characters, so no device can pose as another.
- HerdR's `agent.prompt`/`pane.send_text` write text **and Enter** and do not check the session state, so Whisptastic
  does not use them.
- Claude Code's built-in `/voice` uploads audio ([Anthropic docs](https://code.claude.com/docs/en/voice-dictation)). It is
  **not** enabled and must not be.

**Accepted residual risks:**

- Through the PipeWire socket the recorder can reach the whole audio system. PipeWire runs in legacy access mode, and
  restricting it would affect every program.
- Programs of the same user are inside the trust boundary. Helper processes are "dumpable" again after `exec`; their
  audio file descriptors would be readable for such programs via `/proc/<pid>/fd`.
- Claude's prompt file is a **named** file because of Claude's interface. It lives with mode `0600` in a private folder
  in memory and is deleted on close. `claude-voice` removes orphaned folders on the next start, only if no process
  holds their lock (`flock`).
- Graphics access adds the amdgpu kernel driver to the attack surface. Keep kernel and Mesa up to date.
- Without a harness: selecting text in the preview sets the Wayland primary selection. Whether Klipper stores it is not
  verified. The copy button sets Klipper's "password" hint and clears the clipboard after 45 s.

Security reports: see [SECURITY.md](SECURITY.md).

---

## 7. Troubleshooting

| Message / problem | Cause and fix |
|---|---|
| "Hardly any signal · microphone muted …" or test "No signal · muted …", red light | microphone muted (e.g. button or LED on the microphone) or gain at zero |
| "No microphone found" | connect a device; `wpctl status` shows what PipeWire sees |
| Headset missing from the list | only the music profile running? Choose profile "Headset". "Microphone disabled in the system": WirePlumber block, see section 4 |
| "No recognition model installed" | run `./install.sh` (downloads and verifies Parakeet) |
| Slow, processor fully loaded | graphics card off or Vulkan build missing: `./install.sh --check` |
| Window gets no focus | click it once (KWin focus protection) |
| Ctrl+Alt+V does nothing | WezTerm line or Claude key binding missing (section 1, step 4). Fallbacks: `/voice`, `/voice-local`, Ctrl+G |
| Pi says to save the existing draft first | old version in memory: `/reload` in Pi |
| "A dictation window is already open." | only one Whisptastic may run at a time |

---

## 8. Tests

```sh
cd ~/.local/share/herdr-voice
/usr/bin/python3 -B -m unittest -v                      # 140 unit tests, no microphone
VOICE_INTEGRATION=1 /usr/bin/python3 -B -m unittest -v  # + real recognition with eSpeak (Whisper, Parakeet CPU and GPU)
./install.sh --check                                    # check the setup
```

On every push the unit tests run on GitHub (`.github/workflows/tests.yml`): Fedora 44 in a container, GTK on a headless
Wayland compositor (weston), without microphone and without models.

They cover Space modes, key-down start, reset with confirmation, start-up guard; focus loss; failed segments, signal
loss, the 15-minute limit; GPU-to-CPU fallback and file size limits; level meter and mute detection; the device list
(system names, USB, internal, Bluetooth states, fallback, hostile device names); graphics card choice; settings
validation, placement and views; and the sandbox layout.

---

## 9. Architecture (for extensions)

| File | Purpose |
|---|---|
| `i18n.py` | all visible texts in English and German, language choice |
| `voice.py` | overlay layer (Standard/Mini, position), key state machine, level display (`LevelMeter`) |
| `settings_window.py` | settings window, microphone test |
| `backend.py` | recording, sandboxes, device list, model choice, graphics card |
| `voice.css`, `whisptastic.svg`, `whisptastic-mark.svg`, `icons/` | design (light/dark), app icon, mark, symbolic icons |
| `harness.mjs` | shared Pi/OMP adapter (`registerVoice`) |
| `claude-editor`, `bin/claude-voice` | Claude Code integration via the external editor |
| `bin/herdr-voice` | launcher (preloads `gtk4-layer-shell`) |
| `install.sh` | setup and checks |
| `test_voice.py`, `.github/workflows/tests.yml` | tests, CI |

**Connecting a new chat application:** a thin adapter starts `~/.local/bin/herdr-voice --host <name>` with private
stdin/stdout pipes.

- Stdin stays open without data. If it closes, Whisptastic aborts.
- On success `{"version":1,"text":"…"}` comes back once.
- The adapter checks that its original session still exists and takes the text **only as a draft**.
- Allowed `--host` names are in `voice.py` (`main`).

A new AI model in an already connected harness needs no adapter.

Tested versions: Pi 1.6.0, OMP 19.0.1, Claude Code 2.1.328, HerdR 0.9.5, Fedora 44, KDE Plasma 6, PipeWire 1.6.11,
WirePlumber 0.5.19.

---

## 10. Uninstall

1. Close Whisptastic.
2. Delete `~/.local/share/herdr-voice/`.
3. Delete these files: `~/.local/bin/herdr-voice`, `~/.local/bin/claude-voice`,
   `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`,
   `~/.pi/agent/extensions/herdr-voice.ts`, `~/.omp/agent/extensions/herdr-voice.ts`, `~/.config/herdr-voice/`.
4. Optionally delete `~/.local/src/whisper.cpp/`.
5. Remove the `ctrl+alt+v` entry from `~/.claude/keybindings.json` and the WezTerm line.
6. `/reload` in Pi, restart OMP and Claude.

Messages already sent stay in the harnesses' normal session history.

---

## License

Whisptastic: PolyForm Shield 1.0.0, © 2026 LabHali (see [LICENSE](LICENSE)). Third-party components such as whisper.cpp and
NVIDIA's Parakeet weights are not bundled but downloaded from their original source during setup; their licenses and the
required attribution are in [THIRD_PARTY.md](THIRD_PARTY.md).
