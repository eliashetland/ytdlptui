# ytdlptui on macOS

How to use the app itself is in the [main README](../README.md).

## Install

Double-click `install.command`. It is safe to run again. Everything comes from
[Homebrew](https://brew.sh); if you don't have that yet, it offers to install it first.
No pip packages are needed.

Or, with Homebrew, run this in the project folder (the one with `ytdlptui.py`):

    brew bundle --file macos/Brewfile

This installs what is listed in the [Brewfile](Brewfile):

| Package           | Why                                                        |
| ----------------- | ---------------------------------------------------------- |
| python            | runs the app (3.10 or newer)                               |
| yt-dlp            | does the downloading; includes what it needs for cover art |
| ffmpeg            | merges, converts and cuts                                  |
| deno              | needed by yt-dlp for YouTube                               |
| terminal-notifier | makes notifications open the file when clicked             |

## Start

Double-click `yt-dlp-tui.command`, or run `python3 ytdlptui.py` in the project folder.

For a Desktop icon, right-click `yt-dlp-tui.command`, choose Make Alias, and move the
alias to the Desktop. A copy of the file itself would not work.

If macOS refuses to open a `.command` file, for example because the project was
downloaded as a zip, open System Settings > Privacy & Security and choose Open Anyway.

## Notifications

The first time, macOS asks whether terminal-notifier may send notifications. To keep
them on screen until you close them, set its style to Persistent in System Settings >
Notifications.

Clicking one opens the finished file, or the folder for a playlist (also if some of
its videos failed).

## Good to know

- To select text with the mouse in Terminal, hold `fn` while dragging.
- `p` shows pictures in Quick Look. Close it with Space or Esc.
- To update yt-dlp, press `u` in the app or run `brew upgrade yt-dlp`.
- "Missing: ffmpeg" or deno: run `install.command` again, then open a new terminal.
