# Linux

Applies to Linux machines only; imported through `local/os.md`.

## Trash

Delete to the trash (rule "Delete only to the trash" in `CLAUDE.md`):
`gio trash <path>` (goes to `~/.local/share/Trash`). If `gio` is missing on a
machine: delete unimportant files (own intermediate and temp files) with `rm`;
for important files install `gio`, or put the install command into the
clipboard for the user to run, then delete.
