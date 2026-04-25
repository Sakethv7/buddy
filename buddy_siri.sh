#!/bin/zsh
# Called by macOS Shortcuts — receives spoken text as $1
# Usage: buddy_siri.sh "why is my loss not decreasing"

INPUT="$1"
[[ -z "$INPUT" ]] && exit 0

RESULT=$(~/projects/buddy/.venv/bin/python3 ~/projects/buddy/buddy.py "$INPUT" 2>&1)

# Speak the response (strip emoji and model line for TTS)
SPOKEN=$(echo "$RESULT" | sed 's/🐾[^]]*\]//g' | sed 's/[^[:print:]]//g')
say "$SPOKEN"

# Also show a notification with a short summary (first 100 chars)
SUMMARY=$(echo "$SPOKEN" | head -c 100)
osascript -e "display notification \"$SUMMARY\" with title \"🐾 Buddy\""
