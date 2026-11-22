# Setup

[README](../README.md) · **Setup** · [Usage](usage.md) · [Models](models.md) · [Security](security.md) · [Troubleshooting](troubleshooting.md) · [Development](development.md)

## Packages

`./install.sh --check` prints the right command for your distribution. The same lists here:

**Fedora**

```sh
sudo dnf install python3-gobject gtk4 gtk4-layer-shell bubblewrap pipewire-utils util-linux curl git cmake make gcc-c++
sudo dnf install vulkan-headers vulkan-loader-devel glslc spirv-headers-devel mesa-vulkan-drivers  # AMD GPU, optional
```

**Debian, Ubuntu**

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 bubblewrap pipewire-bin util-linux curl git cmake make g++
sudo apt install libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0  # floating layer, Debian 13 and newer, not in Ubuntu 24.04
sudo apt install libvulkan-dev glslc spirv-headers mesa-vulkan-drivers  # AMD GPU, optional
```

**Arch Linux**

```sh
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell bubblewrap pipewire pipewire-audio util-linux curl git cmake make gcc
sudo pacman -S --needed vulkan-headers vulkan-icd-loader shaderc spirv-headers vulkan-radeon  # AMD GPU, optional
```

Only for the integration tests: `espeak-ng` and `ffmpeg`.

Other distributions: the same libraries under their names. `install.sh` checks commands and files, not package names.

**Desktop:** Whisptastic needs a Wayland session. On KDE Plasma it floats above the chat (tested). Other desktops with
layer-shell support, such as Sway or Hyprland, should work the same, untested. Elsewhere, for example on GNOME, it opens as a normal window.

## install.sh

```sh
git clone https://github.com/LabHali/whisptastic.git
cd whisptastic
./install.sh --check               # report only, changes nothing, exit status 1 while items are open
./install.sh                       # install or repair, safe to run again
./install.sh --list-models         # model catalog and what is installed
./install.sh --model whisper-turbo # download another catalog model
./install.sh --herdr               # optional, see "Herdr" below
```

What it does:

1. Checks the packages.
2. Copies the program to `~/.local/share/whisptastic/`.
3. Clones whisper.cpp **v1.9.5** to `~/.local/src/whisper.cpp`, checks that the tag points to the expected commit, and builds it for the CPU (`build/`) and, if the Vulkan
   packages are there, for the GPU (`build-vulkan/`).
4. Downloads the default model into an empty folder, checks size and SHA256 against `models.json` and only then moves
   it read-only into place. A wrong checksum stops the script.
5. Installs `whisptastic`, `claude-voice` and `codex-voice` to `~/.local/bin/`, plus icon and menu entry.
6. Writes the Pi and OMP extensions if Pi or OMP are installed.
7. Runs the unit tests.

It never edits your agent or terminal config. Optional extras are listed as `info`.

Do not copy models from another machine. Let `install.sh` download and verify them.

## Per agent

### Claude Code

Start Claude with `claude-voice` instead of `claude`. All arguments pass through (`claude-voice --resume`).
`claude-voice` sets Claude's external editor (`$VISUAL`) to Whisptastic. Then:

- **Ctrl+G** works right away and does not depend on terminal settings. It is Claude's default key for the external editor.
- **Ctrl+Alt+V** is optional. Add it in `~/.claude/keybindings.json`:

  ```json
  {
    "$schema": "https://json.schemastore.org/claude-code-keybindings.json",
    "bindings": [
      { "context": "Chat",
        "bindings": { "ctrl+g": "chat:externalEditor", "ctrl+x ctrl+e": "chat:externalEditor",
                      "ctrl+alt+v": "chat:externalEditor" } }
    ]
  }
  ```

  Your terminal has to pass Ctrl+Alt+V on to the program. Some terminals keep it for themselves or send it in a form
  the agent does not recognise. If nothing happens, check your terminal's key settings or stay with Ctrl+G.

**Does the conversation stay visible?** Measured with Claude Code 2.1.328:

- Classic mode (default): Claude switches to an empty screen for the external editor. Whisptastic switches back to the
  conversation while you dictate and returns before handing over. Nothing of this reaches Claude's input.
- Fullscreen mode (`"tui": "fullscreen"`): Claude clears its screen before calling the editor. The terminal stays empty
  while Whisptastic is open. With Herdr (below) it stays visible.

### Codex

Start Codex with `codex-voice` instead of `codex`. All arguments pass through. Press **Ctrl+G** in the input field.

Codex keeps the conversation on screen while Whisptastic is open. The text is appended to your draft. Tested with
codex-cli 0.165.0. Codex writes its draft file to `~/.codex/editor/` on disk, see [security.md](security.md).

### Pi and OMP

`install.sh` writes `~/.pi/agent/extensions/whisptastic.ts` and `~/.omp/agent/extensions/whisptastic.ts`. Then type
`/reload` in Pi or restart OMP.

- Pi: `/voice` in an idle chat, or **Ctrl+Alt+V** if your terminal passes it on.
- OMP: `/voice-local` in an idle chat, or **Ctrl+Alt+V** if your terminal passes it on.

Both commands take an optional language for Whisper models: `/voice de`, `/voice en` or `/voice auto`. Without one,
Whisper detects the language itself, everywhere (Claude Code, Codex, the key and the standalone window). Parakeet always
detects it itself.

### Without an agent

App menu › **Whisptastic**, or `whisptastic` in a terminal. The text shows up in a preview. The copy button puts it on
the clipboard.

## Herdr (optional)

If you use [Herdr](https://github.com/herdrdev/herdr) as terminal workspace, `./install.sh --herdr` adds one
key binding to `~/.config/herdr/config.toml` (backup first, restored if Herdr rejects the config).

With it, Ctrl+Alt+V in a Claude pane opens Whisptastic **without** calling Claude's editor first, so Claude stays fully
visible in both screen modes. When the text is ready, Whisptastic sends only Ctrl+G to exactly that pane, and Claude's
editor call picks the text up. In Pi, OMP or a shell pane the key is passed on unchanged.

Between dictation and Ctrl+G the text sits in `$XDG_RUNTIME_DIR/whisptastic-pending/` (folder 0700, file 0600, written
atomically). It is accepted only within 15 s after Whisptastic's own Ctrl+G.

## Update

```sh
cd whisptastic
git pull
./install.sh
```

Then `/reload` in Pi, restart OMP, Claude and Codex.

**Coming from a version before 1.7.0** (installed under the old name `herdr-voice`): `install.sh` moves
`~/.config/herdr-voice/` to `~/.config/whisptastic/`, removes the old launcher and the old Pi/OMP extensions and
switches the Herdr binding to the new path (with backup). Launcher and extensions are only removed if their content
shows they are Whisptastic's. In the old program folder only Whisptastic's own file names are removed. The folder stays
if anything else is left in it, and is never touched if it is a git checkout.

## Uninstall

1. Close Whisptastic.
2. Delete `~/.local/share/whisptastic/` and `~/.config/whisptastic/`.
3. Delete `~/.local/bin/whisptastic`, `~/.local/bin/claude-voice`, `~/.local/bin/codex-voice`,
   `~/.local/share/applications/whisptastic.desktop`, `~/.local/share/icons/hicolor/scalable/apps/whisptastic.svg`,
   `~/.pi/agent/extensions/whisptastic.ts`, `~/.omp/agent/extensions/whisptastic.ts`.
4. Optional: delete `~/.local/src/whisper.cpp/` (also holds the models).
5. If you added them: the `ctrl+alt+v` entry in `~/.claude/keybindings.json` and the Whisptastic block in
   `~/.config/herdr/config.toml`.
6. `/reload` in Pi, restart OMP, Claude and Codex.

Messages you already sent stay in the agents' normal session history.
