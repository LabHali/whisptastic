# Troubleshooting

[README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Models](models.md) · [Security](security.md) · **Troubleshooting** · [Development](development.md)

First step for almost everything: `./install.sh --check`. It lists what is missing and changes nothing.

| Problem | Cause and fix |
| --- | --- |
| "Hardly any signal", red light in the mic test | mic muted (button or LED on the mic) or gain at zero |
| "No microphone found" | plug one in. `wpctl status` shows what PipeWire sees |
| Headset missing in the list | only the music profile is running, pick the Headset profile. "Microphone disabled in the system" means a WirePlumber rule blocks it, see [usage.md](usage.md#microphones-and-bluetooth) |
| "No recognition model installed" | run `./install.sh`, it downloads and verifies Parakeet |
| Slow, CPU at 100 % | GPU switched off in the settings or Vulkan build missing, see `./install.sh --check` |
| Window gets no focus | click it once (KWin focus stealing protection) |
| Ctrl+Alt+V does nothing | the Claude key binding is missing, or your terminal does not pass the key on, see [setup.md](setup.md#claude-code). Ctrl+G, `/voice` and `/voice-local` always work |
| Ctrl+G in Claude or Codex opens a normal editor or nothing | the agent was started with `claude` or `codex`, not with `claude-voice` or `codex-voice` |
| Claude's terminal stays empty while dictating | Claude runs in fullscreen mode, see [setup.md](setup.md#claude-code) |
| Pi asks to save the existing draft first | old extension still loaded, type `/reload` in Pi |
| Pi or OMP says "Shortcut already taken" | another extension uses Ctrl+Alt+V. Use `/voice` or `/voice-local`. After updating from before 1.7.0, run `./install.sh` once, it removes the old `herdr-voice.ts` |
| "A dictation window is already open." | only one Whisptastic runs at a time |
