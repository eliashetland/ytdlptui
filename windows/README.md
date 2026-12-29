# ytdlptui on Windows

How to use the app itself is in the [main README](../README.md).

## Install

Double-click `install.bat`. If SmartScreen warns, choose More info, Run anyway. Say
yes if Windows asks for permission. It is safe to run again.

Or run the same two steps yourself, in the project folder (the one with
`ytdlptui.py`):

    winget import -i windows\winget.json
    py -m pip install windows-curses

[winget.json](winget.json) lists the programs. winget comes with Windows 10 and 11;
if it is missing, install "App Installer" from the Microsoft Store.

| Program        | Why                                                        |
| -------------- | ---------------------------------------------------------- |
| Python         | runs the app                                               |
| yt-dlp         | does the downloading; includes what it needs for cover art |
| FFmpeg         | merges, converts and cuts                                  |
| Deno           | needed by yt-dlp for YouTube                               |
| windows-curses | draws the screen; Python on Windows lacks this part        |

Open a new terminal afterwards, so the programs are found.

## Start

Double-click `yt-dlp-tui.bat`, or run `py ytdlptui.py` in the project folder. If
SmartScreen warns the first time, choose More info, Run anyway.

For a Desktop icon, right-click `yt-dlp-tui.bat` and choose Send to, Desktop (create
shortcut). A copy of the file itself would not work.

## Good to know

- There are no desktop notifications on Windows.
- Remembered choices are in `%APPDATA%\ytdlptui`.
- To update yt-dlp, press `u` in the app or run `winget upgrade yt-dlp.yt-dlp`.
- "Missing: ffmpeg" or deno: run `install.bat` again, then open a new terminal.
