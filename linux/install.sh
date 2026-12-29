#!/bin/bash
# Installs everything ytdlptui needs. Safe to run again.
# Also used by install.desktop.

export PATH="/home/linuxbrew/.linuxbrew/bin:$PATH"
cd "$(dirname "$0")" || exit 1

finish() {
    echo
    echo "$1"
    read -r -p "Press Enter to close..."
    exit "$2"
}

if ! command -v brew >/dev/null; then
    echo "ytdlptui needs Homebrew (https://brew.sh), which installs its programs."
    echo "It asks for your password. Nothing shows while you type it."
    echo "To use your package manager instead, answer n and see README.md in this folder."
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

brew bundle --file ../macos/Brewfile ||
    finish "Something went wrong. See the messages above, then try again." 1
finish "Finished. Start the app with yt-dlp-tui.desktop." 0
