---
name: claude-brain
description: Set up and maintain the versioned ~/.claude directory (branch claude-local-brain of the private repo <github-user>/<private-brain-repo>) - joining a new Windows, Linux or macOS machine while keeping its own memories and transcripts, manual sync, rebuilding settings.json and the OS/machine rule imports, adding OS- or machine-specific rules, resolving sync conflicts, and checking the sync log. Use when the user asks to set up Claude Code on another computer, sync the brain, change global settings or machine-specific rules, or when a session starts with a "claude-brain sync conflict" or "join conflict" note.
---

# claude-brain

`~/.claude` is a git repository on branch `claude-local-brain` of the private
repo `<github-user>/<private-brain-repo>`. Branches in that repo share no history; never
merge between them (`main` = overview, `claude-cloud-brain` = cloud sessions).

## What is versioned

`.gitignore` is an allowlist. Tracked: `CLAUDE.md`, `os/`, `machines/`,
`history.jsonl`, own scripts (`scripts/`), `hooks/`, `projects/` (memory and transcripts),
`scrapers/`, `skills/` (without `.trash`, `synced`), `.gitattributes` and the
settings parts below. Everything else (credentials, caches, browser profiles,
runtime state, `settings.json`, `local/`) stays local. A new file only gets
tracked after adding it to the allowlist.

Whether secrets pasted into a chat (and thus present in transcripts or
`history.jsonl`) are acceptable in the brain is the user's decision; only ever
consider it for a private repo. Credential files themselves
(`.credentials.json`, key and password files) never go on the allowlist.

## Rules per OS and machine

- `CLAUDE.md`: rules for every machine. It imports `@local/os.md` and
  `@local/machine.md`.
- `os/windows.md`, `os/linux.md`, `os/macos.md`: rules for one OS (Windows:
  speech output, window takeover, click injection, Git Bash, WSL).
- `machines/<name>.md`: rules for one machine only.
- `local/` (untracked, written by the build) holds one import line each, so a
  session loads only its own OS and machine file. A missing import target is
  skipped silently.
- `<name>` = content of `local/machine-name`, else the lowercased hostname.
  Set `local/machine-name` when hostnames collide (e.g. several `mainsailos`
  Klipper hosts).

Something that applies only to this machine or OS goes into its file, not into
`CLAUDE.md`; devices reachable from every machine (servers, printers, router)
belong in memory files.

## Same tools on every machine

Skills, scripts and tools should work the same on every machine. When a
shared skill needs a package that is missing here, or a machine solves the
same job differently (e.g. one runs a browser server with MCP tools, another
an older standalone script), don't note "doesn't apply here": install the
missing parts or rewrite/port the scripts (e.g. a `.sh` next to a `.ps1`) so
it runs uniformly, and write the skill for every OS. Always pick the solution
with the largest feature set as the common one and move the others to it.
Plan it with the user first (installs, sudo); only what really can't run on a
machine (no display, other hardware) goes into its `machines/` or `os/` file.
(User, 2026-12-07)

Every tool has a `<name>-setup` skill (per-OS installation and checks) and a
`<name>-usage` skill (see `CLAUDE.md`, "Jedes Werkzeug hat zwei Skills"). To
bring a machine in line, work through the setup skills it is missing.

## Settings

`settings.json` is generated and not tracked. Settings should be the same on
every machine, so almost everything lives in the base. Layers, later wins:

- `settings.base.json`: everything shared (theme, models, language, effort,
  permissions, plugins, notifications); the default for any setting
- `settings.windows.json`: only what technically differs on Windows: hooks,
  status line, `defaultShell`, the PowerShell-tool env
- `settings.posix.json`: hooks and status line for Linux, macOS, Klipper hosts
- `machines/<name>.settings.json` (optional): only paths, hardware and
  terminal of one machine (e.g. permissions for a project's toolchain,
  `preferredNotifChannel`)
- `{python}` (interpreter running the build) and `{home}` (home directory)
  are replaced at build time. Windows hooks run in PowerShell and need
  `& "{python}" ...`; the status line runs in Git Bash if present, so it uses
  `{python}` unquoted (breaks if the Python path contains a space).
- `autoMode` stays local in `settings.json` and is never written to a part

Build with `python scripts/brain_build.py` (Linux/macOS: `python3`). It also
writes `local/` and creates missing `os/` and `machines/` files as stubs:

- Changes Claude Code or `/config` made in `settings.json` are written back
  to the layer that contains the deepest part of the key's path, with real
  paths turned back into placeholders; new top-level keys go to base, except
  `env`, `hooks`, `defaultShell`, `statusLine` (OS part).
- Exit 2 = ambiguous change (key equally deep in two layers) or no build
  state: nothing was written. Edit the correct layer by hand, then run with
  `--force`.
- `--check` reports pending changes without writing.

A sync that merged a change to any settings layer runs the build itself; if
that build exits 2 it writes `brain-sync-conflict.md` for the next session.
After editing a layer by hand, run the build yourself. Hook changes need a
Claude Code restart.

## Sync

