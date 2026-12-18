# Changelog

All notable changes to Whisptastic. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
versions follow [Semantic Versioning](https://semver.org/): MAJOR.MINOR.PATCH.

- PATCH (1.0.x): bug fixes without new behaviour.
- MINOR (1.x.0): new features, existing settings stay valid.
- MAJOR (x.0.0): breaking changes, for example a new format of settings.json or of the hand-over pipe.

## [Unreleased]

## [1.16.0] - 2026-12-18

### Added

- **Right Ctrl dictates in the active Whisptastic window.** A short tap starts hands-free recording, and the next single
  press stops it. Holding the key for 250 ms records until release and then transcribes once, locally. It works only
  while a Whisptastic window has focus, is on by default, and can be switched off with **Right Ctrl in window** in the
  settings.

### Fixed

- **Hands-free dictation keeps recording through shortcuts.** A shortcut such as Ctrl+C no longer ends a recording that
  was started with Right Ctrl.
- **Installer protects your own files when you move from the folder before 1.7.** A changed `claude-editor` stays as it
  is, with a note, and only files proven to be Whisptastic's own are replaced or removed.

### Changed

- **The Claude launcher `claude-voice` is now `whisptastic-agent claude`, and its editor adapter `claude-editor` is now
  `agent-editor`.** The old names contained the product name of Anthropic. `install.sh` removes an old `claude-voice`
  from `~/.local/bin` and from the program folder when it is proven to be Whisptastic's own (install manifest or known
  checksum), keeps a changed file with a note, and turns an old `claude-editor` in the program folder into a forwarder
  so running sessions keep their Ctrl+G until they are restarted. The `claude-editor` is only replaced when the install
  manifest, the exact checksum of a released version or the forwarder itself proves it is Whisptastic's own; one you
  changed stays as it is, with a note.

## [1.15.0] - 2026-12-13

### Added

- **Terminal relay support for Antigravity CLI (`agy-voice`) and Pi (`pi-voice`).** Both harnesses are now wired into
  `bridge.AGENTS`, `bin/agent-voice`, `draft-editor`, `install.sh` and the `--key-test` launcher hints, so
  **Meta+Space** and **Ctrl+Alt+V** work behind the relay for `agy` and `pi` as well (using each agent's own `Ctrl+G`
  external-editor contract and a private session `$TMPDIR`).
- `draft-editor` and `bridge.open_in_private_folder` now validate nested draft subdirectories (such as Pi's
  `pi-editor-XXXXXX/prompt.md`) with `O_DIRECTORY | O_NOFOLLOW` and `0700`/owner checks at every directory level.

### Fixed

- **Installer data safety (`install.sh`):** Never deletes or overwrites a file whose content is not proven to be
  Whisptastic's own (verified against `~/.local/share/whisptastic/.install-manifest.sha256` or known shipped hashes and
  templates). Foreign files and symlinks at legacy cleanup paths (`vox.svg`, `herdr-voice.desktop`, old symbolic icons,
  `herdr-voice` launchers/extensions) are kept untouched; symlinks or foreign files at any install target abort in
  preflight before copying anything. Differing files from genuine pre-manifest Whisptastic installs are backed up to
  `~/.local/share/whisptastic/.bak.<timestamp>/` before updating.
- **Protected `whisper.cpp` directory & atomic engine switch:** `install.sh` no longer modifies or recommends deleting
  `~/.local/src/whisper.cpp`. It now builds `whisper.cpp` v1.9.5 into Whisptastic's own versioned directory
  (`~/.local/share/whisptastic/engine/whisper.cpp-v1.9.5-d1be6fde11ac`), verifies commit, clean tree, and built binary
  checksums, and switches `~/.local/share/whisptastic/engine/current` atomically only after the build succeeds. Models
  live under `~/.local/share/whisptastic/models/` (importing SHA256-verified legacy copies from
  `~/.local/src/whisper.cpp/models/` without modifying them); `backend.py` keeps a read-only fallback for pre-migration
  installs.
- **Installer self-test exit status:** Failed unit tests now count as failures separately from optional hints and open
  items, exit non-zero in both normal and `--check` runs, and print failure diagnosis plus the exact retry command.
- **Claude Code 2.1.341 & Codex CLI 0.177.3 compatibility:** `claude-editor` now accepts both `claude-<uid>` and
  `claude-host-<uid>` prompt folders inside Whisptastic's private `TMPDIR`. `codex-editor` now accepts both
  `$CODEX_HOME/editor` and `<cwd>/.codex/editor` (verifying user ownership, rejecting group/world-writable directories,
  tightening `.codex/editor` to `0700`, and requiring `0600` regular draft files).

### Changed

