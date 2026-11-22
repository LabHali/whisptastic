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
| Ctrl+Alt+V does nothing | the agent was started with `claude` or `codex` instead of `claude-voice` or `codex-voice`, or your desktop or terminal takes the key, see [setup.md](setup.md#dictation-key). In Pi and OMP `/voice` and `/voice-local` always work |
| Meta+Space types a space or does nothing | run `whisptastic --key-test` in that terminal, it names the cause and the fix. Common causes: the terminal does not report the Meta key (GNOME Terminal, xterm, WezTerm until you set `config.enable_kitty_keyboard = true` in `wezterm.lua`) or the desktop uses it (GNOME: input source). Use Ctrl+Alt+V or pick another key in the settings, see [setup.md](setup.md#dictation-key). Pi and OMP need `/reload` or a restart after a key change |
| A dictionary word is still spelled wrong | with Parakeet a word alone does nothing, add `heard -> Word`. Settings › Dictionary shows ignored lines |
| Ctrl+Alt+V opens an editor in Claude | the session was started before 1.10.0. Start it again with `claude-voice` |
| "The agent did not take the text" | a dialog was open in the agent. Close it and press the dictation key again, the text is offered again for 10 minutes |
| Pi asks to save the existing draft first | old extension still loaded, type `/reload` in Pi |
| Pi or OMP says "Shortcut already taken" | another extension uses Ctrl+Alt+V or your extra key. Use `/voice` or `/voice-local`. After updating from before 1.7.0, run `./install.sh` once, it removes the old `herdr-voice.ts` |
| "A dictation window is already open." | only one Whisptastic runs at a time |
