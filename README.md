# ytdlptui

A small terminal UI for [yt-dlp](https://github.com/yt-dlp/yt-dlp). Pick options
with the arrow keys and press Enter; the default is already highlighted.

Works on macOS, Linux and Windows.

## Requirements

- Python 3.10+
- ffmpeg, for merging and conversion
- Deno, needed by yt-dlp for YouTube

macOS:

    brew install python ffmpeg deno

Windows (then open a new terminal so they are found):

    winget install Python.Python.3.13
    winget install Gyan.FFmpeg
    winget install DenoLand.Deno

On Linux, use your package manager.

## Setup and run

macOS and Linux:

    python3 -m pip install --user --break-system-packages -r requirements.txt
    python3 ytdlptui.py

Homebrew and many Linux distributions refuse a plain `pip install`, hence
`--break-system-packages`. Together with `--user` it installs into your own user
folder, not over the system's packages.

Windows (PowerShell or Command Prompt):

    py -m pip install -r requirements.txt
    py ytdlptui.py

On macOS you can also double-click `download-video.command` in Finder. It opens
Terminal and starts the app. To have it on your Desktop, make an alias
(right-click, Make Alias) and move that; a copy of the file would not work.

You can also pass a link or search words as an argument. Keep a link in double
quotes, because shells treat `?` and `&` specially. On Windows, use Windows
Terminal, PowerShell or Command Prompt; the arrow-key menus do not work in Git
Bash's default window.

## Using it

Paste a link, or type a few words to search YouTube. A link already on your
clipboard is filled in for you. Then answer the questions, check the summary and
start. Type `?` for help.

| Question       | Choices                                   | First-run default |
| -------------- | ----------------------------------------- | ----------------- |
| Playlist items | all, or tick the ones you want            | all               |
| Type           | video, audio only                         | video             |
| Video format   | mp4, mkv, webm, mov                       | mp4               |
| Max resolution | best, and those the video has up to 2160p | 1080p             |
| Subtitles      | none, or a language the video has         | none              |
| Audio format   | mp3, m4a, opus, flac, wav                 | mp3               |
| Audio quality  | best, 320, 192, 128 kbps                  | best              |
| Extras         | cover art, remove sponsors, only a part   | none              |
| Save to        | Downloads, file explorer, typed path      | `~/Downloads`     |

Your answers are remembered for next time. Before starting you can change them,
or show the matching `yt-dlp` command.

"Pick in file explorer" opens the system folder dialog (Finder on macOS). On
Linux it needs `zenity` or `kdialog`. Reading the clipboard on Linux needs
`wl-paste` or `xclip`.

Playlists are saved to a subfolder named after the playlist. Ctrl-C goes back to
the start, and quits from there.

If a download fails, the app says why in plain words. For videos that need a
sign-in, it can use your browser's cookies. It only does so when you choose it.

## Updating

If YouTube downloads stop working, update yt-dlp: type `?` and choose
"Update yt-dlp", or run:

    python3 -m pip install --user --break-system-packages -U "yt-dlp[default]"  # macOS, Linux
    py -m pip install -U "yt-dlp[default]"                                      # Windows

Remembered choices are in `~/.config/ytdlptui/settings.json`
(`%APPDATA%\ytdlptui` on Windows).