- **License switched to `GPL-3.0-or-later`:** Replaced `LICENSE` with the official GNU General Public License v3.0 text
  (Copyright (C) 2026 LabHali), added `SPDX-License-Identifier: GPL-3.0-or-later` headers to all source files, made
  `THIRD_PARTY.md` fully bilingual with complete system component listings (`util-linux`, `libnotify`, Mesa RADV,
  `pci.ids`, and non-bundled system fonts note; bundled KDE Ocean sounds remain `CC-BY-SA-4.0`), and updated
  `CONTRIBUTING.md`.
- **Installer diagnostics and UX:** Names first-install prerequisites (`git`, system Python, C++ build tools, internet
  access, compile step, ~416 MB default model) before work starts; diagnoses Wayland, PipeWire, bubblewrap user
  namespaces, and `PATH` (showing absolute launcher paths when `~/.local/bin` is not on `PATH`); instructs users to
  rerun `./install.sh` after starting Pi or OMP for the first time; and makes `--check` distinguish a fresh first
  install from an incomplete or broken installation.
- **Documentation (`docs/`):** Aligned English and German docs on hand-over confirmation differences (editor tools
  confirm the draft file was written; Pi and OMP confirm in chat after session/editor verification), default shortcut
  wording (`Ctrl+Alt+V`, check with `whisptastic --key-test`, `xterm` exception), tested platforms and versions,
  privacy wording, and own-data-only uninstall instructions. Added automated installer safety and lifecycle tests in
  `test_install.py`.

## [1.14.2] - 2026-12-10

### Fixed

- `RelayGuardTests::test_user_editor_runs_as_a_child_that_holds_the_lock` now starts its child editor wrapper via
  `subprocess.Popen` instead of `os.fork()` in the multi-threaded test process, removing the Python `DeprecationWarning`
  while keeping the same lock, exit-code and daemon checks.

### Changed

- Updated the subtitle in the README banner and GitHub social preview (`docs/assets/banner.{svg,png}`,
  `docs/assets/social-preview.{svg,png}`) from "Local voice dictation for coding agents" to "Local voice dictation for
  Linux" to match the local-first README.
- Documented the remaining `PyGIDeprecationWarning: GLib.unix_signal_add_full is deprecated` as a known upstream
  PyGObject 3.56.3 import bug in the troubleshooting docs (English and German) with the one-line reproduction
  `python3 -W error::DeprecationWarning -c "from gi.repository import GLib"` instead of suppressing warnings.

## [1.14.1] - 2026-12-10

### Fixed

- Holding **Esc** (key repeat) on a long recording no longer confirms its own discard question. You must release and
  press Esc again to discard.
- The 1-minute recording-limit warning (and muted-mic / release-key notices) no longer overwrite the close confirmation
  question while it is active.
- A second close or discard confirmation in the mini view always switches back to the standard view so the question is
  never hidden.
- The terminal relay now disables core dumps (`RLIMIT_CORE=0`, `PR_SET_DUMPABLE=0`) after spawning the agent, matching
  the dictation window without affecting the agent process.
- Security docs updated to list all seven relay states (`again` included) and the relay's core-dump hardening; usage
  docs clarify that the repeat arrow button is in the standard view.

### Changed

- README (English and German) now introduces Whisptastic as a local Linux voice dictation tool that works standalone or
  with local-model and cloud terminal agents, rather than leading with Claude Code.

## [1.14.0] - 2026-12-10

### Added

- **Last dictation again.** The relay of the terminal agents keeps the last dictated text in its memory only (never
  in a file, a log or a notification, gone when the session ends). The studio view offers it with key **R** or an
  arrow button in the header, as long as nothing is recorded yet: the same text goes into the agent's draft again,
  with the usual waiting rules. Only with the floating layer, because the hand-over needs it.
- `whisptastic --key-test` says when the shell it runs in has no dictation relay (`claude --resume` and other
  agents started without `claude-voice`, `codex-voice`, `opencode-voice` or `aider-voice` ignore the key), and
  names the launchers. It only sees its own shell and says so. The troubleshooting pages name the cause and the fix.

### Changed

- **Esc and the close button (×) no longer discard a long take at once.** From 30 s of audio, also while the text is
  being recognized, the first press asks "Discard 00:45 of audio? Press Esc or × again." and the second press within
  2.5 s closes, like Backspace already did. Shorter takes close at once, and so do errors, the hand-over and signals
  (SIGHUP, SIGINT, SIGTERM). Progress texts no longer paint over the question.
- The window and the relay talk two more lines: the relay tells the window `{"state": "again"}` when it holds a last
  text, the window asks with `{"version": 1, "again": true}`. Old windows and old relays ignore them.

## [1.13.2] - 2026-11-24

### Fixed

