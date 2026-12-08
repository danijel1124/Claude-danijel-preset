---
name: edit-and-wait-usage
description: Let the user read and edit a text in nano and wait until they close it, on Windows, Linux or macOS. Use for proofreading texts that go out (PR descriptions, issues, comments), see "Texte nach außen" in the global CLAUDE.md.
---

# edit-and-wait usage

Calls, always waiting in the foreground with `timeout: 600000`, also for long
texts (user, 2026-12-07); if Claude Code moves the call to the background after
10 minutes, wait for its notification:

- Linux/macOS: `~/.claude/scripts/edit-and-wait <file> [title]`
- Windows:
  `powershell -NoProfile -File "$env:USERPROFILE\.claude\scripts\edit-and-wait.ps1" <file> [title]`

The call returns when nano is closed and prints `geschlossen, geaendert` or
`geschlossen, unveraendert`. Then read the file: text in brackets is a comment
from the user to Claude, not part of the text. The workflow (German draft
first, then English, then commented diff, 80 columns) is in "Texte nach außen"
in the global `CLAUDE.md`.

No speech output for this: opening nano is not a window takeover, the user
works in the tab themselves (user, 2026-12-07).

Pitfalls:

- Windows: the script also returns when the tab is closed without leaving
  nano (it watches the editor shell's process). Exit 1 means the file is
  missing, Windows Terminal could not open a tab, or the editor never started.
- Linux: closing the screen window without leaving nano leaves the script
  waiting; then end it (it is your own hung command).
- Linux: do not look for nano with `pgrep`; the wait loop finds its own
  command line and never ends.
