# Speaks to the user. Use for window takeovers, where the terminal is invisible to him.
#
#   powershell -NoProfile -File C:\Users\user\.claude\say.ps1 "Text"
#
# Deliberately SAPI, NOT the screen reader: NVDA works, but the Disco Elysium mod
# speaks through NVDA too, so announcements would collide with the game's own speech.
# SAPI is a separate voice and stays clear of it.
#
# Must run as its own command, backgrounded by the harness (run_in_background). Never
# wrap it in Start-Job: the job dies with the shell the tool kills after each command,
# so the speech never happens - silently.
param([Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)][string[]]$Text)

Add-Type -AssemblyName System.Speech
(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($Text -join ' ')
