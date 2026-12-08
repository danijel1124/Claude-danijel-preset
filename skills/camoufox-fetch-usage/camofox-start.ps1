<#
.SYNOPSIS
Starts the local camofox-browser REST server (http://127.0.0.1:9377) and blocks until it exits.

.DESCRIPTION
Run it as a background task. Exits immediately if a server already answers on the port.
Writes the server PID to ~/.camofox/server.pid and keeps a random admin key in
~/.camofox/admin.key (needed by camofox-stop.ps1 for a clean, persisting shutdown)
and a random access key in ~/.camofox/access.key (required as bearer token on every
API call; camofox_client.py and the registered MCP adapter send it automatically).
Telemetry is disabled, the API is bound to loopback, and all idle timeouts are off,
so the browser and its tabs stay alive until camofox-stop.ps1 is run.

.PARAMETER Visible
Opens a real Camoufox window (for logins, captchas) instead of running headless.
#>
param([switch]$Visible)

$ErrorActionPreference = 'Stop'
$root = Join-Path $env:USERPROFILE '.claude\camofox-browser'
$stateDir = Join-Path $env:USERPROFILE '.camofox'
$keyFile = Join-Path $stateDir 'admin.key'
$accessKeyFile = Join-Path $stateDir 'access.key'
$pidFile = Join-Path $stateDir 'server.pid'

try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:9377/health' -TimeoutSec 2
    Write-Output ("camofox already running: " + ($health | ConvertTo-Json -Compress))
    exit 0
} catch { }

New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
if (-not (Test-Path $keyFile)) {
    $key = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText($keyFile, $key)
}

if (-not (Test-Path $accessKeyFile)) {
    $access = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText($accessKeyFile, $access)
}

$env:CAMOFOX_ADMIN_KEY = ([IO.File]::ReadAllText($keyFile)).Trim()
$env:CAMOFOX_ACCESS_KEY = ([IO.File]::ReadAllText($accessKeyFile)).Trim()
$env:CAMOFOX_BIND_HOST = '127.0.0.1'
$env:CAMOFOX_CRASH_REPORT_ENABLED = 'false'
$env:SESSION_TIMEOUT_MS = '0'
$env:BROWSER_IDLE_TIMEOUT_MS = '0'
# 0 is not "never" for this one (falls back to 5 min); ten years is effectively never.
$env:TAB_INACTIVITY_MS = '315360000000'
$env:MAX_TABS_PER_SESSION = '30'
$env:CAMOFOX_INTERACTIVE = if ($Visible) { 'desktop' } else { 'off' }

$proc = Start-Process -FilePath 'node' -ArgumentList 'server.js' -WorkingDirectory $root -NoNewWindow -PassThru
[IO.File]::WriteAllText($pidFile, [string]$proc.Id)
Write-Output "camofox started: pid $($proc.Id), mode $($env:CAMOFOX_INTERACTIVE)"
$proc.WaitForExit()
Write-Output "camofox exited with code $($proc.ExitCode)"
