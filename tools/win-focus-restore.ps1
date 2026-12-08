<#
.SYNOPSIS
  Save/restore the foreground window across a screen takeover, so control always goes
  back to whatever the user had focused BEFORE the takeover -- never assumed.

.DESCRIPTION
  Root problem (found live 28.07.2026, Deponia-A11y project): after a takeover, code
  assumed "the app I focused is still focused" and skipped explicitly restoring the
  PRIOR window. Twice that assumption broke silently -- once the user had reclaimed
  focus without saying so, once a later step (screenshot) ran against whatever window
  happened to be foc307used instead of the intended one. When the user is remote (not
  physically at the machine, e.g. via a phone app) this kind of drift is invisible to
  them too -- nothing catches it except restoring focus mechanically, every time,
  without exception.

  Usage pattern -- ALWAYS both calls, ALWAYS in this order, for ANY screen takeover:
    1. Before doing anything else: -Snapshot <path>   (captures current foreground window)
    2. ... do the actual work (bring target app forward, screenshot, click, etc.) ...
    3. Last action before handing back: -Restore <path>   (restores the saved window)

  -Restore tries, in order: (a) SetForegroundWindow on the exact saved HWND if it's
  still a valid window, (b) if that handle is stale (window closed/recreated), find a
  window belonging to the saved process id and restore that instead, (c) if neither
  works, print a clear failure -- never fail silently.

.PARAMETER Snapshot
  Path to write the current foreground window's handle/process/title to. Call this
  FIRST, before touching anything else.

.PARAMETER Restore
  Path to read a previously-saved snapshot from and restore focus to. Call this LAST,
  right before announcing (via SAPI) that control is handed back.

.PARAMETER Focus
  Process name (no .exe) to bring to the foreground and VERIFY, e.g. "deponia". Found
  live 28.07.2026: a Windows low-battery toast notification silently held the
  foreground through an entire click-test batch. The code called SetForegroundWindow,
  printed its own "focused" success message, and never once read back
  GetForegroundWindow() to check -- so every click/key sent afterward may have gone to
  the toast, not the game, and the resulting "no reaction" was meaningless, not a real
  negative result. -Focus does the Alt-tap release + SetForegroundWindow + a readback
  check, and retries once against exactly this kind of transient topmost window before
  reporting failure -- it never just trusts that the call "worked".

.EXAMPLE
  powershell -NoProfile -File win-focus-restore.ps1 -Snapshot C:\temp\focus.json
  powershell -NoProfile -File win-focus-restore.ps1 -Focus deponia
  # ... only proceed with clicks/keys if -Focus printed "VERIFIED" ...
  powershell -NoProfile -File win-focus-restore.ps1 -Restore C:\temp\focus.json
#>
param(
    [string]$Snapshot,
    [string]$Restore,
    [string]$Focus
)

Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public class FocusGuard {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint procId);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    public const int SW_RESTORE = 9;
    [StructLayout(LayoutKind.Sequential)]
    public struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)]
    public struct INPUT { public uint type; public KEYBDINPUT ki; public int pad1; public int pad2; }
    [DllImport("user32.dll")] public static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
    const uint INPUT_KEYBOARD = 1;
    const uint KEYEVENTF_KEYUP = 0x0002;
    const ushort VK_MENU = 0x12; // Alt
    public static void AltTap() {
        // keybd_event (legacy API) is confirmed ineffective against Deponia specifically
        // (todos.md 31.07., synthetic ESC via keybd_event had no effect while SendInput
        // mouse clicks worked reliably) -- SendInput is the API proven to reach this
        // game's input pipeline, so use it here too instead of the legacy call.
        INPUT[] inputs = new INPUT[2];
        inputs[0].type = INPUT_KEYBOARD;
        inputs[0].ki = new KEYBDINPUT { wVk = VK_MENU, dwFlags = 0 };
        inputs[1].type = INPUT_KEYBOARD;
        inputs[1].ki = new KEYBDINPUT { wVk = VK_MENU, dwFlags = KEYEVENTF_KEYUP };
        SendInput(2, inputs, Marshal.SizeOf(typeof(INPUT)));
    }
}
"@

