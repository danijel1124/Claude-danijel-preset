# Machine computer3 (example of a machine file)

Windows desktop of the user; imported through `local/machine.md` on this machine
only.

## Web access: a running browser is the default

For web pages a permanently running browser is the default: camofox-browser
(local Camoufox with MCP tools `camofox_*`), see skill `camoufox-fetch-usage`.
Start the server on the first web need of a session and keep it running until
the user says it is no longer needed; then stop it cleanly. One tab per topic;
visible mode only for logins and captchas. Single page fetch scripts stay
allowed as the exception.

## Drive Y: = `~/sources_apps` on computer5

"Y:" always means `~/sources_apps` on computer5 (an SMB share of that machine).
Git on Windows refuses repos there because of foreign ownership. Small things
(look at a file or folder list) directly through `Y:\sources_apps\...`; real work
(git, builds, searches over many files) over SSH on computer5; no
`safe.directory` exceptions. To open a folder of computer5 for the user, open it
in Explorer through `Y:\...`.

## Shell tool

Claude uses the native PowerShell tool on this machine
(`CLAUDE_CODE_USE_POWERSHELL_TOOL=1` in the settings), not Git Bash: Git Bash
crashed on fork because system-wide mandatory ASLR is on. Git Bash itself works
again since a per-program exception
(`Set-ProcessMitigation -Name sh.exe|bash.exe -Disable ForceRelocateImages`,
via `sudo`); system-wide ASLR stays on. `defaultShell: powershell` makes the
user's `!` commands run in PowerShell. `gh` is installed and authenticated.

## choco needs sudo

Writing `choco` commands always with `sudo` (`sudo choco install <package> -y`);
the install location needs admin rights. Windows 11's own `sudo.exe` is enough.
