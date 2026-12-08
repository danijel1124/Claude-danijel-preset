<#
.SYNOPSIS
Stops the local camofox-browser server cleanly.

.DESCRIPTION
First calls POST /stop with the admin key, which closes all sessions (the persistence
plugin saves cookies and localStorage) and the Camoufox browser. Then ends the node
server process recorded in ~/.camofox/server.pid, but only if that PID is still a
node process. Prints what it did at each step.
#>
$ErrorActionPreference = 'Stop'
$stateDir = Join-Path $env:USERPROFILE '.camofox'
$keyFile = Join-Path $stateDir 'admin.key'
$pidFile = Join-Path $stateDir 'server.pid'

if (Test-Path $keyFile) {
    $key = ([IO.File]::ReadAllText($keyFile)).Trim()
    try {
        Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:9377/stop' -Headers @{ 'x-admin-key' = $key } -TimeoutSec 60 | Out-Null
        Write-Output 'sessions closed and saved, browser stopped'
    } catch {
        Write-Output "stop request failed: $($_.Exception.Message)"
    }
} else {
    Write-Output "no admin key at $keyFile, skipping clean session close"
}

if (-not (Test-Path $pidFile)) {
    Write-Output 'no PID file, no server process to end'
    exit 0
}
$serverPid = [int]([IO.File]::ReadAllText($pidFile)).Trim()
$proc = Get-Process -Id $serverPid -ErrorAction SilentlyContinue
if ($proc -and $proc.ProcessName -eq 'node') {
    Stop-Process -Id $serverPid
    Write-Output "server process $serverPid ended"
} else {
    Write-Output "PID $serverPid is not a running node process, nothing ended"
}
Remove-Item -LiteralPath $pidFile
