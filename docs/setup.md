# Setup

[README](../README.md) · **Setup** · [Usage](usage.md) · [Models](models.md) · [Security](security.md) · [Troubleshooting](troubleshooting.md) · [Development](development.md)

## Packages

`./install.sh --check` prints the right command for your distribution. The same lists here:

**Fedora**

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake make gcc-c++ libnotify
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # AMD GPU, optional
```

**Debian, Ubuntu**

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 bubblewrap pipewire-bin util-linux curl git cmake make g++ libnotify-bin
sudo apt install libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0  # floating layer, Debian 13 and newer, not in Ubuntu 24.04
sudo apt install libvulkan-dev glslc spirv-headers mesa-vulkan-drivers  # AMD GPU, optional
```

**Arch Linux**

```sh
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell bubblewrap pipewire pipewire-audio util-linux curl git cmake make gcc libnotify
sudo pacman -S --needed vulkan-headers vulkan-icd-loader shaderc spirv-headers vulkan-radeon  # AMD GPU, optional
```

Only for the integration tests: `espeak-ng` and `ffmpeg`.

Other distributions are untested. `install.sh` checks commands and files rather than package names, so installing the equivalent libraries may work.

**Platform and desktop:** Whisptastic requires x86-64 Linux with a Wayland session and PipeWire. No general GPU or X11
support is promised (optional GPU acceleration is built only for AMD Mesa RADV Vulkan). On KDE Plasma it floats above
the chat (`gtk4-layer-shell`, tested). Other desktops with layer-shell support, such as Sway or Hyprland, are untested.
Elsewhere, for example on GNOME, it opens as a normal window.

**Privacy:** Whisptastic records locally and does not submit the draft. The target program may store or process it. See
[Security and privacy](security.md) for what stays in memory, what touches disk and what the target tools keep.

## install.sh

