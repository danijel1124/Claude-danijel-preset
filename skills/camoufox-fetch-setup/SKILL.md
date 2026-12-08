---
name: camoufox-fetch-setup
description: Install and check the camofox-browser server (persistent Camoufox stealth browser with MCP tools camofox_*) on a Windows, Linux or macOS machine, register its MCP adapter, and move logins over. Use when bringing a machine in line, when camofox is missing or broken, or after a Node or camofox-browser update. Daily use: skill camoufox-fetch-usage.
---

# camoufox-fetch setup

Target state on every machine (same as computer3, Windows, verified 2026-11-29):

- camofox-browser **1.19.0** (git clone of github.com/jo-inc/camofox-browser, tag
  `v1.19.0`) in `~/.claude/camofox-browser`, dependencies installed with
  `npm install --omit=dev` (the dev package `openclaw` rejects newer Node
  versions; dev dependencies are not needed)
- Node **>= 22** (`engines.node` of 1.19.0)
- The Camoufox browser binary, fetched by that npm install into the Camoufox
  cache (Windows `%LOCALAPPDATA%\camoufox`, Linux `~/.cache/camoufox`)
- yt-dlp on PATH (camofox's `/youtube/transcript` uses it when present)
- State in `~/.camofox/`: `admin.key`, `access.key`, `server.pid`, profiles in
  `profiles/` (all created by the start script)
- Start/stop scripts in `~/.claude/skills/camoufox-fetch-usage/`
  (`camofox-start.ps1`/`camofox-stop.ps1`; Linux/macOS `.sh` twins)
- MCP adapter registered at user scope as `camofox-browser`
- System Python 3 for the one-off scripts (standard library only)

Ask the user before installing anything; choco and apt need sudo.

## Windows

1. Node: `node --version` must be >= 22. On computer3 Node is the MSI install in
   `C:\Program Files\nodejs` (v25). Missing: install the current LTS from
   nodejs.org, or `sudo choco install nodejs-lts -y`.
2. yt-dlp: `Get-Command yt-dlp`; missing: `sudo choco install yt-dlp -y`.
3. camofox-browser:
   ```
   git clone --branch v1.19.0 https://github.com/jo-inc/camofox-browser "$env:USERPROFILE\.claude\camofox-browser"
   cd "$env:USERPROFILE\.claude\camofox-browser"; npm install --omit=dev
   ```
   Check: `Test-Path "$env:LOCALAPPDATA\camoufox"` is true afterwards. The
   Python `camoufox` package shares this cache (on computer3 an old Python venv
   stopped finding its browser there, so it was removed); if the Python package
   is ever installed again, check afterwards that the server still starts.
4. First start (creates the keys), as a background task:
   `powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.claude\skills\camoufox-fetch-usage\camofox-start.ps1"`.
   Check: `Invoke-RestMethod http://127.0.0.1:9377/health` answers.
5. Register the MCP adapter (needs the access key from step 4):
   ```
   $key = (Get-Content "$env:USERPROFILE\.camofox\access.key" -Raw).Trim()
   claude mcp add --scope user camofox-browser -e CAMOFOX_BASE_URL=http://127.0.0.1:9377 -e CAMOFOX_USER_ID=claude -e "CAMOFOX_ACCESS_KEY=$key" -- node "$env:USERPROFILE\.claude\camofox-browser\mcp\server.mjs"
   ```
   The `camofox_*` tools load after a Claude Code restart. Stop the server
   cleanly with `camofox-stop.ps1` before that restart (after the user agreed).
6. Logins: start with `-Visible`, the user logs in, then stop cleanly (that
   saves the cookies).

## Linux / macOS (to be completed and verified on computer5)

Planned on computer5 (approved 2026-12-07, see its memory
`camofox-browser-computer5-plan`); replace this list with the verified steps:

1. Node >= 22 system-wide (Debian trixie ships 20.x; the user runs the sudo part).
2. Clone and `npm install --omit=dev` into `~/.claude/camofox-browser` as on
   Windows (binary goes to `~/.cache/camoufox`). That cache is shared with the
   old Python `camoufox` package in `~/camoufox`: right after the npm install,
   test `~/camoufox/fetch.py` again, and keep the old setup as the working
   fallback until the new server is verified (plan step 9).
3. yt-dlp (computer5: in its own venv).
4. Write `camofox-start.sh` and `camofox-stop.sh` next to the `.ps1` scripts,
   with the same behaviour: same key files in `~/.camofox/`, PID file,
   loopback only, crash reports off, timeouts off
   (`SESSION_TIMEOUT_MS=0`, `BROWSER_IDLE_TIMEOUT_MS=0`,
   `TAB_INACTIVITY_MS=315360000000`, `MAX_TABS_PER_SESSION=30`), clean
   `POST /stop` with the admin key before ending the node process.
5. Register the MCP adapter as in Windows step 5 (`"$(cat ~/.camofox/access.key)"`).
6. No display: no `-Visible`; move logins by exporting cookies from the old
   profile and importing them (camofox import-cookies endpoint / MCP tool
   `camofox_import_cookies`).

## Checks after any change

- `GET /health` answers after the start script.
- The one-off fetch prints the page title of `https://example.com`:
  Windows `python "$env:USERPROFILE\.claude\skills\camoufox-fetch-usage\fetch.py" https://example.com`,
  Linux/macOS `python3 ~/.claude/skills/camoufox-fetch-usage/fetch.py https://example.com`.
- Stop with the stop script, start again: a site you are logged in to is still
  logged in (cookies survived).
