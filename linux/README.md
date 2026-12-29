# ytdlptui on Linux

How to use the app itself is in the [main README](../README.md).

## Install

Right-click `install.desktop`, choose Allow Launching, and double-click it. It is safe
to run again. It uses [Homebrew](https://brew.sh); if you don't have that yet, it
offers to install it first. If double-clicking does nothing, run `linux/install.sh` in
the project folder.

Or, with Homebrew, run this in the project folder (the one with `ytdlptui.py`). It uses
the same list as macOS and skips what is only for Macs:

    brew bundle --file macos/Brewfile

Or install these with your package manager:

| Package | Why                          |
| ------- | ---------------------------- |
| python  | runs the app (3.10 or newer) |
| yt-dlp  | does the downloading         |
| ffmpeg  | merges, converts and cuts    |
| deno    | needed by yt-dlp for YouTube |

Distribution packages of yt-dlp are often old. If downloads fail, install a newer one.

Optional, from your package manager:

| Package                   | For                                  |
| ------------------------- | ------------------------------------ |
| `zenity` or `kdialog`     | the folder picker                    |
| `wl-clipboard` or `xclip` | filling in a link from the clipboard |
| `notify-send` (libnotify) | desktop notifications                |

## Start

Right-click `yt-dlp-tui.desktop` and choose Allow Launching. After that, double-click
it. Keep it in this folder, because a copy elsewhere would not work.

File managers differ. If double-clicking does nothing, run this in the project folder:

    linux/yt-dlp-tui.sh

## Good to know

- Clicking a notification does nothing on Linux.
- To update yt-dlp, press `u` in the app, or update it the way you installed it.
- "Missing: ffmpeg" or deno: run the installer again, then open a new terminal.