if ($Focus) {
    # Filter for a real window handle, not just "first process with this name" --
    # some apps (e.g. Windows 11's packaged Notepad) run a launcher/stub process with
    # MainWindowHandle=0 alongside the real windowed process; picking whichever comes
    # first by PID silently grabbed the stub in testing on 03.08.2026.
    $proc = Get-Process -Name $Focus -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -First 1
    if (-not $proc -or $proc.MainWindowHandle -eq [IntPtr]::Zero) {
        Write-Error "FOCUS FAILED: no process named '$Focus' with a main window found -- nothing to focus"
        exit 1
    }
    $target = $proc.MainWindowHandle
    $verified = $false
    $wasMinimized = $false
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        if ([FocusGuard]::IsIconic($target)) {
            # Found live 03.08.2026 (Deponia-A11y): a minimized window can still end up
            # reported as GetForegroundWindow's target after SetForegroundWindow alone --
            # "FOCUS VERIFIED" then silently meant "still minimized, no real input reaches
            # it" (confirmed independently: no cursor rendered, app's own hit-test saw
            # nothing, user at the machine confirmed the switch hadn't really worked).
            # ShowWindow(SW_RESTORE) BEFORE SetForegroundWindow is required, not optional.
            $wasMinimized = $true
            [FocusGuard]::ShowWindow($target, [FocusGuard]::SW_RESTORE) | Out-Null
            Start-Sleep -Milliseconds 300
        }
        [FocusGuard]::AltTap() | Out-Null
        [FocusGuard]::SetForegroundWindow($target) | Out-Null
        Start-Sleep -Milliseconds 400
        $now = [FocusGuard]::GetForegroundWindow()
        $stillIconic = [FocusGuard]::IsIconic($target)
        if ($now -eq $target -and -not $stillIconic) { $verified = $true; break }
        if ($now -eq $target -and $stillIconic) {
            Write-Warning "attempt $attempt : GetForegroundWindow matches '$Focus' but IsIconic is still true -- window is foreground yet minimized, real input will not reach it. Retrying restore."
        } else {
            Write-Warning "attempt $attempt : foreground is NOT '$Focus' after SetForegroundWindow (something else has it -- e.g. a topmost toast notification). Retrying."
        }
        Start-Sleep -Milliseconds 500
    }
    if ($verified) {
        $minNote = if ($wasMinimized) { " (was minimized, restored via ShowWindow)" } else { "" }
        Write-Output "FOCUS VERIFIED: '$Focus' (pid=$($proc.Id)) is confirmed foreground AND not minimized via GetForegroundWindow+IsIconic readback$minNote"
        Write-Output "NOTE: this still only verifies window-manager foreground/restored state, not that the target app's OWN input capture (DirectInput/raw input, common in exclusive-fullscreen games) has reacquired -- if clicks still don't register after this, that is a separate, unresolved layer (see Deponia-A11y todos.md 03.08.2026)."
    } else {
        $sb = New-Object System.Text.StringBuilder 256
        [FocusGuard]::GetWindowText($now, $sb, 256) | Out-Null
        Write-Error "FOCUS FAILED after 2 attempts: foreground is still '$($sb.ToString())' or target remained minimized, not a usable '$Focus'. DO NOT send clicks/keys -- they will not reach the intended target. Report this, do not silently proceed."
        exit 1
    }
}

if ($Snapshot) {
    $h = [FocusGuard]::GetForegroundWindow()
    $sb = New-Object System.Text.StringBuilder 256
    [FocusGuard]::GetWindowText($h, $sb, 256) | Out-Null
    [uint32]$procId = 0
    [FocusGuard]::GetWindowThreadProcessId($h, [ref]$procId) | Out-Null
    $data = [PSCustomObject]@{
        Handle  = [int64]$h
        Title   = $sb.ToString()
        ProcId  = $procId
    }
    $data | ConvertTo-Json | Set-Content -Path $Snapshot -Encoding utf8
    Write-Output "snapshot saved: handle=$($data.Handle) title='$($data.Title)' pid=$($data.ProcId)"
}

if ($Restore) {
    if (-not (Test-Path $Restore)) {
        Write-Error "no snapshot file at $Restore -- cannot restore, focus left wherever it is"
        exit 1
    }
    $data = Get-Content -Path $Restore -Raw | ConvertFrom-Json
    $h = [IntPtr]$data.Handle

    [FocusGuard]::AltTap() | Out-Null

    if ([FocusGuard]::IsWindow($h)) {
        if ([FocusGuard]::IsIconic($h)) {
            [FocusGuard]::ShowWindow($h, [FocusGuard]::SW_RESTORE) | Out-Null
            Start-Sleep -Milliseconds 300
        }
        [FocusGuard]::SetForegroundWindow($h) | Out-Null
        Start-Sleep -Milliseconds 200
        $now = [FocusGuard]::GetForegroundWindow()
        if ($now -eq $h -and -not [FocusGuard]::IsIconic($h)) {
            Write-Output "restored: handle=$($data.Handle) title='$($data.Title)' (exact handle)"
        } elseif ($now -eq $h) {
            Write-Warning "restored handle is foreground but still IsIconic=true -- window is minimized despite matching GetForegroundWindow"
        } else {
            Write-Warning "SetForegroundWindow on saved handle did not stick -- current foreground is a different window"
        }
    } else {
        # Handle went stale -- fall back to any window owned by the same process.
        $proc = Get-Process -Id $data.ProcId -ErrorAction SilentlyContinue
        if ($proc -and $proc.MainWindowHandle -ne [IntPtr]::Zero) {
            if ([FocusGuard]::IsIconic($proc.MainWindowHandle)) {
                [FocusGuard]::ShowWindow($proc.MainWindowHandle, [FocusGuard]::SW_RESTORE) | Out-Null
                Start-Sleep -Milliseconds 300
            }
            [FocusGuard]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
            Start-Sleep -Milliseconds 200
            Write-Warning "saved window handle was stale -- restored by process id fallback instead (title was '$($data.Title)')"
        } else {
            Write-Error "RESTORE FAILED: saved handle stale AND process $($data.ProcId) ('$($data.Title)') no longer has a window -- focus is NOT where the user left it. Say so explicitly, do not claim success."
            exit 1
        }
    }
}