- The model catalog tests run again in every test run. Since 1.1.0 they were skipped by mistake together with the
  optional speech engine tests, which still need `VOICE_INTEGRATION=1`.
- A test covers Claude sessions started before 1.7.0 (old `HERDR_VOICE_CLAUDE_TMP` folder name), so the hand-over to
  them stays checked.
- The dictation window tests end, reap and close every window they start; the test run no longer shows
  `ResourceWarning`s.

## [1.13.1] - 2026-11-24

### Fixed

- The right settings column keeps its width in every GTK theme. With Adwaita the microphone and model fields were
  2 and 6 pixels wider than the other rows; their text now fills the column and ends in … when it is too long.
- No GTK warning when the Hardware row opens or closes; screen readers get its open state as GTK expects it.

## [1.13.0] - 2026-11-24

### Added

- A **Hardware** row in the settings holds the graphics card switch and the processor threads. It is closed when the
  window opens and shows the chosen hardware: the graphics card with its name, or the processor with its threads.
  Mouse, Enter or Space open it, an arrow button in the column of the i buttons shows that it opens, and screen
  readers hear the summary and whether it is open.
- The settings list scrolls, so the window is about 690 pixels high instead of about 1,020.

### Changed

- The main button text has higher contrast in the dark theme. In the light theme the accent, recording, success and
  warning colours are darker and stay readable on a white background, and the main button and its key hint get
  darker, not lighter, under the pointer. In the dark theme the hover colour is clearly lighter.
- The keyboard focus ring is clearly visible in both themes.
- The Space mode buttons in the dictation window that are not selected light up under the pointer, like other
  buttons.
- In the settings, every control in the right column has the same width and lines up at both edges; switches and
  number fields sit at the right edge. A drop-down text that just fits keeps a gap to the arrow.
- More even spacing in the settings and the dictation window, no text smaller than 12 pixels, and labels and headings
  at most semibold.
- README banner and social preview without glow; the banner has a neutral border.
- New screenshots in the README and the usage guide, English and German, light and dark.

## [1.12.1] - 2026-11-24

### Changed

- The info card for spoken symbols lists one line per sign with only the words to say, for example "backslash,
  umgekehrter Schrägstrich" for `\`. Spellings and German case forms ("back slash", "umgekehrten Schrägstrich") are
  still recognised.

## [1.12.0] - 2026-11-24

### Added

- Spoken symbols are built in, as in macOS and Dragon dictation: "slash", "forward slash" or "Schrägstrich" write `/`,
  "backslash" or "umgekehrter Schrägstrich" write `\`, "percent sign" or "Prozentzeichen" write `%`, with every
  model and without a dictionary entry. "Percent" alone stays a word. A new switch in the settings turns them off,
  and an own dictionary entry for the same words wins.
- A dictated slash joins the words next to it, as in dictation apps: "src slash main" becomes `src/main` and
  "docs slash setup.md" becomes `docs/setup.md`. Other symbols keep their spaces, a slash
  next to punctuation too (after a full stop or a colon), and a slash the model wrote itself stays as it is. Path dots
  and drive letters join: `../src`, `~/.config`, `C:\Users`.
- Setup guide: a short note on local models in OpenCode and Aider, with links to their own docs. Local models are
  not tested regularly.

### Changed

- Wordmark: "tastic" uses the exact colours of the mark's wave, mirrored: the wave runs from violet to teal, the
  wordmark from teal back to violet. The logo starts and ends in violet and meets in teal. README banner and social
  preview are rendered again.
- Setup and development docs list the hardware class and the tested versions without patch levels and build dates.

### Fixed

- Dictionary: a replacement may write symbols only, for example `slash -> /`. Before, every side needed a letter or
  digit, so a slash could not be added. A word alone still needs one, symbols are no spelling hint for Whisper.
  A dictation that is only such a symbol (`%`) now reaches the terminal agents too, instead of counting as silence.
  Text that starts with `/`, `!` or `#` still gets `Dictation: ` in front, so it never runs as a command.
- Dictionary: a replacement may change capitals only, for example `opencode -> OpenCode`. Parakeet has no spelling
  hints, so this was the only way to fix its capitals.
- A dictionary file that fails while it is read no longer stops the dictation, it is skipped like an unusable one.
  The settings show it as unreadable instead of failing to open.
- A long dictation full of quotes or backslashes no longer gets lost on its way to the terminal agent. JSON doubles
  these characters, which pushed a valid text over the transport limit; the limit now allows for that, also for Pi
  and Oh My Pi. The text limit itself is unchanged.
- A dictation right at the size limit that starts with `/`, `!` or `#` is no longer accepted first and dropped at the
  hand-over: the limit now counts the `Dictation: ` in front.
