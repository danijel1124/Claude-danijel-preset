# Machine computer5 (example of a machine file)

computer5 is the default machine (Debian Linux). The user works there over SSH in
a `screen` session; home automation services run there in Docker.

## Default machine

Don't run anything on computer0 without being asked; a file sync service carries
changes (deletions too) over on its own. Use computer0 only on request or for
things the sync does not carry (ignore files, local installs), and announce it.

## No "!" inline shell commands

This harness does not support the "! <command>" syntax. Commands the user has to
run (e.g. because sudo needs a password) are given as a plain code block without
"!", to paste into their own terminal.

## Clipboard over OSC52

Claude's terminal is only a window inside `screen`; OSC52 sent there does not
arrive. Send the sequence to the pts of the screen client process (not the
`SCREEN` backend), found with `ps -u $USER -o pid,tty,args | grep 'screen -S'`:
`printf '\033]52;c;%s\a' "$(printf '%s' 'TEXT' | base64 -w0)" > /dev/pts/N`.
Commands put into the clipboard this way start with `clear;` (PowerShell:
`Clear-Host;`) so the screen reader does not read the old screen first; clear
again at the end for commands with secrets. Plain texts and links need no
`clear`.

## Camoufox until the camofox server is set up

Until camofox-browser is installed here (skill `camoufox-fetch-setup`, section
"Linux / macOS"), web pages that block bots go through a local Python Camoufox
in its own venv (`~/camoufox`, `fetch.py URL [--html] [--wait ...] [--cookies
FILE]`, persistent profile with logins). Captchas that need a human are not
solved or bypassed. The setup waits for a system-wide Node >= 22.
