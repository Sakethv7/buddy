#!/bin/zsh
# Buddy floating dialog — bind this to a global hotkey via macOS Shortcuts
# Shows an input dialog, runs buddy, shows response in a result dialog

INPUT=$(osascript <<'APPLESCRIPT'
tell application "System Events"
    activate
end tell
set response to text returned of (display dialog "Hey Buddy — what do you need?" ¬
    default answer "" ¬
    with title "🐾 Buddy" ¬
    buttons {"Cancel", "Ask"} ¬
    default button "Ask" ¬
    with icon note)
return response
APPLESCRIPT
)

# Cancelled or empty
[[ -z "$INPUT" ]] && exit 0

# Run buddy and capture output
RESULT=$(~/projects/buddy/.venv/bin/python3 ~/projects/buddy/buddy.py "$INPUT" 2>&1)

# Show result in a scrollable dialog
osascript <<APPLESCRIPT
tell application "System Events"
    activate
end tell
display dialog "$RESULT" ¬
    with title "🐾 Buddy" ¬
    buttons {"Copy", "Close"} ¬
    default button "Close" ¬
    with icon note
set btn to button returned of result
if btn is "Copy" then
    set the clipboard to "$RESULT"
end if
APPLESCRIPT