- Editor hand-over: the dictation window reports "done" only after the editor wrote the draft. If it could not, the
  window reports "not taken" and the next dictation key offers the text again. An editor that ends in between gives
  the text back as well.
- `claude-voice` no longer passes its private umask (077) on to Claude Code: files Claude writes into a project get
  their usual modes again, as with the other launchers.
- A leftover temporary file of a crashed hand-over no longer blocks the next one.

### Security

- Sandboxes: `/dev` is read-only and the GPU cache tmpfs has a size limit, so a hostile engine can no longer fill the
  memory with file contents through many files below the per-file limit.
- The engine reads the recording through a read-only file descriptor, so it cannot change the audio a CPU retry
  transcribes again.
- Settings are saved through a fresh private temporary file (`0600`, never through an existing file or link). After
  a failed write it is removed.
- The terminal relay no longer stops on a key sequence with an absurdly long number in it (more than 4300 digits,
  for example pasted junk), which ended the agent session.
- Security docs: Whisper's sandbox also contains bash and cat, only the dictation window is marked not dumpable, and
  Aider keeps its own history files. The note on memory limits now names exactly what is limited: the sandbox
  filesystems, not a helper's own working memory.

## [1.11.0] - 2026-11-23

### Added

- **OpenCode and Aider**: start them with `opencode-voice` and `aider-voice`, dictate with Meta+Space or Ctrl+Alt+V.
  The text lands in the draft through each agent's own external editor, as with Claude Code and Codex. OpenCode gets
  one extra editor key for the session, Ctrl+Alt+G, next to its Ctrl+X E, so a dictation never types a letter into an
  open dialog. Tested with OpenCode 2.4.0 and aider 0.86.2.
- While an agent's terminal does not take single keys (Aider while it answers), Aider runs a program or asks a yes/no
  question, a finished dictation waits (up to 10 minutes) and goes into the draft as soon as the prompt is back.
- **The dictation window stays until the text has arrived** (claude-voice, codex-voice, opencode-voice, aider-voice).
  After Enter it shows "Inserting …", "Waiting for <agent>" while the text waits, a neutral note after 2 seconds and a
  red "Not taken" with the way out after 6 seconds (measured: every agent took the text within 0.3 seconds). It
  closes by itself once the agent took the text, an error after 30 seconds or with ×. The keyboard goes back to the
  terminal right after Enter. On a red error one Esc closes both the agent's open dialog and the window, and inserts
  nothing; the text stays for 10 minutes and the dictation key (named in the error) inserts it. The microphone and the
  one-window lock are free at once. Desktop notifications remain only for windows you already closed.
- **Error sound**, new in the settings under General: Off, Bell, Error or Error, distinct (default), with a play button
  and an info card. It plays when a recording or dictation fails or a text is not taken, also in Pi, OMP and without an
  agent when the window shows an error. The three sounds come
  unchanged from KDE's Ocean sound theme 6.8.3 (CC BY-SA 4.0, see THIRD_PARTY.md) and are played with `pw-play`.

### Changed

- One table (`bridge.AGENTS`) holds each terminal agent's name, editor key and draft file. The relay takes
  `--agent NAME`; `claude-voice` and `codex-voice` use it as well.
- The relay starts Whisptastic with `--relay`: the window writes the text as one line and then reads the handover state
  as short JSON lines on its stdin (`bridge.Dictation`). The window runs in its own session, so Ctrl+Z in the agent
  closes it instead of stopping it. KWin keeps a layer focused when it gives up the keyboard, so the window maps
  itself again without keyboard focus; the window you came from gets the keys back.
- `opencode-voice` runs OpenCode with a private server (`--standalone`) unless you pass `--server`, so OpenCode's
  background service never keeps the session's private folder.

### Fixed

- The unit tests remove their settings folder in `$XDG_RUNTIME_DIR` again.

## [1.10.1] - 2026-11-23

### Changed
- New logo: the wave now ends in a recording dot inside a ring, with two fine rings that open towards the wave.
  "tastic" in the wordmark runs from violet to teal. Updated app icon, README banner and social preview.
- The app header uses a small-size cut of the mark (one ring, heavier wave) so it stays clear at 22 px.

## [1.10.0] - 2026-11-22

### Changed
- Dictation in Claude Code and Codex now opens with **Meta+Space** or **Ctrl+Alt+V** instead of Ctrl+G. `claude-voice`
  and `codex-voice` start the agent behind a small terminal relay (`relay.py`) that takes only these keys out and
  passes everything else through unchanged. The conversation stays visible while you dictate, in Claude's classic and
  fullscreen mode. Ctrl+Alt+V works in any terminal and in tmux, zellij, screen or Herdr, Meta+Space where the
  terminal reports the Meta key (see the table in docs/setup.md).
