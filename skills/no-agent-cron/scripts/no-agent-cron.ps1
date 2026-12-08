# no-agent-cron.ps1: Windows variant of no-agent-cron. Runs a check command now and
# then every INTERVAL seconds, with no model involved. Stays silent while the check
# prints nothing; as soon as it prints something, passes that on and exits 0.
#
# usage: pwsh -NoProfile -File no-agent-cron.ps1 INTERVAL_SECONDS CHECK_COMMAND [ARGS...]
#
# Same contract as the POSIX runner: empty output + exit 0 = keep waiting;
# output + exit 0 = news, print and exit 0; non-zero exit = failure. MAX_FAILS
# (default 3) failures in a row stop it with exit 2; optional MAX_RUNS stops it with
# exit 3 after that many silent checks. If a wait ends much earlier than INTERVAL,
# it stops with exit 2 instead of looping without pause.

if ($args.Count -lt 2) {
    [Console]::Error.WriteLine("usage: no-agent-cron.ps1 INTERVAL_SECONDS CHECK_COMMAND [ARGS...]")
    exit 64
}
$interval = [int]$args[0]
$command = [string]$args[1]
$rest = @($args | Select-Object -Skip 2)
$maxFails = if ($env:MAX_FAILS) { [int]$env:MAX_FAILS } else { 3 }
$maxRuns = if ($env:MAX_RUNS) { [int]$env:MAX_RUNS } else { 0 }
$fails = 0
$runs = 0
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()

while ($true) {
    $out = (& $command @rest 2>&1 | Out-String).Trim()
    $rc = $LASTEXITCODE
    if ($rc -ne 0) {
        $fails++
        if ($fails -ge $maxFails) {
            Write-Output "no-agent-cron: check failed $fails times in a row (exit $rc):"
            Write-Output $out
            exit 2
        }
    } elseif ($out) {
        Write-Output $out
        exit 0
    } else {
        $fails = 0
    }
    $runs++
    if ($maxRuns -gt 0 -and $runs -ge $maxRuns) {
        Write-Output "no-agent-cron: $runs checks without news, stopping (MAX_RUNS)."
        exit 3
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    Start-Sleep -Seconds $interval
    if ($watch.Elapsed.TotalSeconds -lt $interval * 0.9) {
        Write-Output "no-agent-cron: wait ended after $([int]$watch.Elapsed.TotalSeconds) s instead of $interval s, stopping to avoid a tight loop."
        exit 2
    }
}
