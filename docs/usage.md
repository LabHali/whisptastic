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
| **Right Ctrl** | in the ready window without earlier segments: a short tap (< 250 ms) starts hands-free and the next single tap finishes and transcribes on release; shortcuts such as Ctrl+C leave it recording; holding from 250 ms on records until release and transcribes once locally (can be turned off in Settings) |
| **Enter** | starts hands-free, or finishes and transcribes |
| **Backspace** | discards the recording, also during transcription. From 30 s of audio: press twice within 2.5 s |
| **M** | next Space mode |
| **P** | standard ↔ mini (also the picture-in-picture button, in mini the arrows button) |
| **S** | settings (only while the mic is off) |
| **R** | insert the last dictation again (terminal agents only, see below) |
| **Esc** | close and discard. From 30 s of audio, during transcription too: press twice within 2.5 s. The × button asks the same way |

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
  and during **Right Ctrl** dictation (hold and hands-free tap), switching windows pauses without auto-transcribing so the microphone never stays open unseen.
- Max **15 minutes** per dictation. A hint shows 1 minute before. At 15:00 Whisptastic pauses and Enter transcribes.
  Paused recordings do not expire.
- If one segment fails (device unplugged, signal lost) only that segment is lost.
- After 2 s of almost no signal (below −72 dBFS) Whisptastic says so: mic muted or gain at zero?
- The draft is appended to text that is already in the input field, with a blank line in between.
- Text that would start with `/`, `!` or `#` gets `Dictation: ` in front, so dictated text never runs as a command.
- In `whisptastic-agent claude`, `codex-voice`, `opencode-voice` and `aider-voice` the window stays after Enter until the editor
  wrote the draft file (final display in the target program depends on the target reading that file back): "Inserting …"
  (usually a fraction of a second), "Waiting for <agent>" while the agent is busy or your own editor is open, a neutral
  note after 2 s and a red **Not taken** with the way out after 6 s. The keyboard is back in the terminal right away, so
  Esc no longer reaches the window: close it with × (the text still comes). On a red error, one Esc closes the agent's
  open dialog (OpenCode's command list, for example) and the window; nothing is inserted, and the dictation key named in
  the error inserts the text. An error closes after 30 s.
- In Pi and OMP the window closes at once after Enter; the extension then waits for the process to exit, checks that the
  session and input field have not changed (aborting if they did), inserts the draft without sending it, and confirms
  insertion in the chat. Ctrl+Z in the agent closes the window; a recording still running is discarded, a finished text
  is offered again by the next dictation key.
- **Last dictation again.** The relay of the terminal agents keeps the last dictated text in its memory (only there,
  see [security.md](security.md)). When a dictation went wrong in the agent (draft discarded, wrong prompt), open the
  window with the dictation key and press **R** (or the arrow button at the top in standard view) before you record anything: the same
  text goes into the agent's draft again, with all the usual waiting rules. It is gone when the session ends.
  Without the floating layer the window does not offer it.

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
| `right_ctrl_dictation` | `true`, `false` | `true`, Right Ctrl in the active dictation window (tap or hold from 250 ms) |
| `start_view` | `"studio"` (standard), `"pill"` (mini) | `"studio"` |
| `placement` | `"top"`, `"center"`, `"bottom"`, `"last"` | `"last"`, where you dragged it last |
| `position` | 0 to 1, horizontal centre as share of the screen width | `0.5` |
| `lift` | 0 to 1, bottom margin as share of the free height | 28 px above the panel |
| `ui_language` | `"auto"`, `"en"`, `"de"` | `"auto"`, follows the system |
| `error_sound` | `"off"`, `"bell"`, `"error"`, `"serious"` | `"serious"` (Error, distinct) |

The settings window also has a **mic test**: a level meter in traffic light colours. Green is good, amber too quiet,
red means no signal or clipping (from −0.5 dBFS). It stops after 30 s or when you close the window. Nothing is saved.
The **i** next to the model list explains each model. **Error sound** has a play button and an **i** that says when it
plays: a failed recording or dictation, or a text the agent did not take.

**Hardware** is closed when the window opens; its line shows the chosen hardware, the graphics card or the
processor. Open it to switch the graphics card on or off or to set the processor threads. The list
scrolls, so the window stays compact.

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