- **Ctrl+G** is the agents' normal external editor again. It opens the editor from `$VISUAL` or `$EDITOR` you had
  before (`nano` if none was set). Only the relay's own Ctrl+G after a finished dictation brings the text in.
- Pi and OMP listen to the same two keys.
- `install.sh` removes the Herdr key binding of earlier versions (backup next to the config, a symlinked config stays a
  symlink). It never reloads the running Herdr, it tells you to run `herdr server reload-config`. `--herdr` is no longer
  needed and only prints a note.
- While Whisptastic is open, Enter typed into the agent's terminal is held back, so the draft cannot be sent by
  accident.
- A tool the agent runs that asks for an editor (for example `git commit` without `-m`) now fails at once instead of
  waiting for an editor nobody sees.

### Added
- **Dictation key** in the settings: click and press a key to replace Meta+Space, or Backspace for none. Ctrl+Alt+V
  always stays. Keys the terminal needs itself are refused, and the settings warn when the desktop already uses a key
  or only terminals with the kitty keyboard protocol can send it. Claude and Codex use a new key at once.
- **Dictionary** (`~/.config/whisptastic/dictionary.txt`, editable in the settings): words become a spelling hint for
  Whisper, `heard -> Word` lines replace whole words after recognition with every model.
- **Key test** `whisptastic --key-test`: press the dictation key and Whisptastic tells you whether it arrives as its own
  key in this terminal. If not, it names the layer that keeps it (desktop shortcut, terminal, Herdr, tmux, zellij,
  screen) and the fix for the terminal it found, for example the WezTerm setting `config.enable_kitty_keyboard = true`.
- `claude-voice` and `codex-voice` notice when the terminal has no kitty keyboard protocol while the extra key needs it,
  and tell you once per terminal in a desktop notification that the key would only arrive as ordinary input there.
- Desktop notification (`notify-send`) when the agent did not take the text or the dictation failed. The text is kept
  and the next dictation key offers it again for 10 minutes.
- Keys that legacy terminals send like a key the terminal needs are refused as the extra key: Ctrl+Shift+D (arrives as
  Ctrl+D) and the like, Ctrl+Alt+C, D, Z and the other reserved letters, Ctrl+Alt+I, J, M, H (Alt+Tab, Alt+Enter,
  Alt+Backspace).
- While the editor you opened yourself with Ctrl+G is open, a finished dictation waits until you close it, so the relay
  never presses Ctrl+G into that editor.

### Fixed
- Fullscreen Claude (`"tui": "fullscreen"`) no longer shows an empty screen while you dictate.
- Pi and OMP no longer hang at start when `settings.json` or a locale file is a pipe instead of a regular file.

## [1.9.1] - 2026-11-22

### Added
- Social preview image for the GitHub repository (`docs/assets/social-preview.png`, 1280×640, rendered from
  `social-preview.svg`).

## [1.9.0] - 2026-11-22

### Fixed
- Without an agent, a finished dictation showed an error instead of the text. The preview now opens as intended.
- Backspace while Whisptastic waits for the keys to be released discards the text again, as documented.
- Whisper models no longer assume German when they are started from Claude Code, Codex, the Pi/OMP key or the app
  menu. Without `/voice de` or `/voice en` they detect the language themselves. Parakeet is unchanged.
- Changing the microphone during the level test keeps exactly one recorder running, and Stop really stops it.
- Microphones that need a moment for their first samples (Bluetooth) no longer lose the take, and a slow recorder
  shutdown under load keeps the audio instead of discarding it.
- `claude-voice` finds Claude Code wherever it is installed (native installer, npm, package), not only in
  `~/.local/bin`.
- The Herdr key finds `herdr` on `PATH` like the installer does, so it works when Herdr is not in `~/.local/bin`.
- Two `claude-voice` starting at the same moment can no longer remove each other's draft folder.
- An undelivered text of the Herdr key is deleted when its Claude session ends.
- Updating straight from a version before 1.7.0 leaves the old editor path as a forwarder to the new one, so Claude
  sessions started back then keep dictating.
- A wrong type in `settings.json` (for example a list as Space mode) falls back to the default instead of stopping
  the start.
- The interface language follows the system locale on Debian, Ubuntu and GNOME too (`/etc/default/locale`,
  `~/.config/locale.conf`).
