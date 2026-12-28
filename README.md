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

You can also pass the URL as an argument. Keep it in double quotes, because
shells treat `?` and `&` specially. On Windows, use Windows Terminal, PowerShell
or Command Prompt; the arrow-key menus do not work in Git Bash's default window.

## Options

| Question       | Choices                              | Default          |
| -------------- | ------------------------------------ | ---------------- |
| Download       | one item, whole playlist             | from the URL     |
| Type           | video, audio only                    | video            |
| Video format   | mp4, mkv, webm, mov                  | mp4              |
| Max resolution | best, 2160p, 1440p, 1080p, 720p, 480p | 1080p           |
| Audio format   | mp3, m4a, opus, flac, wav            | mp3              |
| Audio quality  | best, 320, 192, 128 kbps             | best             |
| Save to        | Downloads, file explorer, typed path | `~/Downloads`    |

"Pick in file explorer" opens the system folder dialog (Finder on macOS). On
Linux it needs `zenity` or `kdialog`. If you cancel it, you are asked again.

Playlists are saved to a subfolder named after the playlist. Ctrl-C quits.
If YouTube downloads stop working, update yt-dlp:

    python3 -m pip install --user --break-system-packages -U "yt-dlp[default]"  # macOS, Linux
    py -m pip install -U "yt-dlp[default]"                                      # Windows
