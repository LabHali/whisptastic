# Third-party components · Fremde Bestandteile

Whisptastic itself is licensed under PolyForm Shield 1.0.0 (see `LICENSE`). It bundles **no** third-party code and **no** model weights.
The only bundled third-party files are three sounds (see below). Everything else below is downloaded on your own machine from the original source or is part of the operating system. The
respective project licenses apply.

Whisptastic selbst steht unter der PolyForm Shield 1.0.0 (siehe `LICENSE`). Es enthält **keinen** fremden Code und **keine**
Modellgewichte. Mitgeliefert sind nur drei fremde Töne (siehe unten). Alles andere wird auf dem eigenen Rechner aus der Originalquelle geladen oder ist Teil des
Betriebssystems. Es gelten die Lizenzen der jeweiligen Projekte.

| Bestandteil | Woher | Lizenz | Nutzung |
|---|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (mit ggml, `parakeet-cli`) | `install.sh` klont den festen Tag von GitHub, prüft den Commit und baut lokal | MIT | Spracherkennung |
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) von NVIDIA, ggml-Fassung von [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF) | `install.sh` lädt von Hugging Face, prüft SHA256 | CC-BY-4.0 (Gewichte © NVIDIA) | Standardmodell |
| [Whisper](https://github.com/openai/whisper)-Modelle von OpenAI, ggml-Fassung von [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) | nur auf Wunsch per `install.sh --model`, SHA256-geprüft | MIT | optionale Modelle |
| GTK 4, PyGObject | Systempakete | LGPL-2.1-or-later | Oberfläche |
| pycairo | Systempaket | LGPL-2.1-only oder MPL-1.1 | Zeichenfläche (Wellenform, Pegel) |
| [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell) | Systempaket | MIT | schwebende Ebene unter Wayland |
| PipeWire (`pw-record`, `pw-dump`, `pw-play`) | Systempaket | MIT | Aufnahme, Geräteliste, Fehlerton |
| bubblewrap | Systempaket | LGPL-2.0-or-later | Sandboxen |
| Drei Töne aus KDE [ocean-sound-theme](https://invent.kde.org/plasma/ocean-sound-theme) 6.8.3: `bell-window-system.oga`, `dialog-error.oga`, `dialog-error-serious.oga` | unverändert in `sounds/` mitgeliefert, je mit `.license`-Datei | CC-BY-SA-4.0 (© 2023 Guilherme Marçal Silva), Text in `LICENSES/CC-BY-SA-4.0.txt` | Fehlerton |
| coreutils `libstdbuf` | Systempaket | GPL-3.0-or-later | ungepufferte Aufnahme (nur zur Laufzeit geladen, nicht mitgeliefert) |

Attribution for the Parakeet weights under CC-BY-4.0: "Parakeet TDT 0.6B v3" © NVIDIA Corporation, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Converted to ggml by ggml-org. Whisptastic does not modify
the weights.

Attribution for the error sounds under CC-BY-SA-4.0: "bell-window-system", "dialog-error" and "dialog-error-serious"
from the Ocean sound theme of KDE Plasma (ocean-sound-theme 6.8.3, https://invent.kde.org/plasma/ocean-sound-theme)
© 2023 Guilherme Marçal Silva, licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Whisptastic ships them unchanged.

Product names mentioned (Claude Code, Codex, OpenCode, Aider, Ollama, Pi, OMP, Herdr, Google, Gemini, KDE, Fedora, NVIDIA, OpenAI, Hugging Face and others) belong to
their owners and are only used to describe what Whisptastic works with. Whisptastic is not affiliated with any of them.

Namensnennung für die Parakeet-Gewichte nach CC-BY-4.0: „Parakeet TDT 0.6B v3“ © NVIDIA Corporation, lizenziert
unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). In ggml umgewandelt von ggml-org. Whisptastic
verändert die Gewichte nicht.

Namensnennung für die Fehlertöne nach CC-BY-SA-4.0: „bell-window-system“, „dialog-error“ und „dialog-error-serious“
aus dem Ocean-Klangthema von KDE Plasma (ocean-sound-theme 6.8.3, https://invent.kde.org/plasma/ocean-sound-theme)
© 2023 Guilherme Marçal Silva, lizenziert unter [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Whisptastic liefert sie unverändert mit.

Genannte Produktnamen (Claude Code, Codex, OpenCode, Aider, Ollama, Pi, OMP, Herdr, Google, Gemini, KDE, Fedora, NVIDIA, OpenAI, Hugging Face und andere) gehören
ihren Inhabern und dienen nur der Beschreibung, womit Whisptastic zusammenarbeitet. Whisptastic ist mit keinem dieser
Anbieter verbunden.
