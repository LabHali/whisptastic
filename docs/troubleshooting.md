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
| Ctrl+Alt+V does nothing | the agent was started with `claude`, `codex`, `opencode`, `aider` or `agy` instead of its launcher (`whisptastic-agent claude`, `codex-voice`, `opencode-voice`, `aider-voice`, `agy-voice`, or `pi-voice` when Pi runs without its extension), or your desktop or terminal takes the key, see [setup.md](setup.md#dictation-key). A restarted session counts too: `claude --resume` runs without the relay, start it as `whisptastic-agent claude --resume`. `whisptastic --key-test` run in the shell of the pane says when that shell has no relay (it cannot see other panes). In Pi and OMP `/voice` and `/voice-local` always work |
| Meta+Space types a space or does nothing | run `whisptastic --key-test` in that terminal, it names the cause and the fix. Common causes: the terminal does not report the Meta key (GNOME Terminal, xterm, WezTerm until you set `config.enable_kitty_keyboard = true` in `wezterm.lua`) or the desktop uses it (GNOME: input source). The test also tells you when the shell has no relay: a key that arrives there still does nothing in an agent started with `claude` instead of `whisptastic-agent claude`. Aider does not turn on the kitty keyboard protocol, there it only arrives in Konsole. Use Ctrl+Alt+V or pick another key in the settings, see [setup.md](setup.md#dictation-key). Pi and OMP need `/reload` or a restart after a key change |
| A dictionary word is still spelled wrong | with Parakeet a word alone does nothing, add `heard -> Word`. Settings › Dictionary shows ignored lines |
| Ctrl+Alt+V opens an editor in Claude | the session was started before 1.10.0. Start it again with `whisptastic-agent claude` |
| "Not taken" in the window (or as a desktop notification after you closed it) | a dialog was open in the agent. Esc closes the dialog and the window, nothing is inserted. Then press the dictation key: it inserts the text, for 10 minutes |
| "Waiting for Aider" | Aider is answering, running a program or asking a yes/no question. The text goes into the draft as soon as Aider shows its prompt again (waits up to 10 minutes, then the next dictation key offers it again), answer the question first. × closes the window, the text still comes |
| The clipboard was pasted into OpenCode instead of a dictation | OpenCode pastes on Ctrl+V. Pressing Ctrl+Alt+V very quickly can let go of Alt first, then the terminal sends Ctrl+V. Use Meta+Space, or hold Ctrl+Alt until V is down |
| No error sound | check Settings › Error sound (not Off) and that `pw-play` exists (`/usr/bin/pw-play`, PipeWire) |
| Pi asks to save the existing draft first | old extension still loaded, type `/reload` in Pi |
| Pi or OMP says "Shortcut already taken" | another extension uses Ctrl+Alt+V or your extra key. Use `/voice` or `/voice-local`. After updating from before 1.7.0, run `./install.sh` once, it removes the old `herdr-voice.ts` |
| "A dictation window is already open." | only one Whisptastic runs at a time |
| `PyGIDeprecationWarning: GLib.unix_signal_add_full is deprecated` | known upstream bug in PyGObject 3.56.3 (triggered inside `gi/overrides/GLib.py` on any `GLib` import, not in Whisptastic — Whisptastic already calls `GLibUnix.signal_add`). Reproduce without Whisptastic: `python3 -W error::DeprecationWarning -c "from gi.repository import GLib"`. Harmless; no warning filter is added so real warnings stay visible |
