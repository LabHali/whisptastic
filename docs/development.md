# Development

[README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Models](models.md) · [Security](security.md) · [Troubleshooting](troubleshooting.md) · **Development**

## Tests

```sh
/usr/bin/python3 -B -m unittest -v                      # unit tests, no mic, no model needed
VOICE_INTEGRATION=1 /usr/bin/python3 -B -m unittest -v  # plus real recognition with eSpeak (Whisper, Parakeet CPU and GPU)
./install.sh --check                                    # check the installation
```

GitHub runs the unit tests only on pushes ([tests.yml](../.github/workflows/tests.yml)): Fedora 44, Debian 13,
Ubuntu 24.04 and Arch Linux, each in a container, GTK on a headless Wayland compositor (weston), no mic, no models, no
network from the tests. The same job runs `bash -n` on `install.sh` and all eight launchers in `bin/`, checks the
JavaScript harness, and validates the model catalog; a syntax error in any launcher fails the job.

Covered: Space modes, start on key down, discard with confirmation, start-up guard, focus loss, failed segments, signal
loss, the 15 minute limit, GPU to CPU fallback, file size limits, level meter and mute detection, the device list
(system names, USB, internal, Bluetooth states, fallback, hostile device names), GPU choice, settings validation,
placement and views, the sandbox layout, the terminal relay (key detection, pass-through, Enter guard, pending text)
and the draft hand-over of the terminal agents.

## Files

| File | Purpose |
| --- | --- |
| `voice.py` | overlay window (standard and mini, position), key state machine, level display |
| `settings_window.py` | settings window, mic test, key recorder, dictionary editor |
| `backend.py` | recording, sandboxes, device list, model choice, GPU |
| `i18n.py` | all visible texts in English and German, language choice |
| `bridge.py` | shared part of the external-editor adapters: table of terminal agents (`AGENTS`), start Whisptastic, pending text, append to the draft |
| `relay.py` | terminal relay of the `*-voice` launchers: takes the dictation keys out, presses the agent's editor key after a dictation, waits while the agent is busy |
| `hotkey.py` | dictation key names, their terminal encodings, which keys are refused, desktop check |
| `keytest.py` | `whisptastic --key-test`: measures whether the extra key reaches programs in this terminal, and the relay's one-time notice |
| `dictionary.py` | personal dictionary: file format, Whisper hint, replacements |
| `agent-editor`, `bin/whisptastic-agent` | Claude Code adapter and launcher |
| `codex-editor`, `bin/codex-voice` | Codex adapter and launcher |
| `draft-editor`, `bin/agent-voice`, `bin/opencode-voice`, `bin/aider-voice` | adapter and launchers for agents that write their draft into `$TMPDIR` (OpenCode, Aider) |
| `harness.mjs` | Pi and OMP adapter (`registerVoice`) |
| `bin/whisptastic` | launcher, preloads `gtk4-layer-shell` |
| `models.json` | model catalog |
| `voice.css`, `whisptastic.svg`, `whisptastic-mark.svg`, `icons/` | look (light and dark), app icon, mark, symbolic icons |
| `install.sh` | setup and checks |
| `test_voice.py` | unit and integration tests |
| `test_install.py` | installer data-safety, manifest, engine and lifecycle tests |

The code says `studio` for the standard view and `pill` for mini. Those are also the values in `settings.json`.

## Connecting another agent

A thin adapter starts `~/.local/bin/whisptastic --host <name>` with private stdin and stdout pipes.

- stdin stays open without data. If it closes, Whisptastic aborts.
- On success one line `{"version":1,"text":"…"}` comes back.
- The adapter checks that its session still exists and inserts the text **only as a draft**.
- Allowed names are in `voice.HOSTS`.

If the agent can open an external editor (`$VISUAL`) for its input, `bridge.py` and `relay.py` do most of the
work. If it writes the draft into `$TMPDIR` under a fixed name pattern, a line in `bridge.AGENTS` (name, editor key,
draft name) and a case in `bin/agent-voice` are enough, see OpenCode and Aider. A new model in an agent that is already connected needs no adapter.

## Tested versions

Agents: Claude Code 2.1.341 (previously 2.1.328), codex-cli 0.177.3 (previously 0.165.0), Pi 1.8.0 (previously 1.6.0),
OMP 19.1.1 (previously 19.0.1), OpenCode 2.4.0 (previous test), aider 0.86.2 (previous test), Herdr 0.9.5,
whisper.cpp v1.9.5. Desktop: Fedora 44, KDE Plasma 6, PipeWire 1.6. In containers: Fedora 44, Debian 13, Ubuntu 24.04,
Arch Linux (installer, unit tests under headless Weston and full install checks). Other distributions are untested.
