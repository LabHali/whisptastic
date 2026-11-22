# Security and privacy

[README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Models](models.md) · **Security** · [Troubleshooting](troubleshooting.md) · [Development](development.md)

Why local at all: your voice is biometric data and says more about you than the words. Whisptastic keeps the recording
on your machine. What reaches a chat service is only the text you read and chose to send. With an agent that runs a
local model, that text stays local too.

Found a vulnerability? See [SECURITY.md](../SECURITY.md).

## Sandboxes (bubblewrap)

**Recognition (whisper.cpp)**

- Own network, PID and user namespace, `--new-session`.
- No home folder, no Wayland, no D-Bus, no PipeWire.
- Readable: only the program, its libraries and the model.
- With GPU: only the render node (`/dev/dri/renderD*`, never `card*`), the system library folder, the Radeon driver
  and the matching sysfs branch, all read-only. Shader cache off. No writable path on disk.

**Recorder (`pw-record`)**

- No network, no devices (`/dev/snd` is missing). The only way out is the local PipeWire socket.
- Readable: `pw-record`, bash, PipeWire's data folder and the system library folder, all read-only.
- coreutils' `libstdbuf` is mounted read-only, so `pw-record` writes unbuffered.

The system library folder is the one of the distribution's loader: `/usr/lib64` (Fedora), `/usr/lib/x86_64-linux-gnu`
(Debian, Ubuntu) or all of `/usr/lib` (Arch). Everything in it is public system software and can only be read.

**Limits**

- File size limit per helper (`prlimit`): recorder 15 min of audio plus 4 MB, recognition 16 MB.
- Watchdog: recorder 15:02, recognition 600 s.
- If Whisptastic dies, the helpers die with it (`--die-with-parent`).

## What stays where

- **Network only during setup.** `install.sh` downloads whisper.cpp from GitHub and models from Hugging Face. Like any
  download, those providers see your IP address. Dictation itself never uses the network.
- **Audio, diagnostics, transcript** only exist as nameless `0600` files (`O_TMPFILE`) in `$XDG_RUNTIME_DIR`, which is
  in memory (tmpfs). Like any memory, it can end up in swap if your system swaps to disk. They are gone when the process ends at the latest. No logs with transcripts.
- One exception, only with the Herdr key: a finished text waits as a `0600` file in `$XDG_RUNTIME_DIR/whisptastic-pending/`
  until Claude picks it up. It is deleted when it is delivered, after 10 minutes on the next Ctrl+Alt+V, and at the
  latest when that Claude session ends.
- `claude-voice` points `TMPDIR` at a private folder in the same memory, because Claude writes its draft file there.
  Programs that Claude runs inherit it. `$XDG_RUNTIME_DIR` is small (usually 10 % of RAM), so a build with very large
  temporary files can fill it. For such a job, set `TMPDIR=/tmp` in front of that command.
- Whisptastic marks itself not dumpable, so other programs cannot read its memory or files through `/proc`.
- Live level and mic test read the same recording. There is no second mic access.
- **Hand-over** to the agent goes through a private pipe as JSON `{"version":1,"text":"…"}`. Pi and OMP insert it with
  `ctx.ui.setEditorText()`. Claude Code and Codex read it from their external editor file. Sending is always your key.
- `claude-editor` and `codex-editor` discard keys typed into the terminal during dictation (`tcflush`), so a buffered
  Enter sends nothing. Checked live with codex-cli 0.165.0: keys typed during dictation do not show up.
- Device names are shown without control and bidi characters, so a device name cannot reorder or hide text. Look-alike
  names are still possible.
- Herdr's `agent.prompt` and `pane.send_text` write text **and Enter** without checking the session state. Whisptastic
  does not use them.
- Claude Code's built-in `/voice` uploads audio ([Anthropic docs](https://code.claude.com/docs/en/voice-dictation)).
  Whisptastic does not use it.

## Accepted residual risks

- Through the PipeWire socket the recorder can reach the whole audio system. PipeWire runs in legacy access mode, and
  locking that down would affect every program.
- Programs of the same user are inside the trust boundary. Helper processes are dumpable again after `exec`. Their audio
  file descriptors would be readable for such programs via `/proc/<pid>/fd`.
- **Claude Code** needs a named prompt file. It lives with mode `0600` in a private folder in memory and is deleted on
  close. `claude-voice` removes orphaned folders on the next start, only if no process still holds their lock (`flock`).
- **Codex** chooses the place of its draft file itself: `~/.codex/editor/.tmpXXXXXX.md`, folder 0700, file 0600, **on
  disk**. It holds your current draft for as long as Whisptastic is open, and the dictated text for the moment between
  Whisptastic writing it and Codex reading it back. Codex then deletes the file. If Codex crashes, it can stay behind. On a copy-on-write or journaling file system deleted data can survive on the disk until it is
  overwritten. Use full-disk encryption if that matters to you. Audio never goes there, only the text.
- GPU access adds the amdgpu kernel driver to the attack surface. Keep kernel and Mesa up to date.
- Standalone mode: selecting text in the preview sets the Wayland primary selection. Whether Klipper stores it is not
  verified. The copy button sets Klipper's password hint and clears the clipboard after 45 s.
- The app checks a model's size on every start. The SHA256 is only checked by `install.sh` (hashing 400 MB on every
  dictation would be slow). Someone who can write to `~/.local/src/whisper.cpp/models/` could swap in a file of the
  same size. That folder belongs to your user only.
