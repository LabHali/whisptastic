# Security

**English** · [German](#deutsch)

Whisptastic records sound and writes text into chat applications. Please do **not** report security issues as a public
issue. Report them privately via GitHub: **Security › Report a vulnerability** in this repository. That option appears
once private vulnerability reporting is switched on for the repository.

Helpful: affected version (`VERSION`), steps to reproduce, expected and actual behaviour. Reports usually get an answer
within a week. Only the latest version is supported.

How Whisptastic is sandboxed and which residual risks are accepted on purpose: [docs/security.md](docs/security.md).

### GitHub settings and release integrity

The repository is set up so that:

- only actions from GitHub and from this repository may run, and every action is referenced by its full commit SHA;
- the default `GITHUB_TOKEN` has read-only permission, and workflows cannot approve pull requests;
- pull requests are switched off, so no workflow runs for an outside pull request.

The workflow uses only `actions/checkout`, pinned to a full commit SHA.

Once the repository is public, secret scanning with push protection and rulesets for `main` and for `v*` tags are
switched on. The rulesets block deleting, force-pushing and moving `main` and published version tags.

New GitHub releases published after immutable releases were enabled are marked **Immutable** on GitHub. Their associated tag and attached files cannot be moved, deleted, or replaced while that release exists. The release title and notes remain editable. This does not retroactively protect earlier releases or tags; check the GitHub release page for the immutable indicator rather than assuming every version is protected.

References: [GitHub Actions permissions](https://docs.github.com/en/rest/actions/permissions), [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases).

## Deutsch

Whisptastic nimmt Ton auf und schreibt Text in Chat-Programme. Sicherheitslücken bitte **nicht** als öffentliches Issue
melden, sondern privat über GitHub: Reiter **Security › Report a vulnerability** in diesem Repository. Diese Option
erscheint, sobald die private Sicherheitsmeldung für das Repository eingeschaltet ist.

Hilfreich sind: betroffene Version (`VERSION`), Schritte zum Nachstellen, erwartetes und tatsächliches Verhalten. Meldungen
werden in der Regel innerhalb einer Woche beantwortet. Unterstützt wird jeweils nur die neueste Version.

Wie Whisptastic abgeschottet ist und welche Restrisiken bewusst akzeptiert sind: [docs/de/sicherheit.md](docs/de/sicherheit.md).

### GitHub-Einstellungen und Integrität von Releases

Das Repository ist so eingerichtet, dass:

- nur Actions von GitHub und aus diesem Repository laufen dürfen und jede Action über ihre vollständige Commit-SHA referenziert wird;
- das Standardtoken `GITHUB_TOKEN` nur Leserechte hat und Workflows keine Pull Requests genehmigen können;
- Pull Requests ausgeschaltet sind, sodass für fremde Pull Requests kein Workflow läuft.

Der Workflow verwendet nur `actions/checkout`, angeheftet an eine vollständige Commit-SHA.

Sobald das Repository öffentlich ist, sind Secret Scanning mit Push-Schutz sowie Regeln (Rulesets) für `main` und für
`v*`-Tags eingeschaltet. Die Regeln verhindern, dass `main` und veröffentlichte Versionstags gelöscht, per Force-Push
überschrieben oder verschoben werden.

Neue GitHub-Releases, die nach Aktivierung der Unveränderlichkeit veröffentlicht werden, sind auf GitHub als **Immutable** gekennzeichnet. Ihr zugehöriger Tag und angehängte Dateien können nicht verschoben, gelöscht oder ersetzt werden, solange das Release besteht. Titel und Release-Notizen bleiben bearbeitbar. Frühere Releases und Tags werden nicht rückwirkend geschützt. Prüfe daher die Immutable-Kennzeichnung auf der GitHub-Release-Seite, statt anzunehmen, dass jede Version geschützt ist.

Quellen: [GitHub-Actions-Berechtigungen](https://docs.github.com/en/rest/actions/permissions), [unveränderliche Releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases).
