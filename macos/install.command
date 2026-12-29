#!/bin/bash
# Double-click in Finder to install everything ytdlptui needs. Safe to run again.

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")" || exit 1

finish() {
    echo
    echo "$1"
    read -r -p "Press Enter to close..."
    exit "$2"
}

if ! command -v brew >/dev/null; then
    echo "ytdlptui needs Homebrew (https://brew.sh), which installs its programs."
    echo "It asks for your Mac's password. Nothing shows while you type it."
    read -r -p "Install Homebrew now? [y/N] " answer
    case "$answer" in
        [Yy]*) ;;
        *) finish "Nothing was installed." 1 ;;
    esac
    script="$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" ||
        finish "Could not download Homebrew. Check your internet connection." 1
    /bin/bash -c "$script"
    command -v brew >/dev/null || finish "Homebrew was not installed. See the messages above." 1
fi

brew bundle --file Brewfile ||
    finish "Something went wrong. See the messages above, then try again." 1
finish "Finished. Start the app with yt-dlp-tui.command." 0
