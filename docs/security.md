# Security and privacy

[README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Models](models.md) · **Security** · [Troubleshooting](troubleshooting.md) · [Development](development.md)

Why local at all: your voice is biometric data and says more about you than the words. Whisptastic records locally and
does not submit the draft. The target program may store or process it. With an agent that runs a local model, that text
stays local too.

Found a vulnerability? See [SECURITY.md](../SECURITY.md).

## Sandboxes (bubblewrap)

**Recognition (whisper.cpp)**

- Own network, PID and user namespace, `--new-session`.
- No home folder, no Wayland, no D-Bus, no PipeWire.
- Readable: only the program, its libraries and the model. Whisper also gets bash and cat, which copy its result out.
- The recording comes in read-only: the engine cannot change the audio a CPU retry transcribes again.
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
- `/dev` and every tmpfs inside a sandbox are read-only or size-limited, so a helper cannot fill shared memory through
  them. Its own working memory (anonymous in-memory files included) belongs to its process and ends with it, at the
  latest at the watchdog.

## What stays where

- **Network only during setup.** `install.sh` downloads whisper.cpp from GitHub and models from Hugging Face. Like any
  download, those providers see your IP address. Dictation itself never uses the network.
- **Audio, diagnostics, transcript** only exist as nameless `0600` files (`O_TMPFILE`) in `$XDG_RUNTIME_DIR`, which is
  in memory (tmpfs). Like any memory, it can end up in swap if your system swaps to disk. They are gone when the process ends at the latest. No logs with transcripts. Aider keeps its own input and chat
  history in the project folder (`.aider.input.history`, `.aider.chat.history.md`), dictated text included, as with
  typed text. Aider's `--input-history-file` and `--chat-history-file` set where they go.
- One exception for the terminal agents (Claude Code, Codex, OpenCode, Aider): between the end of a dictation and the
  agent's editor call, the finished text waits as a `0600` file in `$XDG_RUNTIME_DIR/whisptastic-pending/` (folder 0700,
  written atomically). The editor takes it only while the relay delivers it, at most 8 s after the relay's own editor
  key (Ctrl+G, in OpenCode Ctrl+Alt+G, in Aider Ctrl+X Ctrl+E). After that your own editor key opens your normal editor, and only the next dictation key offers the text again, for up to 10 minutes. It is deleted when it is
  delivered and when the relay ends, an older one when the next dictation starts or a relay starts.
- **Last dictation again.** Besides that file, the relay keeps the last finished text in its own process memory so the
  window can offer it once more (key R). It is never written by Whisptastic (no file, no log, no notification, not in
  any state line to the window), only handed to the agent like a new dictation, and dropped when the relay ends. Like
  any process memory it can end up in swap if your system swaps to disk. The window only learns that a text exists, not
  what it says.
- **Relay.** The `*-voice` launchers run the agent on a private pseudo terminal. The relay sees every key you
  type there, like any terminal or multiplexer does. It keeps nothing you type, writes none of it to disk and only acts on
  the dictation keys (Ctrl+Alt+V and the extra key from the settings). The only key it creates itself is the agent's editor key, and only after a finished dictation.
  While your own editor from that key is open, it holds a lock (`whisptastic-pending/relay-<id>.editor`), and the relay
  waits with its key until that editor is closed, so the key never lands in nano or vim. For Aider it also waits while
  Aider answers (its terminal is in line mode), runs a program (`/run`, `/test`, a lint) or asks a yes/no question (the
  last line it printed contains `(Y)es/(N)o`), so the key never lands in that program or in the answer. The editor only
  fills a file whose name matches the agent's draft (`<13 digits>.md` for OpenCode, `tmpXXXXXXXX.md` for Aider) in the
  session's private folder. Any other file it opens in your normal editor, unchanged. A paste start marker only
  counts while the agent has bracketed paste on, so pasted text cannot switch the key filter off. One limit stays: over
  SSH or in tmux, Esc followed at once by Ctrl+V can arrive as the same bytes as Ctrl+Alt+V and open Whisptastic.
- **Key notice** (`~/.local/state/whisptastic/key-notice`, `0600`, folder 0700, not following a symbolic link): one line
  per kind of terminal that already got the notice that it cannot send the extra key, at most 64 lines. It holds
  terminal names like `vte+tmux`, nothing you typed. `whisptastic --key-test` prints only printable characters of what
  arrived, so escape sequences never reach your screen.
- `whisptastic-agent claude`, `opencode-voice` and `aider-voice` point `TMPDIR` at a private folder in the same memory, because
  the agent writes its draft file there. Programs the agent runs inherit it. `opencode-voice` starts OpenCode with a
  private server (`--standalone`) that ends with the session, so OpenCode's background service never keeps that folder
  or the relay's environment. `$XDG_RUNTIME_DIR` is small (usually 10 % of RAM), so a build with very large
  temporary files can fill it. For such a job, set `TMPDIR=/tmp` in front of that command.
- **Dictionary** (`~/.config/whisptastic/dictionary.txt`, `0600`, written atomically). Only a regular file of at most
  64 KiB is read, without following a symbolic link, and lines with control or invisible format characters are
  ignored. Replacements run before the check that turns a leading `/`, `!` or `#` into plain dictation text, so an
  entry can never make the agent run a command. The Whisper hint is passed as one program argument into the
  recognition sandbox, no shell. While Whisper runs, other users of the same computer can see that argument in the
  process list (`/proc/<pid>/cmdline`), as with any program argument. Do not put secrets in the dictionary.