Prerequisites for the first install: `git`, system Python (`/usr/bin/python3`), C++ build tools, internet access for the
first fetch, the `whisper.cpp` **v1.9.5** compile step, and about **416 MB** for the default model (`parakeet-compact`).

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check               # report only, changes nothing (distinguishes fresh install from incomplete/broken; exit 1 until ready)
./install.sh                       # install or repair, safe to run again (exits non-zero on conflicts or failed self-test)
./install.sh --list-models         # model catalog and what is installed
./install.sh --model whisper-turbo # download another catalog model
```

What it does:

1. Checks required system packages and diagnoses Wayland, PipeWire, bubblewrap user namespaces and whether
   `~/.local/bin` is on `PATH` (showing the absolute launcher path if not). Optional packages appear as `info`.
2. Checks all target paths and file ownership conflicts before copying anything. Symlinks and foreign files whose content
   is not proven to be Whisptastic's own (via `~/.local/share/whisptastic/.install-manifest.sha256` or known shipped
   versions) are never deleted or overwritten.
3. Clones whisper.cpp **v1.9.5** into Whisptastic's own versioned engine directory
   (`~/.local/share/whisptastic/engine/whisper.cpp-v1.9.5-d1be6fde11ac`), verifies the commit and clean checkout, builds
   CPU (`build/`) and optional AMD Vulkan (`build-vulkan/`), records binary checksums, and switches
   `~/.local/share/whisptastic/engine/current` only after the build succeeds. `~/.local/src/whisper.cpp` is never
   modified or deleted.
4. Downloads the default model into an empty folder under `~/.local/share/whisptastic/models/`, checks exact size and
   SHA256 against `models.json` and only then moves it read-only into place (reusing an existing SHA256-verified copy
   from `~/.local/src/whisper.cpp/models/` without modifying it if present). A wrong checksum stops the script.
5. Copies the program to `~/.local/share/whisptastic/` (backing up differing files of an older pre-manifest install into
   `~/.local/share/whisptastic/.bak.<timestamp>/`).
6. Installs `whisptastic`, `whisptastic-agent`, `codex-voice`, `opencode-voice`, `aider-voice`, `agy-voice` and `pi-voice` to
   `~/.local/bin/`, plus icon and menu entry, and removes old VOX/`herdr-voice` files only if proven to be Whisptastic's
   own.
7. Writes the Pi and OMP extensions if `~/.pi/agent` or `~/.omp/agent` already exists. If you install or start Pi or OMP
   later, run `./install.sh` again, then `/reload` in Pi or restart OMP.
8. Runs the unit test self-test and exits non-zero with diagnosis and retry command if it fails.

Without a coding tool, start `whisptastic` (or `~/.local/bin/whisptastic` if `~/.local/bin` is not on `PATH`) or open
**Whisptastic** from the app menu, dictate, and click **Copy**.

It never edits your agent or terminal config. The only exception: it removes the Herdr key binding that versions before
1.10.0 added, with a backup next to the config. Optional extras are listed as `info` and never fail the install.

Do not copy models from another machine. Let `install.sh` download and verify them. See [Security](security.md) for the
sandbox and storage details.

## Per agent

### Claude Code

The launcher was called `claude-voice` before. `install.sh` removes an old `claude-voice` from `~/.local/bin` when it
is Whisptastic's own file (install manifest or known checksum) and keeps a file you changed, with a note. Sessions that
were started with `claude-voice` keep working until you restart them: an old `claude-editor` in
`~/.local/share/whisptastic/` becomes a forwarder to `agent-editor` when it is Whisptastic's own; one you changed stays
as it is, with a note.

Start Claude with `whisptastic-agent claude` instead of `claude`. All arguments pass through (`whisptastic-agent claude --resume`).
Then press the default shortcut **Ctrl+Alt+V** (or **Meta+Space** where supported; check with `whisptastic --key-test`,
see [Dictation key](#dictation-key)) in the input field. The conversation stays on screen while you dictate, in classic
and fullscreen mode (`"tui"`), including inside tmux, zellij, screen or Herdr.

How it works: `whisptastic-agent claude` starts Claude behind a small terminal relay (`relay.py`). Every key and every byte of
output passes through unchanged, only the dictation keys are taken out. When the text is ready, the relay presses Ctrl+G, Claude's
own key for its external editor, and Whisptastic's editor (`$VISUAL`) appends the text to your draft. It never types
text and never presses Enter.

**Ctrl+G** keeps its normal meaning: it opens the editor you had in `$VISUAL` or `$EDITOR` before (`nano` if none was
set). Ctrl+Z, resizing and the exit status work as without the relay.

### Codex

Start Codex with `codex-voice` instead of `codex`. All arguments pass through. Press **Meta+Space** or **Ctrl+Alt+V** in
the input field.
It works like Claude Code (relay, Ctrl+G stays Codex' normal editor key). Tested with codex-cli 0.165.0. Codex writes
its draft file to `~/.codex/editor/` on disk, see [security.md](security.md).

### OpenCode

Start OpenCode with `opencode-voice` instead of `opencode`. All arguments pass through. Press **Meta+Space** or
**Ctrl+Alt+V** in the input field. Tested with OpenCode 2.4.0.

For this session only, `opencode-voice` adds one key for OpenCode's external editor, **Ctrl+Alt+G**, next to yours
(default Ctrl+X E). It passes it in `OPENCODE_CLI_CONFIG_CONTENT`, your config files stay unchanged. The relay presses
Ctrl+Alt+G, your own key keeps opening the editor you had in `$VISUAL` or `$EDITOR`.

OpenCode runs with a private server (`--standalone`) that ends with the session. Its background service would outlive
the session and keep the session's private folder and relay. To connect to a server yourself, pass `--server URL`.

While a dialog is open (command list, permission question, model choice), OpenCode ignores the editor key. You get a
message, the text waits, and the next dictation key offers it again instead of starting a new recording.

### Aider

Start Aider with `aider-voice` instead of `aider`. All arguments pass through (`aider-voice --model <model>`).
Press **Ctrl+Alt+V** in the input field. Tested with aider 0.86.2.

The relay presses **Ctrl+X Ctrl+E**, Aider's own key for its external editor. The same key, pressed by you, opens the
editor you had in `$VISUAL` or `$EDITOR`. While Aider answers, runs a command (`/run`, `/test`, a lint) or asks a yes/no
question, the text waits and goes into the draft as soon as Aider shows its prompt again. After 10 minutes it stops
waiting, the next dictation key offers the text again.

Aider does not turn on the kitty keyboard protocol. Meta+Space reaches it only in terminals that report the key without
it (Konsole). Check with `whisptastic --key-test`; `Ctrl+Alt+V` is the default shortcut (`xterm` needs
`metaSendsEscape: true`).

### Antigravity CLI

Start Antigravity CLI with `agy-voice` instead of `agy`. All arguments pass through. The handover has not yet been live-tested. Press **Meta+Space** or
**Ctrl+Alt+V** in the input field. The relay presses **Ctrl+G**, Antigravity's own key for its external editor
(`$VISUAL`), and `draft-editor` appends the dictation to the draft file in the session's private `$TMPDIR`. Ctrl+G
pressed by you keeps opening your normal editor.

OpenCode, Aider, Antigravity CLI and Pi (via `pi-voice`) write their draft into `$TMPDIR`. `opencode-voice`,
`aider-voice`, `agy-voice` and `pi-voice` point it at a private folder in memory (`$XDG_RUNTIME_DIR`, 0700) that is
removed when the session ends. Programs the agent runs use it as well.

### Local models

Whisptastic writes only the draft. Which model answers is set in the agent. OpenCode and Aider can also work with a
model on your own machine, for example through [Ollama](https://ollama.com), so the text stays local too. How to set
that up is in the agent's own docs ([OpenCode](https://opencode.ai/docs/models/),
[Aider](https://aider.chat/docs/llms/ollama.html)). Whisptastic does not test local models regularly: they need strong
hardware, and their speed and quality depend on it. Check in the agent which model is active before you send, a cloud
model sends your text out. The agents themselves may still go online, for example to check for updates.

### Pi and OMP

`install.sh` writes `~/.pi/agent/extensions/whisptastic.ts` and `~/.omp/agent/extensions/whisptastic.ts` when
`~/.pi/agent` or `~/.omp/agent` already exists. If you install or start Pi or OMP for the first time afterwards, run
`./install.sh` again. Then type `/reload` in Pi or restart OMP.

- Pi: `/voice` in an idle chat, or one of the dictation keys. When Pi runs without its extension (for example with
  `--no-extensions`), start it with `pi-voice` instead of `pi`: the terminal relay then hands dictations over through
  Pi's own external editor (**Ctrl+G**, tested with Pi 1.8.0).
- OMP: `/voice-local` in an idle chat, or one of the dictation keys.

After you finish dictating, the Whisptastic window closes immediately; the extension then checks that the session and
editor have not changed (aborting if they did), inserts the draft without sending it, and shows a confirmation in the
chat.

Pi and OMP read the keys when they start: after changing the key in the settings, `/reload` Pi and restart OMP. They see
Meta+Space only in terminals with the kitty keyboard protocol (Konsole has it, tested with Pi 1.6.0. WezTerm needs
`config.enable_kitty_keyboard = true` in `wezterm.lua`).

Both commands take an optional language for Whisper models: `/voice de`, `/voice en` or `/voice auto`. Without one,
Whisper detects the language itself, everywhere (the terminal agents, the key and the standalone window). Parakeet always
detects it itself.

### Without an agent

App menu › **Whisptastic**, or `whisptastic` in a terminal. The text shows up in a preview. The copy button puts it on
the clipboard.

## Dictation key

Two keys open Whisptastic:

- **Ctrl+Alt+V** (default shortcut, check with `whisptastic --key-test`). It has no default meaning in GNOME, KDE Plasma
  (Klipper uses Meta+V), Xfce, Cinnamon, the common terminals or tmux, screen and zellij, and it also works over SSH
  (`xterm` needs `metaSendsEscape: true`).
- **Meta+Space** (the Windows key) as the extra key, one hand is enough. Change it under Settings › Dictation key: click
  and press the new key, Backspace for none. Agents started with a `*-voice` launcher use a new key at once.

The extra key only reaches the agent if the desktop does not take it and the terminal reports it. Settings warn when the
desktop already uses a key (GNOME switches the input source with Super+Space by default, KDE starts KRunner with
Alt+Space). Konsole reports Meta+Space as `C-x @ s` and Space, terminals with the kitty keyboard protocol as `CSI 32;9u`
once the agent turns the protocol on, the relay understands both. xterm only sends Ctrl+Alt+V with
`metaSendsEscape: true`.

**Check your terminal:** run `whisptastic --key-test` in the terminal you dictate in and press the key. It says whether the
key arrives as its own key, and if not, which layer keeps it and what helps there. The `*-voice` launchers also
send one desktop notification per terminal that answers the agent without the kitty keyboard protocol. Inside
multiplexers that answer for themselves (Herdr, zellij) and in Konsole with the protocol switched off in the profile,
that notice cannot see the terminal around them, the key test can.

| Meta+Space | Terminals and multiplexers |
| --- | --- |
| tested | Konsole 26.08, WezTerm with `config.enable_kitty_keyboard = true`, Herdr 0.9.5 in both |
| works according to the makers (untested) | kitty 0.20+, foot 1.10.3+, Ghostty, Alacritty 0.13+, Rio, Contour, VS Code 1.109+ with `terminal.integrated.enableKittyKeyboardProtocol`, zellij 0.41+ when the terminal around it reports the key |
| does not work | VTE terminals (GNOME Terminal, Ptyxis, GNOME Console, Tilix, Terminator, Xfce Terminal, MATE Terminal, LXTerminal), xterm, urxvt, st, Tabby, Konsole before 26.08, tmux (Meta becomes Alt), GNU screen |

Desktops that use Meta+Space themselves by default: GNOME (Ubuntu, Fedora), Cinnamon, Budgie, Pantheon and COSMIC switch
the keyboard layout, sway toggles window focus mode. KDE Plasma, Xfce, MATE and Hyprland leave it free. Use the default
shortcut `Ctrl+Alt+V` (check with `whisptastic --key-test`; `xterm` needs `metaSendsEscape: true`).

Keys the terminal needs itself are refused: keys without Ctrl, Alt or Meta, Ctrl+C, Ctrl+D, Ctrl+Z, Ctrl+S, Ctrl+Q, Ctrl+X,
Ctrl+G and Ctrl+I, Ctrl+J, Ctrl+M, Ctrl+H (the same bytes as Tab, Enter and Backspace). Also keys that legacy terminals
send as one of these: Ctrl+Shift with those letters (Ctrl+Shift+D arrives as Ctrl+D), Ctrl+Alt with them (over SSH
the same bytes as Esc and then the key) and Ctrl+Alt+I, J, M, H (Alt+Tab, Alt+Enter, Alt+Backspace).

## Dictionary

Settings › Dictionary › Edit, or the file `~/.config/whisptastic/dictionary.txt` in any editor. One entry per line:

```text
# comments start with #
Codex
Codecs -> Codex
open ai -> OpenAI
at sign -> @
```

- A word alone is a spelling hint for Whisper models. Parakeet has no hints, it only uses replacements.
- `heard -> Word` replaces what was heard after recognition, with every model. Whole words only, upper and lower case
  do not matter, longer phrases first, and a result is never replaced again.
- Spoken symbols are built in, as in macOS and Dragon dictation: "slash", "forward slash" or "Schrägstrich" write `/`,
  "backslash" or "umgekehrter Schrägstrich" write `\`, "percent sign" or "Prozentzeichen" write `%`. "Percent" alone
  stays a word. Settings › Spoken symbols switches them off; an own entry for the same words wins.
- The written side may differ only in capitals (`opencode -> OpenCode`) or be symbols only (`at sign -> @`). A slash
  joins the words next to it like a path: "src slash main" becomes `src/main`. Other symbols keep their spaces, and
  so does a slash next to a comma or other punctuation. Text that starts with `/`, `!` or `#` still gets
  `Dictation: ` in front, see [usage](usage.md). A word alone needs a letter or digit.
