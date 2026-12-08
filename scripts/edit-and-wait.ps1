# edit-and-wait.ps1 <file> [title] - Windows counterpart of edit-and-wait:
# opens <file> in nano in a new Windows Terminal tab (or a new console window
# if Windows Terminal is missing) and returns when that nano is closed. The
# tab runs nano and then removes a marker file; this script waits for the
# marker to disappear (or for the tab's shell to end) and prints whether the
# file was changed. Exit 1 if the file is missing or the editor never starts.
#
# Test switches (environment): EDIT_AND_WAIT_EDITOR replaces "nano" with
# another command; EDIT_AND_WAIT_HIDDEN=1 runs it in a hidden window instead
# of a terminal tab.
param(
    [Parameter(Mandatory = $true)][string]$File,
    [string]$Title = "Editor"
)
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $File -PathType Leaf)) {
    [Console]::Error.WriteLine("Datei fehlt: $File")
    exit 1
}
$File = (Resolve-Path -LiteralPath $File).Path
$before = (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
$marker = [IO.Path]::GetTempFileName()

$editor = if ($env:EDIT_AND_WAIT_EDITOR) { $env:EDIT_AND_WAIT_EDITOR } else { "nano" }
$quotedFile = "'" + ($File -replace "'", "''") + "'"
$quotedMarker = "'" + ($marker -replace "'", "''") + "'"
$inner = "Set-Content -LiteralPath $quotedMarker -Value `$PID; & $editor $quotedFile; Remove-Item -LiteralPath $quotedMarker"
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
$psArgs = @("-NoProfile", "-EncodedCommand", $encoded)

$wt = Get-Command wt -ErrorAction SilentlyContinue
if ($env:EDIT_AND_WAIT_HIDDEN -eq "1") {
    Start-Process powershell -ArgumentList $psArgs -WindowStyle Hidden | Out-Null
} elseif ($wt) {
    & $wt.Source -w 0 new-tab --title $Title powershell @psArgs
    if ($LASTEXITCODE -ne 0) {
        Remove-Item -LiteralPath $marker -ErrorAction SilentlyContinue
        [Console]::Error.WriteLine("Windows Terminal konnte keinen Tab oeffnen (Exit $LASTEXITCODE).")
        exit 1
    }
} else {
    Start-Process powershell -ArgumentList $psArgs | Out-Null
}

# The marker holds the editor shell's PID once it has started; the loop also
# ends when that process is gone (tab or window closed without nano exiting).
$startDeadline = (Get-Date).AddSeconds(60)
while (Test-Path -LiteralPath $marker) {
    $content = (Get-Content -LiteralPath $marker -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($content -match '^\d+$') {
        if (-not (Get-Process -Id ([int]$content) -ErrorAction SilentlyContinue)) {
            Remove-Item -LiteralPath $marker -ErrorAction SilentlyContinue
            break
        }
    } elseif ((Get-Date) -gt $startDeadline) {
        Remove-Item -LiteralPath $marker -ErrorAction SilentlyContinue
        [Console]::Error.WriteLine("Editor wurde nicht innerhalb von 60 s gestartet.")
        exit 1
    }
    Start-Sleep -Seconds 1
}

if ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -eq $before) {
    "geschlossen, unveraendert"
} else {
    "geschlossen, geaendert"
}
