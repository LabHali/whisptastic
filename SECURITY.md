# Security

**English** · [German](#deutsch)

Whisptastic records sound and writes text into chat applications. Please do **not** report security issues as a public
issue. Report them privately via GitHub: **Security › Report a vulnerability** in this repository.

Helpful: affected version (`VERSION`), steps to reproduce, expected and actual behaviour. Reports usually get an answer
within a week. Only the latest version is supported.

How Whisptastic is sandboxed and which residual risks are accepted on purpose: [docs/security.md](docs/security.md).

### GitHub Actions and release integrity

This private repository allows only actions from its own repository and GitHub, and requires actions to be referenced by a full commit SHA. The two checked workflow versions currently use only `actions/checkout` at a full SHA. The default `GITHUB_TOKEN` permission is read-only, workflows cannot approve pull requests, and workflows triggered by private-fork pull requests do not run or receive write tokens, secrets, or variables.

New GitHub releases published after immutable releases were enabled are marked **Immutable** on GitHub. Their associated tag and attached files cannot be moved, deleted, or replaced while that release exists. The release title and notes remain editable. This does not retroactively protect earlier releases or tags; check the GitHub release page for the immutable indicator rather than assuming every version is protected.

References: [GitHub Actions permissions](https://docs.github.com/en/rest/actions/permissions), [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases).

## Deutsch

Whisptastic nimmt Ton auf und schreibt Text in Chat-Programme. Sicherheitslücken bitte **nicht** als öffentliches Issue
melden, sondern privat über GitHub: Reiter **Security › Report a vulnerability** in diesem Repository.

Hilfreich sind: betroffene Version (`VERSION`), Schritte zum Nachstellen, erwartetes und tatsächliches Verhalten. Meldungen
werden in der Regel innerhalb einer Woche beantwortet. Unterstützt wird jeweils nur die neueste Version.

Wie Whisptastic abgeschottet ist und welche Restrisiken bewusst akzeptiert sind: [docs/de/sicherheit.md](docs/de/sicherheit.md).

### GitHub Actions und Integrität von Releases

Dieses private Repository erlaubt nur Actions aus dem eigenen Repository und von GitHub; Actions müssen mit einer vollständigen Commit-SHA referenziert werden. Die geprüften Workflow-Versionen beider Zweige verwenden derzeit nur `actions/checkout` mit vollständiger SHA. Das Standardtoken `GITHUB_TOKEN` hat nur Leserechte; Workflows dürfen keine Pull Requests genehmigen. Workflows aus privaten Fork-Pull-Requests laufen nicht und erhalten weder Schreibtoken noch Geheimnisse oder Variablen.

Neue GitHub-Releases, die nach Aktivierung der Unveränderlichkeit veröffentlicht werden, sind auf GitHub als **Immutable** gekennzeichnet. Ihr zugehöriger Tag und angehängte Dateien können nicht verschoben, gelöscht oder ersetzt werden, solange das Release besteht. Titel und Release-Notizen bleiben bearbeitbar. Frühere Releases und Tags werden nicht rückwirkend geschützt. Prüfe daher die Immutable-Kennzeichnung auf der GitHub-Release-Seite, statt anzunehmen, dass jede Version geschützt ist.

Quellen: [GitHub-Actions-Berechtigungen](https://docs.github.com/en/rest/actions/permissions), [unveränderliche Releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases).
