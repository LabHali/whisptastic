# Third-party components · Fremde Bestandteile

Whisptastic itself is licensed under PolyForm Shield 1.0.0 (see `LICENSE`). It bundles **no** third-party code and **no** model weights.
Everything below is downloaded on your own machine from the original source or is part of the operating system. The
respective project licenses apply.

Whisptastic selbst steht unter der PolyForm Shield 1.0.0 (siehe `LICENSE`). Es enthält **keinen** fremden Code und **keine**
Modellgewichte. Alles Folgende wird auf dem eigenen Rechner aus der Originalquelle geladen oder ist Teil des
Betriebssystems. Es gelten die Lizenzen der jeweiligen Projekte.

| Bestandteil | Woher | Lizenz | Nutzung |
|---|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (mit ggml, `parakeet-cli`) | `install.sh` klont den festen Tag von GitHub, prüft den Commit und baut lokal | MIT | Spracherkennung |
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) von NVIDIA, ggml-Fassung von [ggml-org/parakeet-GGUF](https://huggingface.co/ggml-org/parakeet-GGUF) | `install.sh` lädt von Hugging Face, prüft SHA256 | CC-BY-4.0 (Gewichte © NVIDIA) | Standardmodell |
| [Whisper](https://github.com/openai/whisper)-Modelle von OpenAI, ggml-Fassung von [ggerganov/whisper.cpp](https://huggingface.co/ggerganov/whisper.cpp) | nur auf Wunsch per `install.sh --model`, SHA256-geprüft | MIT | optionale Modelle |
| GTK 4, PyGObject | Systempakete | LGPL-2.1-or-later | Oberfläche |
| [gtk4-layer-shell](https://github.com/wmww/gtk4-layer-shell) | Systempaket | MIT | schwebende Ebene unter Wayland |
| PipeWire (`pw-record`, `pw-dump`) | Systempaket | MIT | Aufnahme, Geräteliste |
| bubblewrap | Systempaket | LGPL-2.0-or-later | Sandboxen |
| coreutils `libstdbuf` | Systempaket | GPL-3.0-or-later | ungepufferte Aufnahme (nur zur Laufzeit geladen, nicht mitgeliefert) |

Attribution for the Parakeet weights under CC-BY-4.0: "Parakeet TDT 0.6B v3" © NVIDIA Corporation, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Converted to ggml by ggml-org. Whisptastic does not modify
the weights.

Product names mentioned (Claude Code, Codex, Pi, OMP, Herdr, KDE, Fedora, NVIDIA, OpenAI, Hugging Face and others) belong to
their owners and are only used to describe what Whisptastic works with. Whisptastic is not affiliated with any of them.

Namensnennung für die Parakeet-Gewichte nach CC-BY-4.0: „Parakeet TDT 0.6B v3“ © NVIDIA Corporation, lizenziert
unter [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). In ggml umgewandelt von ggml-org. Whisptastic
verändert die Gewichte nicht.

Genannte Produktnamen (Claude Code, Codex, Pi, OMP, Herdr, KDE, Fedora, NVIDIA, OpenAI, Hugging Face und andere) gehören
ihren Inhabern und dienen nur der Beschreibung, womit Whisptastic zusammenarbeitet. Whisptastic ist mit keinem dieser
Anbieter verbunden.
