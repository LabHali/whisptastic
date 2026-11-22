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
- One exception for Claude Code and Codex: between the end of a dictation and the agent's editor call, the finished text
  waits as a `0600` file in `$XDG_RUNTIME_DIR/whisptastic-pending/` (folder 0700, written atomically). The editor takes
  it only while the relay delivers it, at most 8 s after the relay's own Ctrl+G. After that your own Ctrl+G opens your
  normal editor, and only the next dictation key offers the text again, for up to 10 minutes. It is deleted when it is
  delivered and when the relay ends, an older one when the next dictation starts or a relay starts.
- **Relay.** `claude-voice` and `codex-voice` run the agent on a private pseudo terminal. The relay sees every key you
  type there, like any terminal or multiplexer does. It keeps nothing you type, writes none of it to disk and only acts on
  the dictation keys (Ctrl+Alt+V and the extra key from the settings). The only key it ever sends to the agent is Ctrl+G, and only after a finished dictation.
  While your own editor from Ctrl+G is open, it holds a lock (`whisptastic-pending/relay-<id>.editor`), and the relay
  waits with its Ctrl+G until that editor is closed, so the key never lands in nano or vim. A paste start marker only
  counts while the agent has bracketed paste on, so pasted text cannot switch the key filter off. One limit stays: over
  SSH or in tmux, Esc followed at once by Ctrl+V can arrive as the same bytes as Ctrl+Alt+V and open Whisptastic.
- **Key notice** (`~/.local/state/whisptastic/key-notice`, `0600`, folder 0700, not following a symbolic link): one line
  per kind of terminal that already got the notice that it cannot send the extra key, at most 64 lines. It holds
  terminal names like `vte+tmux`, nothing you typed. `whisptastic --key-test` prints only printable characters of what
  arrived, so escape sequences never reach your screen.
- `claude-voice` points `TMPDIR` at a private folder in the same memory, because Claude writes its draft file there.
  Programs that Claude runs inherit it. `$XDG_RUNTIME_DIR` is small (usually 10 % of RAM), so a build with very large
  temporary files can fill it. For such a job, set `TMPDIR=/tmp` in front of that command.
- **Dictionary** (`~/.config/whisptastic/dictionary.txt`, `0600`, written atomically). Only a regular file of at most
  64 KiB is read, without following a symbolic link, and lines with control or invisible format characters are
  ignored. Replacements run before the check that turns a leading `/`, `!` or `#` into plain dictation text, so an
  entry can never make the agent run a command. The Whisper hint is passed as one program argument into the
  recognition sandbox, no shell. While Whisper runs, other users of the same computer can see that argument in the
  process list (`/proc/<pid>/cmdline`), as with any program argument. Do not put secrets in the dictionary.
- **Desktop check** in the settings: to warn about a taken key, Whisptastic asks KDE (`gdbus`, kglobalaccel) or GNOME
  (`gsettings`) which shortcut uses it. Read only, with a 2 s limit, nothing is changed.
- Whisptastic marks itself not dumpable, so other programs cannot read its memory or files through `/proc`.
- Live level and mic test read the same recording. There is no second mic access.
- **Hand-over** to the agent goes through a private pipe as JSON `{"version":1,"text":"…"}`. Pi and OMP insert it with
  `ctx.ui.setEditorText()`. Claude Code and Codex read it from their external editor file. Sending is always your key.
- While Whisptastic is open and until the text is handed over, the relay removes Enter from what you type into the
  terminal (outside of pastes), so the agent cannot send its draft by accident. Other keys reach the agent as usual.
  `claude-editor` and `codex-editor` also discard keys that arrive during the hand-over itself (`tcflush`).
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
  disk**. It holds your current draft and the dictated text only for the moment of the hand-over, or for as long as your
  own editor is open after your own Ctrl+G. Codex then deletes the file. If Codex crashes, it can stay behind. On a copy-on-write or journaling file system deleted data can survive on the disk until it is
  overwritten. Use full-disk encryption if that matters to you. Audio never goes there, only the text.
- GPU access adds the amdgpu kernel driver to the attack surface. Keep kernel and Mesa up to date.
- Standalone mode: selecting text in the preview sets the Wayland primary selection. Whether Klipper stores it is not
  verified. The copy button sets Klipper's password hint and clears the clipboard after 45 s.
- The app checks a model's size on every start. The SHA256 is only checked by `install.sh` (hashing 400 MB on every
  dictation would be slow). Someone who can write to `~/.local/src/whisper.cpp/models/` could swap in a file of the
  same size. That folder belongs to your user only.
