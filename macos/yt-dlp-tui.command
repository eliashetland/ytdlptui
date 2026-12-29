#!/bin/bash
# Double-click in Finder to start ytdlptui.

# Use Homebrew's python, yt-dlp, ffmpeg and deno.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

cd "$(dirname "$0")/.." || exit 1
python3 ytdlptui.py "$@"
status=$?

# Keep the window open if something went wrong, so the message can be read.
if [ "$status" -ne 0 ]; then
    echo
    echo "If something is missing, double-click install.command in the macos folder."
    read -r -p "Press Enter to close..."
fi
exit "$status"
