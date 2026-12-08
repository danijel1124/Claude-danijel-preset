# Windows

Applies to Windows machines only; imported through `local/os.md`.

## Taking over the screen or a window (hard rule)

Taking over a window is legitimate as long as there is no programmatic access to
the target program (no hook, bridge or API); once such access exists, it is the
last resort. A finished product must never depend on a takeover; a development
tool exploring new targets may keep it as a starting method.

When work needs the user's screen (focusing windows, real key presses), this
protocol applies without exception:

1. **Announce by speech output** that the window is taken over and the user must
   not press anything.
2. **Comment every single action by speech output**, also intermediate steps and
   their results ("click did nothing", "scene changed to X"). While another window
   has the focus, the terminal is invisible to the user; silence looks like a
   crash and the user takes the window back.
3. **Say by speech output at the end** that the user can take over again.
4. **Verify the focus before every action that needs it** (read back
   `GetForegroundWindow()`; never assume `SetForegroundWindow` worked; a toast
   once held the focus through a whole test series). Tool:
   `~/.claude/win-focus-restore.ps1 -Focus <process>`; only after "FOCUS VERIFIED"
   is a click or key press meaningful.
5. **Always restore the focus mechanically** to the window that was active
   before: `win-focus-restore.ps1 -Snapshot <path>` as the very first action,
   `-Restore <path>` as the last one before the final speech output. It falls
   back to the process ID and reports failure explicitly.

Speech output: SAPI directly in the command, run as a background task, one
announcement per command:

```
Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak("...")
```

As a script: `powershell -NoProfile -File "$env:USERPROFILE\.claude\say.ps1" "Text"`.
Not working: `Start-Job` (dies with the tool's PowerShell, silently) and
`Start-Process powershell -WindowStyle Hidden`. Don't use the NVDA controller
DLL: other software speaks through NVDA too; SAPI stays out of the screen
reader's way.

Prefer solutions without window focus (e.g. a mod or bridge with UI clicks
instead of OS key presses).

## WSL from PowerShell: `$` variables are unreliable

`PowerShell → wsl.exe → bash -c '...'` handles `$` expressions (variables, loop
counters, command substitution) unreliably, with several different failure
patterns; the cause is unknown. Workaround that always worked: every command
with fully written-out literal paths and values, no `$` variables, loops or
command substitution. WSL VM state (loop devices, mounts) can get lost between
tool calls; bundle related steps into one `wsl` call.

## GUI automation: accessibility tree, not pixel clicks

Always go through the accessibility tree (UIA) first, e.g. element tokens of a
GUI driver, instead of guessing pixel coordinates from screenshots. Pixel clicks
failed repeatedly (own windows overlapping the target, custom-drawn controls);
element clicks address the element directly and usually need no foreground
takeover. Pixel clicks only for elements without a tree entry (canvas, DirectX).

## Mouse click injection

Coordinate-space consistency is what matters. On a scaled display, UI Automation
returns physical pixels while a non-DPI-aware process expects logical pixels for
`SetCursorPos`/`SendInput`; mixing them clicks a shifted spot without any error.
Simplest safeguard: call `SetProcessDPIAware()` (user32.dll) first; then all
APIs work in physical pixels. UI Automation needs `powershell -Sta`; without it
`FindFirst()` silently returns null. A game's internal coordinate system is a
third, separate space.

## Avoid Git Bash for many files

Git Bash is unusably slow for operations over many files (e.g. full-text search
over tens of thousands of files times out); the same search through Python
called from PowerShell takes seconds. Single git commands and file-name
operations are fine.

## Trash on Windows

```
Add-Type -AssemblyName Microsoft.VisualBasic;
[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($path, 'OnlyErrorDialogs', 'SendToRecycleBin')
```

(`DeleteDirectory` for folders.)
