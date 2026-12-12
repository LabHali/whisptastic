# Third-party components · Fremde Bestandteile

**English** · [Deutsch](#deutsch)

Whisptastic itself is licensed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**, Copyright (C) 2026 LabHali (see [`LICENSE`](LICENSE)). It bundles **no** third-party code and **no** model weights.
The only bundled third-party files are three error sounds (under `CC-BY-SA-4.0`, see below). Everything else below is downloaded on your own machine from the original source or is part of the operating system. The respective project licenses apply. System fonts referenced by name (`Cantarell`, `JetBrains Mono`) are **not** bundled.

| Component | Source | License | Use |
|---|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (with ggml, `whisper-cli`, `parakeet-cli`) | `install.sh` clones the pinned tag from GitHub, verifies the commit and builds locally | MIT | Speech recognition |
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) by NVIDIA, ggml conversion by [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF) | `install.sh` downloads from Hugging Face, verifies size and SHA256 | CC-BY-4.0 (weights © NVIDIA) | Default model |
| [Whisper](https://github.com/openai/whisper) models by OpenAI, ggml conversion by [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) | Optional via `install.sh --model`, size and SHA256 verified | MIT | Optional models |
| GTK 4, PyGObject | System packages | LGPL-2.1-or-later | User interface |
| Pycairo (`python3-cairo`) | System package | LGPL-2.1-only OR MPL-1.1 | Canvas drawing (waveform, level meter) |
| [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell) | Optional system package | MIT | Floating overlay layer on Wayland |
| PipeWire (`pw-record`, `pw-dump`, `pw-play`) | System package | MIT | Audio capture, device list, error sound |
| bubblewrap (`bwrap`) | System package | LGPL-2.0-or-later | Sandboxes |
| `util-linux` (`prlimit`, `flock`, `findmnt`) | System package | GPL-2.0-or-later | Resource limits, file locks, tmpfs check |
| `coreutils` `libstdbuf` | System package | GPL-3.0-or-later | Unbuffered capture (loaded at runtime only, not bundled) |
| `libnotify` (`notify-send`) | Optional system package | LGPL-2.1-or-later | Desktop notice when an agent did not take a text |
| Mesa RADV Vulkan driver & `pci.ids` (`hwdata` / `pciutils`) | Optional system packages / system data | MIT / BSD-3-Clause / GPL-2.0-or-later | Optional AMD GPU recognition and GPU display names |
| Three sounds from KDE [ocean-sound-theme](https://invent.kde.org/plasma/ocean-sound-theme) 6.8.3: `bell-window-system.oga`, `dialog-error.oga`, `dialog-error-serious.oga` | Shipped unchanged in `sounds/`, each with `.license` file | CC-BY-SA-4.0 (© 2023 Guilherme Marçal Silva), text in `LICENSES/CC-BY-SA-4.0.txt` | Error sound |

Attribution for the Parakeet weights under CC-BY-4.0: "Parakeet TDT 0.6B v3" © NVIDIA Corporation, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Converted to ggml by ggml-org. Whisptastic does not modify
the weights.

Attribution for the error sounds under CC-BY-SA-4.0: "bell-window-system", "dialog-error" and "dialog-error-serious"
from the Ocean sound theme of KDE Plasma (ocean-sound-theme 6.8.3, https://invent.kde.org/plasma/ocean-sound-theme)
© 2023 Guilherme Marçal Silva, licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Whisptastic ships them unchanged.

Whisptastic is an independent project and is not affiliated with or endorsed by Anthropic, OpenAI, NVIDIA, Google, KDE,
Fedora, Hugging Face, or the makers of Claude Code, Codex, OpenCode, Aider, Ollama, Pi, OMP, Cursor, or Herdr. Their
names are only used to describe what Whisptastic works with.

---

## Deutsch

Whisptastic selbst steht unter der **GNU General Public License v3.0 oder neuer (`GPL-3.0-or-later`)**, Copyright (C) 2026 LabHali (siehe [`LICENSE`](LICENSE)). Es enthält **keinen** fremden Code und **keine** Modellgewichte.
Mitgeliefert sind nur drei fremde Fehlertöne (unter `CC-BY-SA-4.0`, siehe unten). Alles andere wird auf dem eigenen Rechner aus der Originalquelle geladen oder ist Teil des Betriebssystems. Es gelten die Lizenzen der jeweiligen Projekte. Nur per Namen referenzierte Systemschriften (`Cantarell`, `JetBrains Mono`) werden **nicht** mitgeliefert.

| Bestandteil | Woher | Lizenz | Nutzung |
|---|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (mit ggml, `whisper-cli`, `parakeet-cli`) | `install.sh` klont den festen Tag von GitHub, prüft den Commit und baut lokal | MIT | Spracherkennung |
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) von NVIDIA, ggml-Fassung von [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF) | `install.sh` lädt von Hugging Face, prüft Größe und SHA256 | CC-BY-4.0 (Gewichte © NVIDIA) | Standardmodell |
| [Whisper](https://github.com/openai/whisper)-Modelle von OpenAI, ggml-Fassung von [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) | nur auf Wunsch per `install.sh --model`, Größe und SHA256 geprüft | MIT | optionale Modelle |
| GTK 4, PyGObject | Systempakete | LGPL-2.1-or-later | Oberfläche |
| Pycairo (`python3-cairo`) | Systempaket | LGPL-2.1-only oder MPL-1.1 | Zeichenfläche (Wellenform, Pegel) |
| [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell) | optionales Systempaket | MIT | schwebende Ebene unter Wayland |
| PipeWire (`pw-record`, `pw-dump`, `pw-play`) | Systempaket | MIT | Aufnahme, Geräteliste, Fehlerton |
| bubblewrap (`bwrap`) | Systempaket | LGPL-2.0-or-later | Sandboxen |
| `util-linux` (`prlimit`, `flock`, `findmnt`) | Systempaket | GPL-2.0-or-later | Ressourcenlimits, Dateisperren, tmpfs-Prüfung |
| `coreutils` `libstdbuf` | Systempaket | GPL-3.0-or-later | ungepufferte Aufnahme (nur zur Laufzeit geladen, nicht mitgeliefert) |
| `libnotify` (`notify-send`) | optionales Systempaket | LGPL-2.1-or-later | Desktop-Meldung, wenn ein Agent keinen Text übernommen hat |
| Mesa RADV Vulkan-Treiber & `pci.ids` (`hwdata` / `pciutils`) | optionale Systempakete / Systemdaten | MIT / BSD-3-Clause / GPL-2.0-or-later | optionale AMD-GPU-Erkennung und GPU-Anzeigenamen |
| Drei Töne aus KDE [ocean-sound-theme](https://invent.kde.org/plasma/ocean-sound-theme) 6.8.3: `bell-window-system.oga`, `dialog-error.oga`, `dialog-error-serious.oga` | unverändert in `sounds/` mitgeliefert, je mit `.license`-Datei | CC-BY-SA-4.0 (© 2023 Guilherme Marçal Silva), Text in `LICENSES/CC-BY-SA-4.0.txt` | Fehlerton |

Namensnennung für die Parakeet-Gewichte nach CC-BY-4.0: „Parakeet TDT 0.6B v3“ © NVIDIA Corporation, lizenziert
unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). In ggml umgewandelt von ggml-org. Whisptastic
verändert die Gewichte nicht.

Namensnennung für die Fehlertöne nach CC-BY-SA-4.0: „bell-window-system“, „dialog-error“ und „dialog-error-serious“
aus dem Ocean-Klangthema von KDE Plasma (ocean-sound-theme 6.8.3, https://invent.kde.org/plasma/ocean-sound-theme)
© 2023 Guilherme Marçal Silva, lizenziert unter [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Whisptastic liefert sie unverändert mit.

Whisptastic ist ein unabhängiges Projekt und nicht mit Anthropic, OpenAI, NVIDIA, Google, KDE, Fedora, Hugging Face
oder den Machern von Claude Code, Codex, OpenCode, Aider, Ollama, Pi, OMP, Cursor oder Herdr verbunden oder von ihnen
unterstützt. Ihre Namen dienen nur dazu zu beschreiben, womit Whisptastic zusammenarbeitet.