- **Desktop check** in the settings: to warn about a taken key, Whisptastic asks KDE (`gdbus`, kglobalaccel) or GNOME
  (`gsettings`) which shortcut uses it. Read only, with a 2 s limit, nothing is changed.
- The dictation window and the relay mark themselves not dumpable and disable core dumps, so other programs cannot read
  their memory or files through `/proc` and a crash does not write process memory to disk. The relay does this after
  starting the agent, so the agent itself is not affected.
- Live level and mic test read the same recording. There is no second mic access.
- **Window state** (whisptastic-agent claude, codex-voice, opencode-voice, aider-voice): the relay tells the window when a last
  dictation is available (`{"state":"again"}`) and, after the text line, how the handover goes, as JSON lines on the
  window's stdin (`{"state":"late"}`). The window takes only seven known states and two reasons, at most 256 bytes per
  line and 4 KiB per read; anything else is dropped. The agent's
  name it shows comes from its own `--host`, never from these lines. The relay writes without blocking: a window that
  does not read counts as closed, then a desktop notification takes over. The window runs in its own session, so
  Ctrl+Z in the agent cannot stop it with the microphone lock held; it gives up the lock and the microphone as soon
  as the text is out.
- **Error sound:** `/usr/bin/pw-play` plays one of three bundled `.oga` files, outside bubblewrap. It gets a fixed path
  built only from the three known choices (never from text in `settings.json`), no shell, `/` as working folder,
  only `XDG_RUNTIME_DIR` and `PIPEWIRE_RUNTIME_DIR` from the environment, no network and no user data.
- **Hand-over** to the agent goes through a private pipe as JSON `{"version":1,"text":"…"}` (or `{"version":1,"again":true}`
  to repeat the relay's last dictation). Pi and OMP insert it with
  `ctx.ui.setEditorText()`. The terminal agents read it from their external editor file. Sending is always your key.
- While Whisptastic is open and until the text is handed over, the relay removes Enter from what you type into the
  terminal (outside of pastes), so the agent cannot send its draft by accident. Other keys reach the agent as usual.
  `agent-editor`, `codex-editor` and `draft-editor` also discard keys that arrive during the hand-over itself
  (`tcflush`).
- Device names are shown without control and bidi characters, so a device name cannot reorder or hide text. Look-alike
  names are still possible.
- Herdr's `agent.prompt` and `pane.send_text` write text **and Enter** without checking the session state. Whisptastic
  does not use them.
- Claude Code's built-in `/voice` uploads audio ([Anthropic docs](https://code.claude.com/docs/en/voice-dictation)).
  Whisptastic does not use it.

## Accepted residual risks

- The dictation window writes its text line to the relay with a blocking write. A text over the pipe buffer (64 KiB)
  while the relay is stopped from outside (SIGSTOP, not Ctrl+Z, which closes the window first) freezes the window
  until the relay runs again; × reacts again then.
- Through the PipeWire socket the recorder can reach the whole audio system. PipeWire runs in legacy access mode, and
  locking that down would affect every program.
- Programs of the same user are inside the trust boundary. Helper processes are dumpable again after `exec`. Their audio
  file descriptors would be readable for such programs via `/proc/<pid>/fd`.
- **Claude Code, OpenCode and Aider** need a named draft file. It lives in a private folder (0700) in memory and is
  deleted on close. The launchers remove orphaned folders on the next start, only if no process still holds their
  lock (`flock`). OpenCode names the file after the current time, which is predictable, but only you can write to the
  folder.
- **Aider:** a few milliseconds pass between the relay's check that Aider waits at its prompt and the editor key. If
  Aider starts a program or asks a question in exactly that moment, the key reaches it. In a program it does what
  Ctrl+X Ctrl+E does there (bash opens your normal editor for the current line), the dictated text is never written
  into another file. Aider's yes/no questions are recognised by their text `(Y)es/(N)o`: a question in another form, of a
  later Aider version, would get the text as its answer. Nothing is sent, Enter stays yours.
- **Codex** chooses the place of its draft file itself: `~/.codex/editor/.tmpXXXXXX.md` (codex-cli 0.165.x) or
  `<project>/.codex/editor/.tmpXXXXXX.md` (codex-cli 0.177+), folder tightened to 0700 by `codex-editor`, file 0600,
  **on disk**. It holds your current draft and the dictated text only for the moment of the hand-over, or for as long as
  your own editor is open after your own Ctrl+G. Codex then deletes the file. If Codex crashes, it can stay behind. On
  a copy-on-write or journaling file system deleted data can survive on the disk until it is overwritten. Use full-disk
  encryption if that matters to you. Audio never goes there, only the text.
- GPU access adds the amdgpu kernel driver to the attack surface. Keep kernel and Mesa up to date.
- Standalone mode: selecting text in the preview sets the Wayland primary selection. Whether Klipper stores it is not
  verified. The copy button sets Klipper's password hint and clears the clipboard after 45 s.
- The app checks a model's size on every start. The SHA256 is only checked by `install.sh` (hashing 400 MB on every
  dictation would be slow). Someone who can write to `~/.local/share/whisptastic/models/` (or legacy
  `~/.local/src/whisper.cpp/models/`) could swap in a file of the same size. That folder belongs to your user only.