- Home folders with spaces work in the menu entry and the Herdr key. Paths with quotes, `$`, `` ` `` or `\` are
  refused with a clear message.

### Changed
- License terms of [PolyForm Shield 1.0.0](LICENSE) explained in README and CONTRIBUTING: free to use, also at
  work, but not as a competing product.
- `install.sh` checks that the whisper.cpp tag points to the expected commit before building it.
- `install.sh --check` ends with exit status 1 while items are open.
- `install.sh` removes partial model downloads of an interrupted run.
- Docs: where an undelivered text waits, and that tools started inside `claude-voice` share its small temporary
  folder in RAM.
- New: `CONTRIBUTING.md`, issue forms. Ideas and bug reports are welcome as text, code contributions are not accepted.

## [1.8.0] - 2026-11-22

First steps beyond Fedora. Debian 13, Ubuntu 24.04 and Arch Linux are tested in containers (installer, unit tests,
speech recognition on the CPU). Recording, GPU and the interface are not tested there yet.

### Added
- The sandboxes find the system libraries where the distribution keeps them (`/usr/lib64`,
  `/usr/lib/x86_64-linux-gnu` or `/usr/lib`), the launcher finds `gtk4-layer-shell` the same way.
- `install.sh` detects dnf, apt and pacman and prints the matching package names. All checks look at commands and
  files instead of package names.

### Changed
- Ctrl+G is the default dictation key for Claude Code and Codex, it does not depend on terminal settings. Ctrl+Alt+V
  stays optional.
- `install.sh` no longer lists terminal or Claude key bindings as open items, they are optional.
- `install.sh`, launchers and internal error messages are in English.

## [1.7.0] - 2026-11-22

Codex support. Program, settings and launchers are consistently named `whisptastic`.

### Added
- Codex: `codex-voice` starts Codex with Whisptastic as its external editor, dictate with Ctrl+G. Measured with
  codex-cli 0.165.0: Codex keeps the conversation on screen during dictation, the text is appended to the draft,
  nothing is sent. New file `codex-editor`, host name `Codex`.
- `bridge.py`: shared part of the editor adapters (start Whisptastic, open the draft safely, append, drop keys typed
  meanwhile). `claude-editor` uses it as well.
- Tests for the Codex adapter and the shared draft hand-over.

### Changed
- Internal names moved from `herdr-voice` to `whisptastic`: program folder `~/.local/share/whisptastic/`, settings
  `~/.config/whisptastic/`, launcher `~/.local/bin/whisptastic`, extensions `whisptastic.ts`, environment variable
  `WHISPTASTIC_CLAUDE_TMP`. `install.sh` moves old settings, removes old launchers and extensions (only if their content
  is Whisptastic's) and switches the Herdr key binding, with a backup.
- Claude sessions started with `claude-voice` before 1.7.0 keep dictating, also through the Herdr key. Sessions
  started afterwards use the new names.
- One error message for both editor adapters (`editor.failed`).
- `install.sh`: the Herdr line is replaced literally and checked afterwards, paths are compared resolved
  (`pwd -P`), `--check` no longer writes a Python cache.
- `codex-voice` creates Codex' draft folder private (Codex itself follows the umask, measured 0755 under umask 022)
  and stops if it would call itself through a second copy in PATH.
- The "no recognition model" hint points to `./install.sh`.

### Fixed
- GPU name: `pci.ids` writes "Graphics" after the last model for some cards (for example
  "Radeon 740M / 760M / 780M Graphics"). Matching the GPU through the CPU name now works there too.
- A hardware test read the host's `pci.ids` instead of its test file.

## [1.6.2] - 2026-11-22

### Added
- `LICENSE` (PolyForm Shield 1.0.0), `THIRD_PARTY.md` (third-party components, licenses, attribution for NVIDIA
  Parakeet), `SECURITY.md` (private vulnerability reports).
- English documentation next to the German one, with a language switch at the top.
- Screenshots in `docs/screenshots/` (standard, mini, settings, English/German, light/dark matching GitHub's theme).
- Continuous integration on GitHub (`.github/workflows/tests.yml`): Fedora 44 in a container, GTK on a headless
  weston, checks of the shell scripts and the model catalog. Read-only permissions, action pinned by commit hash.

### Fixed
- Two tests silently needed an installed model and failed on a fresh system.

## [1.6.1] - 2026-11-22

### Fixed
- With several monitors Whisptastic opened bottom left instead of at the chosen position. KWin reports the monitor
  only once a surface shows something, and Whisptastic stayed fully transparent until it was placed, waiting for exactly
  that report. It now uses 1 % opacity until placed (not visible) and places itself again on every monitor report.
  Checked live on several monitors: all four positions in standard and mini view, and switching through the settings.
- When the sound stopped while the display buffer was half full, the level display froze and the mute warning never
  came. It now falls to silence after 0.3 s. Minimum buffer 75 ms instead of 50 ms, so a late timer tick does not make
  the display stutter. The smoothing animation ends safely when the settings close.

### Changed
- Level test: 36 narrow segments instead of 10 wide ones, as wide as the fields. The edge glides with every frame
  (a partial segment lights up proportionally) instead of jumping in 25 ms steps. Nothing is drawn without movement.

### Added
- Model documentation: how models are added, all catalog fields, step-by-step guide and measuring method. It states
  that the app checks only the size at start and that `install.sh` checks the SHA256 on download.

## [1.6.0] - 2026-11-22

### Added
- Position **screen centre** (`placement: "center"`), vertically centred between the panels.

### Changed
- The level display reacts about twice as fast. `pw-record` wrote through its stdio buffer only every 128 ms
  (4096 bytes). With coreutils' `libstdbuf` (like `stdbuf -o0`, mounted read-only into the sandbox) sound arrives
  about every 43 ms, measured through the sandbox. Without the library it stays at 128 ms.
- The display buffer follows the measured packet size: 75 ms instead of a fixed 150 ms.
- Level test: the bar rises in about 50 ms (before about 75 ms) and falls in about 200 ms (before about 300 ms).

## [1.5.0] - 2026-11-22

### Added
- Setting **Position** (Controls): top centre, bottom centre or last position. Saved as `placement`. If the value is
  missing or invalid, last position applies (the previous behaviour). Dragging the window away from top or bottom
  switches the setting to last position.

### Changed
- The small view is called "Mini" instead of "Pill".
- Toggle button: picture-in-picture icon without text, back with outward arrows. Icons now live in `icons/`
  (`whisptastic-mini-symbolic.svg`, `whisptastic-expand-symbolic.svg`), the only icon search path. `install.sh` removes
  the two files from 1.4.0.

### Fixed
- A click with a slight wobble (up to 4 px) no longer moves the window or switches top/bottom to last position.
- Top waits for the measured free height (without panels). Until then the window sits at the bottom instead of half
  over the top panel.
- The Position row only shows when Whisptastic places itself (gtk4-layer-shell), otherwise it would have no effect.

## [1.4.0] - 2026-11-22

### Added
- Setting **View on open** (Controls): standard or pill. Saved as `start_view` in settings.json. If the value is
  missing or invalid, Whisptastic opens in the standard view as before.

### Changed
- The button to the pill view was a down arrow right next to the arrow of the microphone menu and read like a second
  drop-down. It is now a labelled "Pill" button with a capsule icon, and a window icon leads back. Own icons
  `whisptastic-pill-symbolic.svg` and `whisptastic-studio-symbolic.svg`.
- The record button shows a red dot like common recording apps. The pause button stays neutral.
- The visible name "Studio" is now "Standard" (the code name `studio` stays).

## [1.3.1] - 2026-11-22

Security and stability fixes.

### Fixed
- Esc with the microphone menu open closed the whole app including the recording, Space/Enter started or finished a
  dictation behind the menu. Keys now belong to the open menu, Esc only closes the menu.
- The menu works with the keyboard, keyboard focus shows a subtle grey ring (never blue) instead of nothing.
- `install.sh` went on with half a catalog when `models.json` was broken. It now runs the same strict check as the app
  (all fields with type, exactly one default model, no duplicates) and stops otherwise.
- A broken catalog entry (for example a word error rate given as text) could keep the app from starting. It is now
  skipped. `"model": []` in settings.json crashed the transcription.
- The app only uses a model whose size matches the catalog exactly.
- Downloads: folder inside the model directory (atomic move), size limit, HTTPS only, also for redirects.
- `--herdr`: if Herdr rejects the changed config, the previous state is restored.
- `--model ""` reports "unknown model".
- Hardware: unreadable sysfs data no longer crashes, "Intel Arc Graphics" instead of "Intel Intel …", with Intel plus
  AMD the AMD card is named. Detection runs every time the settings open, the useless extra call at start is gone.
- Level: the high-pass starts on the signal (no jump with a DC offset), room noise rises only 2 dB/s (continuous speech
  does not empty the bar), timing error in the FramePacer (0.025/0.025 gave 0).
- Microphone menu: one PipeWire query instead of three, a hint instead of a silent refusal during a recording.
- `claude-editor`: a deleted working folder no longer breaks the dictation. On SIGTERM/SIGHUP Claude's screen is
  restored anyway.

### Changed
- Note on 1.1.0: Whisper Turbo and Small show up in the list when installed (before only through settings.json). The
  info card names their weaker measurements.

## [1.3.0] - 2026-11-22

### Added
- Hardware detection every time the settings open: CPU with cores and threads, GPU with its name from the system's
  `pci.ids`. Only `/proc` and `/sys`, no external program, measured 1.3 to 1.5 ms.
- The settings show, for example, "AMD Radeon 780M · Vulkan" instead of a fixed "AMD · Vulkan", and for other cards
  why they are not used (not supported, Vulkan build missing, no card).
- New row "Processor" with model, cores and threads. The thread count can be set when the GPU is off.

## [1.2.0] - 2026-11-22

### Added
- Pick the microphone right in the main window: the microphone chip opens a menu with "Automatic" and all connected
  microphones (check mark on the chosen one), "Level test and settings …" at the bottom. The chip is locked during a
  recording. A running segment keeps its device.

### Changed
- Main window and settings build the microphone list with the same function (`microphone_choices`).

## [1.1.1] - 2026-11-22

### Fixed
- The level test in the settings jumped between full and empty. Measured: the recorder writes audio in 128 ms blocks,
  the display asked every 50 ms and saw nothing new in 22 of 38 polls, which read as silence. Every new 25 ms piece is
  now read and played out evenly (150 ms buffer).
- The level bar follows the real loudness: fixed dB scale (−60 to −9 dBFS) instead of auto-scaling, speech level (RMS)
  after a 100 Hz high-pass, noise gate 6 dB above the room noise, fast attack, soft release, peak mark for 0.8 s. The
  traffic light uses the same values.
- The waveform in the dictation window uses the same gapless data stream.

## [1.1.0] - 2026-11-22

### Added
- Several local models: catalog `models.json` (Parakeet Compact/Precise, Whisper Turbo/Medium/Small/Base) with SHA256.
  Every installed model shows up in the settings automatically.
- `./install.sh --list-models` and `./install.sh --model <id>`.

### Changed
- Info button (i) next to the model: a card with name, recommendation and aligned facts (languages, word errors,
  speed, size) instead of a plain text block. Values not measured yet say so.
- The row subtitle names the model actually chosen instead of a fixed "Parakeet v3".

## [1.0.1] - 2026-11-22

### Fixed
- Settings: hovering turned the text in every drop-down blue. The cause was Breeze's `row.activatable:hover` rule,
  which also hits the value row inside a drop-down. Measured: up to 6,000 blue pixels per field before, 0 after (light
  and dark, all states).

## [1.0.0] - 2026-11-22

First release.

### Added
- Dictation overlay for Pi, OMP and Claude Code, local recognition with whisper.cpp (Parakeet TDT 0.6B v3).
- Recording and recognition in sandboxes without network, audio only as a nameless file in memory.
- Text always lands as an editable draft, never sent automatically.
- Settings: microphone with live test, model, GPU (AMD/Vulkan), threads, Space mode, language (English/German).
- `install.sh` with `--check` and `--herdr`.

[Unreleased]: https://github.com/LabHali/whisptastic/compare/v1.16.0...HEAD
[1.16.0]: https://github.com/LabHali/whisptastic/compare/v1.13.2...v1.16.0
[1.15.0]: https://github.com/LabHali/whisptastic/compare/v1.13.2...v1.16.0
[1.14.2]: https://github.com/LabHali/whisptastic/compare/v1.13.2...v1.16.0
[1.14.1]: https://github.com/LabHali/whisptastic/compare/v1.13.2...v1.16.0
[1.14.0]: https://github.com/LabHali/whisptastic/compare/v1.13.2...v1.16.0
[1.13.2]: https://github.com/LabHali/whisptastic/compare/v1.13.1...v1.13.2
[1.13.1]: https://github.com/LabHali/whisptastic/compare/v1.13.0...v1.13.1
[1.13.0]: https://github.com/LabHali/whisptastic/compare/v1.12.1...v1.13.0
[1.12.1]: https://github.com/LabHali/whisptastic/compare/v1.12.0...v1.12.1
[1.12.0]: https://github.com/LabHali/whisptastic/compare/v1.11.0...v1.12.0
[1.11.0]: https://github.com/LabHali/whisptastic/compare/v1.10.1...v1.11.0
[1.10.1]: https://github.com/LabHali/whisptastic/compare/v1.10.0...v1.10.1
[1.10.0]: https://github.com/LabHali/whisptastic/compare/v1.9.1...v1.10.0
[1.9.1]: https://github.com/LabHali/whisptastic/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/LabHali/whisptastic/compare/v1.8.0...v1.9.0
[1.8.0]: https://github.com/LabHali/whisptastic/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/LabHali/whisptastic/compare/v1.6.2...v1.7.0
[1.6.2]: https://github.com/LabHali/whisptastic/compare/v1.6.1...v1.6.2
[1.6.1]: https://github.com/LabHali/whisptastic/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/LabHali/whisptastic/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/LabHali/whisptastic/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/LabHali/whisptastic/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/LabHali/whisptastic/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/LabHali/whisptastic/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/LabHali/whisptastic/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/LabHali/whisptastic/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/LabHali/whisptastic/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/LabHali/whisptastic/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/LabHali/whisptastic/releases/tag/v1.0.0
