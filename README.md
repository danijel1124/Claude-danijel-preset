# Claude-danijel-preset

> **AI project.** This repository was written and is maintained by an AI
> (Claude, by Anthropic) from Danijel's private Claude Code setup. Nobody
> proofreads it. Danijel takes **no responsibility for correctness,
> completeness or function**, nor for **costs caused by token usage**. Use it
> at your own risk; see `LICENSE` (MIT).

This is not an installer. It describes how a personal, multi-machine Claude Code
setup works, so that another agent can derive how to build one: what goes where,
what to ask its user, what may be stored and what never. Machine names are
pseudonymized (`computerN`), personal data and anything that gives access to
the original systems are left out.

## Contents

- `rules/` — the working rules: `CLAUDE.md` (all machines), `os/` (per OS),
  `machines/` (examples of per-machine files)
- `skills/` — the skills that implement the concept, with their scripts as
  reference implementations
- `settings/` — the settings layers as examples
- `templates/` — the allowlist `.gitignore` and `.gitattributes` of the brain
- `hooks/`, `tools/`, `scripts/`, `scrapers/` — helpers the rules refer to
  (`tools/` holds files that sit directly in `~/.claude` in the brain, e.g.
  `say.ps1`, `win-focus-restore.ps1`)

## The concept: `~/.claude` as a versioned brain

Claude Code keeps its global instructions, memory, skills, settings and session
transcripts in `~/.claude`. Here that folder is a git repository in a **private**
GitHub repo, shared by all of the user's machines (Windows, Linux, macOS,
3D-printer hosts …). Every machine contributes its sessions and findings, and
every session starts with the knowledge of all machines.

### Branches (no shared history, never merged)

- `main` — an overview README only
- `claude-cloud-brain` — memory of Claude Code cloud sessions
- `claude-local-brain` — the `~/.claude` of the local machines

### What is versioned: an allowlist

`.gitignore` ignores everything (`/*`) and re-includes only what is meant to be
shared: `CLAUDE.md`, `os/`, `machines/`, the settings layers, `history.jsonl`,
`projects/` (memory and transcripts), `skills/`, `scripts/`, `hooks/` and a few
tools. A new file is only tracked after adding it to the allowlist. Never
tracked: credentials (`.credentials.json`, key and password files), caches,
browser profiles, runtime state, the generated `settings.json`, `local/`.
`history.jsonl` merges by union, JSON files by a three-way merge driver
(`templates/`).

### Rules in three layers

- `CLAUDE.md` — rules for every machine
- `os/<windows|linux|macos>.md` — rules for one OS
- `machines/<name>.md` — rules for one machine

`CLAUDE.md` imports `@local/os.md` and `@local/machine.md`; these two untracked
files hold one import line each and are written per machine by the build
script, so a session loads only its own OS and machine rules. Devices reachable
from every machine (servers, printers, routers) belong in memory, not in
machine files. Project-specific rules belong in that project's `CLAUDE.md`.

### Settings in layers

`settings.json` is generated, never tracked:
`settings.base.json` (almost everything, the same on every machine) →
`settings.windows.json` / `settings.posix.json` (only what technically differs:
hooks, status line, shell) → `machines/<name>.settings.json` (paths, hardware,
terminal of one machine). `{python}` and `{home}` are replaced at build time.
Changes Claude Code makes in `settings.json` (e.g. `/config`) are folded back
into the layer that owns the key, so they reach every machine.

### Sync

SessionStart and SessionEnd hooks run `brain_sync.py`. A sync happens only when no
other Claude Code session runs on the machine; at session end a detached worker
waits until the session process has exited. A sync builds the settings,
commits, fetches, merges, builds again and pushes. Conflicts that git cannot
solve are left as a note for the next session, which resolves them itself.
Files near GitHub's 100 MB limit move to Git LFS.

### Joining a machine

A new machine keeps and contributes its own state: bootstrap with git (the
allowlist first, so no credential is ever committed), commit the local state,
merge with the shared branch, sort its own `CLAUDE.md` into the layers rule by
rule (never append; the later dated decision wins), fold its old settings into
the layers (base by default), build, restart. Details: `skills/claude-brain`.

## What an agent should ask its user

- Where the private brain lives (a private repo; never a public one).
- Which machines join and what each one is (name, OS, role).
- Which rules are global, which belong to one OS, machine or project.
- Before installing anything, before starting subagents, before ending
  processes, and before any larger new concept: the plan, and an explicit OK.

## Updating this preset

The private brain has the skill `claude-preset-update` (`skills/`). On request
it exports the shareable files pseudonymized, translates changed rules, runs a
check for anything personal and pushes. Its export and check scripts contain the
real names they replace, so they stay private.
