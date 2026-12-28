#!/bin/bash
# Double-click in Finder to start ytdlptui.

# Make sure Homebrew's python, ffmpeg and deno are found.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

cd "$(dirname "$0")" || exit 1
python3 ytdlptui.py "$@"
status=$?

# Keep the window open if something went wrong, so the message can be read.
if [ "$status" -ne 0 ]; then
    echo
    read -r -p "Press Enter to close..."
fi
exit "$status"