Hooks run `scripts/brain_sync.py start` (SessionStart) and `end`
(SessionEnd). A sync only happens when no other Claude Code session is alive
on this machine (`sessions/<pid>.json`, checked by process start time). `end`
starts a detached worker that waits for the session process to exit. A sync
commits, fetches, merges (`history.jsonl` union, JSON three-way merge) and
pushes.

- Manual sync: `python scripts/brain_sync.py now` (ignores running sessions).
- Log: `~/.claude/brain-sync.log`. An idle session left open (any project)
  blocks every automatic sync; the log then shows "other sessions running".
- Files over 95 MB are logged; over 100 MB GitHub rejects the push, and a
  commit with such a file blocks every later push from that machine. As soon
  as a tracked file gets close to the limit (log line "files close to
  GitHub's 100 MB limit", e.g. a long session transcript), set up Git LFS for
  it: install `git-lfs` if missing, `git lfs install`, `git lfs track` the
  file pattern (`.gitattributes` is tracked) and migrate the file before it
  crosses 100 MB. No need to ask the user first (user, 2026-12-07). Once a
  file is in LFS, every machine of the branch needs `git-lfs` installed (and
  `git lfs install` run), otherwise it checks out a small pointer file instead
  of the content: install it on each machine as part of its next sync.
  Prefer tracking the file from now on over `git lfs migrate`, which rewrites
  the shared history and needs a force push.

## Resolving a conflict

A session that starts with a "claude-brain sync conflict" or "push failed"
note: resolve it yourself, the user does not want to review conflicts.

1. Read `~/.claude/brain-sync-conflict.md`.
2. `git -C ~/.claude fetch origin claude-local-brain` and
   `git -C ~/.claude merge origin/claude-local-brain`.
3. For each conflicted file, combine both sides so no information is lost
   (memory files: keep both facts, drop exact duplicates; `.jsonl`: keep all
   lines of both sides).
4. Commit, push, delete the note, run the build if a settings part changed.

## Joining a new machine

The machine keeps its own state and contributes it: its transcripts,
memories, `history.jsonl` and `CLAUDE.md` content end up in the shared branch.

1. Prerequisites: git, Python 3, `gh auth login` and `gh auth setup-git`
   (hooks push over HTTPS without prompting), a git identity
   (`git config --global user.name` / `user.email`). Choose a machine name
   (hostname, or a unique name if hostnames collide).
2. Bootstrap with git, which writes files byte-exact (no shell redirection;
   Windows PowerShell 5.1 would write UTF-16). In `~/.claude`:
   - `git init`
   - Windows only, before any checkout: `git config core.autocrlf false`
   - `git remote add origin https://github.com/<github-user>/<private-brain-repo>.git`
   - `git fetch origin claude-local-brain`
   - `git checkout origin/claude-local-brain -- skills/claude-brain .gitignore .gitattributes`
3. `python ~/.claude/skills/claude-brain/scripts/brain_sync.py join --machine <name>`
   (Linux/macOS: `python3`). It sets the branch, keeps the allowlist in place
   before committing anything (so credentials stay out), refuses files over
   100 MB, commits the local state, merges the shared branch and pushes.
4. On "Merge conflicts": the repo is mid-merge and
   `~/.claude/brain-sync-conflict.md` lists the files. Resolve them yourself:
   - `CLAUDE.md`: never append your own file to the shared one. Sort it in
     rule by rule:
     - a rule the shared file already has (same topic, even if worded
       differently): merge into the existing section, keep every detail and
       user quote of both, drop only sentences that say the same thing
     - a rule that contradicts a shared one: the later dated user decision
       (date or user quote) wins; name it in the report. Ask the user only
       when neither side has a date or quote to decide by
     - a new rule for every machine: add it to the section it belongs to, or
       as a new section
     - this machine's specifics to `machines/<name>.md`, OS specifics to
       `os/<os>.md`, project specifics (paths, services, worktrees of one
       project) to that project's `CLAUDE.md`
     - afterwards check mechanically that no line of either side got lost;
       every flagged line must be explained (re-wrapped, renamed heading,
       moved, deliberately dropped duplicate). Report to the user what was
       merged, added and moved
   - other files: combine both sides so nothing is lost.
   Then `git commit`, `git push -u origin HEAD`, delete the note.
5. Fold the old `settings.json` into the layers, key by key (paths as
   `{home}`/`{python}`):
   - by default into `settings.base.json`, so every machine gets it
   - into the OS part only what technically differs on this OS (hooks,
     status line, shell)
   - into `machines/<name>.settings.json` only paths, hardware and terminal
     of this machine
   - a value that differs from the base: ask the user once which one applies
     to all machines; never keep both silently
   - leave `autoMode` out of the layers (the build keeps it locally)
   Then `python ~/.claude/skills/claude-brain/scripts/brain_build.py --force`.
6. Restart Claude Code so hooks and imports load; check `brain-sync.log`
   after the next session end.

## Tests

`python -m unittest discover -s ~/.claude/skills/claude-brain/tests -v`
builds temporary repos and runs the scripts as real processes.
