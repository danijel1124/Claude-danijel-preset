---
name: no-agent-cron
description: Scheduled checks without an agent - a script checks on an interval (e.g. every hour), stays silent while nothing changed and wakes Claude only when it prints something. The equivalent of Hermes' no_agent crons and --script wake gates. Use this skill whenever something should be watched regularly and the check itself needs no thinking - GitHub PRs, issues or releases, a web page or API for changes, files, logs, services, backups, disk space - and also whenever the user says "cron", "Wache", "watch", "check every N hours" or "let me know when". Use it to decide whether a script cron is enough instead of a Claude cron (CronCreate); a Claude cron costs an agent turn on every run.
---

# no-agent-cron

A script checks on an interval, with no model and no tokens. While it prints
nothing, nothing happens. When it prints something, the runner exits and
Claude is woken with exactly that output. This rebuilds Hermes' cron modes
`no_agent` (the script is the whole job) and `--script` with
`wakeAgent=false` (the script decides whether the agent runs).

## Parts

- `scripts/no-agent-cron INTERVAL_SECONDS CHECK_COMMAND [ARGS...]` - the
  runner. Runs the check command at once, then every INTERVAL seconds.
  - empty output, exit 0: nothing new, keep waiting
  - output, exit 0: news, pass the output on, exit 0
  - non-zero exit: failure; up to `MAX_FAILS` (default 3) failures in a row
    are tolerated (network hiccups), then it stops with exit 2
  - optional `MAX_RUNS=N`: stop with exit 3 after N silent checks
  - if `sleep` fails, it stops with exit 2 instead of looping without pause
- `scripts/no-agent-cron.ps1 INTERVAL_SECONDS CHECK_COMMAND [ARGS...]` - the
  same runner for Windows (PowerShell 7, `Start-Sleep`); stops with exit 2
  if a wait ends much earlier than INTERVAL
- `scripts/gh-pr-news OWNER/REPO NUMBER STATE_FILE` - a ready check for one
  GitHub PR or issue: new comments (bots included, those of the account gh
  is logged in with excluded, not the issue author's); for PRs also reviews,
  review comments and newly failed CI; and a line "... ist MERGED/CLOSED"
  (issues: "ist geschlossen (completed/not_planned)") once it is no longer
  open. The state file holds the time of the last check (UTC) and only moves
  forward after a successful check; a missing file means "from now on". Its
  messages are German, as they end up in the user's chat.

Path: `~/.claude/skills/no-agent-cron/scripts/`.

## Start a watch

1. Pick or write a check script (see below). Run it once by hand first: with
   nothing new it must print nothing and exit 0.
2. Start the runner as a background command (Bash with
   `run_in_background: true`) and a clear `description`, e.g.
   "PR-Wache #628 (Skript, stündlich)". Without a model each check is
   cheap, so check often (the user wants PR watches hourly):

   ```
   ~/.claude/skills/no-agent-cron/scripts/no-agent-cron 3600 \
     ~/.claude/skills/no-agent-cron/scripts/gh-pr-news \
     OWNER/REPO 628 <scratchpad>/pr628-last-check.txt
   ```

   On Windows use the PowerShell runner (PowerShell tool with
   `run_in_background: true`) and call the check through `python -X utf8`
   (otherwise umlauts in comments break it):

   ```
   pwsh -NoProfile -File "$HOME\.claude\skills\no-agent-cron\scripts\no-agent-cron.ps1" 300 python -X utf8 "$HOME\.claude\skills\no-agent-cron\scripts\gh-pr-news" OWNER/REPO 628 "<scratchpad>\pr628-last-check.txt"
   ```

   Do not run the POSIX runner through Git Bash there: MSYS programs such as
   `sleep` may fail to start from bash (seen on a machine with forced ASLR).

   Create the state file with the start time first (Write); otherwise the
   watch counts from its first run.
3. Note the task id of the background command in the todo list, so the watch
   can be ended with TaskStop.
4. When Claude is woken (the background command finished): read the output
   and act on it - tell the user (quote maintainer questions verbatim), and
   if they may be away, send a PushNotification (one line, under 200
   characters). Never reply on GitHub yourself. Then decide:
   - Watch still needed (e.g. PR still open): start the same command again
     in the background. The state file makes sure nothing is reported twice.
   - Goal reached (e.g. PR merged or closed): do not restart. A watch serves
     its one target only and never moves on to another.
   - Exit 2 (failures in a row): find the cause and tell the user before
     restarting.

## Write a check script

A check script is any command that keeps this contract:

- **Silent when nothing is new**, exit 0. No progress lines, no "all fine":
  every output wakes Claude.
- **When something is new**: print briefly and completely what Claude needs
  to act (who, what, when, an excerpt), one line per event.
- **On failure**: non-zero exit, error text on stdout or stderr.
- **Keep its own state** (time stamp, last hash, last id) in a state file in
  the scratchpad, and move it forward only after a successful check. So a
  failure loses nothing and nothing is reported twice.
- **Read only.** A check script changes nothing on other systems and never
  replies anywhere, least of all on GitHub.

Reusable check scripts go into this skill's `scripts/`, one-off ones into
the scratchpad.

## Claude cron or script cron?

| Question | Claude cron (CronCreate) | Script cron (this skill) |
|---|---|---|
| Does each check need judgement, reading, summing up? | yes | no |
| Is "new or not" mechanical? | works too | yes, ideal |
| Cost when nothing is new | one agent turn per run | none |
| One-off appointment ("delete the backups in 48 h") | yes, ideal | no |
| Fixed time of day ("every morning at 7:10") | yes | interval only |
| Lifetime | until the session ends, recurring max. 7 days | until the session ends, restart after each hit |
| Interval | from 1 minute | any, in seconds |

Use a **Claude cron** for appointments (do something once at a given time),
for jobs at a fixed time of day, or when the check itself needs thinking
("read the thread and tell me whether someone waits for me").

Use a **script cron** when you look regularly and mostly nothing happens: PR
or issue watches, "tell me when the page changes", "when the service goes
down", "when the disk drops below 10 %", "when the release is out". The more
often it checks and the rarer something happens, the more it saves.

For live watching at minute level (follow a log, every line counts) the
Monitor tool fits better, but it is limited to 30 minutes.

## Limits

- Everything lives in the current Claude session only. When it ends, the
  watch ends; start it again in a new session if still needed.
- A real no-agent job without Claude at all (a message straight to the
  phone, also without a session) needs a system cron. Set one up only when
  the user explicitly asks for a system cron ("System-Cron" or
  "Linux-Cron").
- The interval counts from the start, it is no time of day; restarting the
  watch starts it over.
- Claude Code may stop background commands when the system runs low on
  memory while the session is idle. To switch that off, set
  `CLAUDE_CODE_DISABLE_BG_SHELL_PRESSURE_REAP=1` in the `env` block of
  `~/.claude/settings.json` (read at Claude Code start; setting it from a
  shell does not work; on computer5 set since 2026-11-20). If a watch is
  stopped anyway (e.g. in a session started before that): find the cause
  (free memory, swap per process, tmpfs like /tmp/claude-1000 with old
  scratchpads), clean up what can be cleaned - never kill processes and
  leave them stopped, ask before deleting files that may be the only copy of
  user data - and restart the watch. Restart up to 3 times within a sliding
  window of 60 minutes (log each restart time in a scratchpad file to count
  them); if it is stopped again after that, fall back to a Claude cron with
  a longer interval (e.g. every 3 h). The fallback cron also checks memory
  on every run, and once at least 1.5 GB are available again it restarts the
  script watch, clears the restart log and deletes itself.