- At most 500 entries, 100 characters per side, 64 KiB. Lines that do not fit are ignored and shown in the settings.
- The hint is cut to 500 characters, Whisper ignores more. A take with almost no sound gets no hint, so Whisper cannot
  write the word list out instead of what you said.

## Update

```sh
cd whisptastic
git pull
./install.sh
```

Then `/reload` in Pi, restart OMP and the agents you started with a `*-voice` launcher.

**Coming from a version before 1.10.0**: dictation in Claude and Codex moved from Ctrl+G to Meta+Space and Ctrl+Alt+V. Start running
sessions again with `whisptastic-agent claude` or `codex-voice`. `install.sh` removes the Herdr key binding older versions added
(backup next to the config), it is no longer needed. The entry `"ctrl+alt+v": "chat:externalEditor"` in
`~/.claude/keybindings.json` that older instructions suggested can go as well.

**Coming from a version before 1.7.0** (installed under the old name `herdr-voice`): `install.sh` moves
`~/.config/herdr-voice/` to `~/.config/whisptastic/`, removes the old launcher and the old Pi/OMP extensions. Launcher and extensions are only removed if their content shows they
are Whisptastic's. In the old program folder, files are removed or the old editor replaced only when their path and
content match a known pre-1.7 release. Modified and unrecognized files, links and caches are left for you to inspect.
The folder is never cleaned if it is a git checkout.

