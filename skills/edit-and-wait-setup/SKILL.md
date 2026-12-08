---
name: edit-and-wait-setup
description: Set up and check edit-and-wait (open a file in nano for the user and wait until it is closed) on a Windows, Linux or macOS machine. Use when edit-and-wait fails, nano is missing, or a new machine is brought in line.
---

# edit-and-wait setup

Scripts (versioned in `~/.claude/scripts/`):

- Linux/macOS: `edit-and-wait` (opens nano in a new window of the screen
  session `danijel`)
- Windows: `edit-and-wait.ps1` (opens nano in a new Windows Terminal tab, or a
  new console window without Windows Terminal)

Ask the user before installing anything.

## Windows

- Check: `Get-Command nano`, `Get-Command wt`.
- nano missing: `sudo choco install nano -y` (choco needs sudo).
- Windows Terminal missing: the script falls back to a console window; no
  install needed.

## Linux / macOS

- Check: `command -v nano`, `command -v screen`, and that the user's screen
  session exists: `screen -ls | grep danijel`.
- Install: `sudo apt install nano screen` (Debian/Ubuntu), `brew install nano`
  (macOS; screen ships with macOS).
- The user starts the session (`screen -S danijel`), usually over SSH.

## Check that it works

Run the script with a test file and ask the user to close nano with Ctrl+X;
it must print `geschlossen, unveraendert` (or `geaendert` after a change).
Windows, without opening anything for the user:
`$env:EDIT_AND_WAIT_HIDDEN='1'; $env:EDIT_AND_WAIT_EDITOR='Get-Item -LiteralPath'`
then run the script; it must print `geschlossen, unveraendert`.
