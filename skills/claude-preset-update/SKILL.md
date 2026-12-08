---
name: claude-preset-update
description: Bring the public preset repository (concept, rules and skills derived from the private ~/.claude brain, pseudonymized and in English) up to date with new concepts, rules or skills. Use only when the user asks to update the preset.
---

# claude-preset-update

The public preset mirrors the shareable part of the private brain (`~/.claude`)
so that another agent can derive how such a setup has to work. It is an AI
project: no proofreading by the user; the README carries the AI notice and the
disclaimer, keep both. Update only on the user's request.

Local clone: `~/sources_apps/<preset-repo>`. `.preset-source` in the preset
holds the private brain commit it was last updated from.

Commit identity: the preset clone has its own local git identity
(`user.name` = first name only, `user.email` = `preset@example.invalid`); never
commit there with the global identity, which carries the surname. A fresh
clone needs this set before the first commit.

## What goes in, what never goes in

- In: the concept (README), the working rules translated to English
  (`rules/`), the general skills, scripts, hooks and tools, the settings layers
  as examples, the allowlist and attributes of the brain as templates.
- Never: credentials, keys, password files, transcripts, `history.jsonl`,
  memory files, anything that gives access to the user's systems or lets one
  infer them (machine names, domains, IPs, network names, user paths, the
  private repo's name), the surname, mail addresses, private places.
- Machine names become `computerN`; the first name may stay.

## Steps

1. Pull the preset clone. Read `.preset-source` and list what changed in the
   brain since then: `git -C ~/.claude diff --stat <rev> HEAD -- CLAUDE.md os
   machines skills scripts hooks settings.*.json .gitignore .gitattributes`.
2. Run `python scripts/preset_export.py <preset-dir>` (this skill's folder).
   It copies the exported files and pseudonymizes them; it lists files missing
   in the source and stale files in the preset. Remove stale files only if
   their source is really gone. New shareable skills or scripts: add them to
   `EXPORT` first.
3. Translate changed German rules (`CLAUDE.md`, `os/*.md`, `machines/*.md`)
   into the matching files under `rules/`: English, same rule, history and
   incidents cut to one sentence of reason, pseudonymized by hand as above,
   places and personal circumstances that are not needed for the rule left out.
   Machine files become `rules/machines/computerN.md`.
4. Update the README if a concept changed.
5. Commit, then run `python scripts/preset_check.py <preset-dir>`; it must
   report 0 findings (it also checks author, committer and message of all
   commits not yet pushed). Fix every finding at its source (export list, replacements or
   translation), never by weakening the check.
6. Read the full diff of the preset once yourself. Before committing, write the
   brain's `HEAD` into `.preset-source`; the commit message names the new
   concepts and ends with the Claude co-author line.
7. Push only after a clean check, and check that `git remote -v` points at the
   public preset, never at the private brain.

`preset_export.py` and `preset_check.py` contain the real names they replace
or look for, so they stay in the private brain and are not exported.