## Uninstall

Only remove Whisptastic's own files (check `~/.local/share/whisptastic/.install-manifest.sha256` if you want the exact
list installed on your machine):

1. Close Whisptastic.
2. Delete `~/.local/share/whisptastic/` (this holds the program, its own whisper.cpp engine under `engine/`, and its
   models under `models/`), `~/.config/whisptastic/` and `~/.local/state/whisptastic/`.
3. Delete the Whisptastic-owned launchers and entries you installed: `~/.local/bin/whisptastic`,
   `~/.local/bin/whisptastic-agent`, `~/.local/bin/codex-voice`, `~/.local/bin/opencode-voice`, `~/.local/bin/aider-voice`, `~/.local/bin/agy-voice`, `~/.local/bin/pi-voice`,
   `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`,
   `~/.pi/agent/extensions/whisptastic.ts`, `~/.omp/agent/extensions/whisptastic.ts`.
4. If you previously installed an older version that used `~/.local/src/whisper.cpp/`: check first that no other tool
   or personal files/models live there before removing anything from it.
5. If you added it for an older version: the `ctrl+alt+v` entry in `~/.claude/keybindings.json`.
6. `/reload` in Pi, restart OMP and the agents you started with a `*-voice` launcher.

Messages you already sent stay in the agents' normal session history.
