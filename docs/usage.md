# Usage

[README](../README.md) · [Setup](setup.md) · **Usage** · [Models](models.md) · [Security](security.md) · [Troubleshooting](troubleshooting.md) · [Development](development.md)

## Views

Whisptastic floats as an overlay layer above the chat (`gtk4-layer-shell`, tested on KDE Plasma, other layer-shell desktops
such as Sway or Hyprland untested), without a taskbar entry. Elsewhere, for example on GNOME, it opens as a normal window with the same
interface.

- **Standard**: big timer, live dot, waveform, key hints, record/pause and done buttons.
- **Mini**: one compact bar with timer, waveform, record/pause and done.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="screenshots/mini-en-light.png">
    <img alt="Whisptastic mini view" src="screenshots/mini-en-dark.png" width="460">
  </picture>
</p>

On an error or warning (silent mic, fallback mic, time almost up, confirmation) Whisptastic switches to the standard
view by itself. Light and dark follow the system, also while the window is open (GTK 4.20 or newer).

**Moving it:** grab any free area and drag. The spot is saved and kept between the panels.

## Keys

| Key | Does |
| --- | --- |
| **Space** | depends on the Space mode (below), reacts on key down |
| **Enter** | starts hands-free, or finishes and transcribes |
| **Backspace** | discards the recording, also during transcription. From 30 s of audio: press twice within 2.5 s |
| **M** | next Space mode |
| **P** | standard ↔ mini (also the picture-in-picture button, in mini the arrows button) |
| **S** | settings (only while the mic is off) |
| **Esc** | close and discard |

The mic chip at the top opens a menu with all microphones. Switching works between recordings.

### Space modes

Shown at the top of the window, saved for next time.

- **Space pauses** (default): Space starts, Space pauses, Space continues. Only Enter transcribes.
- **Space finishes**: Space starts, the second Space finishes and transcribes.
- **Hold Space**: talk while holding Space, release pauses, Enter transcribes.

## Everyday behaviour

- The live dot pulses once sound really arrives, about 0.2 s after the start. Talk from then on.
- Keys are ignored for 0.4 s after the window opens, so a Space still being typed into the terminal does not start the mic.
- Switching to another window: recording and transcription go on and the draft still arrives. In **Hold Space** mode
  switching windows pauses, because releasing means stop.
- Max **15 minutes** per dictation. A hint shows 1 minute before. At 15:00 Whisptastic pauses and Enter transcribes.
  Paused recordings do not expire.
- If one segment fails (device unplugged, signal lost) only that segment is lost.
- After 2 s of almost no signal (below −72 dBFS) Whisptastic says so: mic muted or gain at zero?
- The draft is appended to text that is already in the input field, with a blank line in between.
- Text that would start with `/`, `!` or `#` gets `Dictation: ` in front, so dictated text never runs as a command.

## Settings

Open with **S** or the gear. Changes apply at once and are saved to `~/.config/whisptastic/settings.json` (mode 600).
Invalid values are ignored, the default applies.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="screenshots/settings-en-light.png">
    <img alt="Whisptastic settings window" src="screenshots/settings-en-dark.png" width="460">
  </picture>
</p>

| Field | Values | Default |
| --- | --- | --- |
| `microphone` | `"auto"` or a PipeWire node name | `"auto"`, the system default microphone |
| `model` | file name from the catalog, see [models.md](models.md) | `ggml-parakeet-tdt-0.6b-v3-q4_k.bin` |
| `gpu` | `true`, `false` | `true`, falls back to the CPU without a suitable card |
| `threads` | 1 to 64, capped at the usable CPU threads | `4`, only used without GPU |
| `space_mode` | `"pause"`, `"tap"`, `"hold"` | `"pause"` |
| `start_view` | `"studio"` (standard), `"pill"` (mini) | `"studio"` |
| `placement` | `"top"`, `"center"`, `"bottom"`, `"last"` | `"last"`, where you dragged it last |
| `position` | 0 to 1, horizontal centre as share of the screen width | `0.5` |
| `lift` | 0 to 1, bottom margin as share of the free height | 28 px above the panel |
| `ui_language` | `"auto"`, `"en"`, `"de"` | `"auto"`, follows the system |

The settings window also has a **mic test**: a level meter in traffic light colours. Green is good, amber too quiet,
red means no signal or clipping (from −0.5 dBFS). It stops after 30 s or when you close the window. Nothing is saved.
The **i** next to the model list explains each model.

## Microphones and Bluetooth

- The device list comes fresh from PipeWire on every start, in the settings every 2 s. Only metadata is read
  (`pw-dump`), no sound.
- Names are shown like in the system sound settings, with the connection type, for example
  `USB Microphone Analog Stereo · USB`.
- **Automatic** follows the system default (`default.audio.source`). Without one, the device with the highest priority wins.
- If a fixed device is missing, Whisptastic uses the system default and says so next to the timer.
- **Bluetooth headsets** show up once they offer a mic (profile Headset/HFP). If only the music profile (A2DP) runs, the
  settings tell you how to switch. If a WirePlumber rule blocks the headset profile on purpose, Whisptastic says
  "Microphone disabled in the system" and uses another mic. Tested with one Bluetooth headset.
