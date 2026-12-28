#!/usr/bin/env python3
"""A small arrow-key terminal UI for yt-dlp."""

import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import questionary
import yt_dlp
from questionary import Choice

VIDEO_FORMATS = ["mp4", "mkv", "webm", "mov"]
AUDIO_FORMATS = ["mp3", "m4a", "opus", "flac", "wav"]
LOSSLESS = {"flac", "wav"}
DEFAULT_DIR = Path.home() / "Downloads"


class Cancelled(Exception):
    pass


def ask(question):
    """Run a prompt; Ctrl-C returns None, which we turn into Cancelled."""
    answer = question.ask()
    if answer is None:
        raise Cancelled
    return answer


def select(message, choices, default):
    return ask(questionary.select(message, choices=choices, default=default))


MAC_PICKER = """on run argv
    activate
    set startDir to POSIX file (item 1 of argv)
    POSIX path of (choose folder with prompt "Save downloads to" default location startDir)
end run"""

# The hidden always-on-top form keeps the dialog from opening behind the terminal.
WINDOWS_PICKER = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = 'Save downloads to'
if ($dialog.ShowDialog($owner) -eq 'OK') { $dialog.SelectedPath }
"""


def pick_folder(start):
    """Open the system folder dialog. None if cancelled or there is no dialog."""
    if sys.platform == "darwin":
        command = ["osascript", "-e", MAC_PICKER, str(start)]
    elif sys.platform == "win32":
        command = ["powershell", "-NoProfile", "-STA", "-Command", WINDOWS_PICKER]
    elif shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", f"--filename={start}/"]
    elif shutil.which("kdialog"):
        command = ["kdialog", "--getexistingdirectory", str(start)]
    else:
        return None
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8")
    except OSError:
        return None
    chosen = result.stdout.strip()
    return Path(chosen) if result.returncode == 0 and chosen else None


def ask_folder():
    while True:
        how = select(
            "Save to",
            [
                Choice(f"Downloads ({DEFAULT_DIR})", "default"),
                Choice("Pick in file explorer...", "pick"),
                Choice("Type a path", "type"),
            ],
            "default",
        )
        if how == "default":
            return DEFAULT_DIR
        if how == "type":
            typed = ask(
                questionary.path("Path", default=str(DEFAULT_DIR), only_directories=True)
            )
            return Path(typed).expanduser()
        folder = pick_folder(DEFAULT_DIR if DEFAULT_DIR.is_dir() else Path.home())
        if folder:
            print(f"Selected {folder}")
            return folder
        print("No folder picked.")


def default_scope(url):
    """Playlist pages default to 'playlist', a video inside a playlist to 'one'."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    is_playlist_page = "/playlist" in parsed.path or "/sets/" in parsed.path
    return "playlist" if is_playlist_page and "v" not in query else "one"


def ask_options(url):
    scope = select(
        "Download",
        [Choice("Just this one item", "one"), Choice("Whole playlist", "playlist")],
        default_scope(url),
    )
    kind = select(
        "Type",
        [Choice("Video", "video"), Choice("Audio only", "audio")],
        "video",
    )

    quality = None
    if kind == "video":
        fmt = select("File format", VIDEO_FORMATS, "mp4")
        quality = select(
            "Max resolution",
            [Choice("Best available", "best")]
            + [Choice(f"{h}p", h) for h in ("2160", "1440", "1080", "720", "480")],
            "1080",
        )
    else:
        fmt = select("File format", AUDIO_FORMATS, "mp3")
        if fmt not in LOSSLESS:
            quality = select(
                "Audio quality",
                [Choice("Best (VBR)", "0")]
                + [Choice(f"{k} kbps", k) for k in ("320", "192", "128")],
                "0",
            )

    folder = ask_folder()

    return {
        "scope": scope,
        "kind": kind,
        "format": fmt,
        "quality": quality,
        "folder": folder,
    }


def build_ydl_opts(opts):
    # Titles are cut off (in bytes) so long ones don't exceed Windows' path limit.
    if opts["scope"] == "playlist":
        template = (
            "%(playlist_title,title).80B/"
            "%(playlist_index|1)03d - %(title).100B [%(id)s].%(ext)s"
        )
    else:
        template = "%(title).150B [%(id)s].%(ext)s"

    ydl_opts = {
        "paths": {"home": str(opts["folder"])},
        "outtmpl": {"default": template},
        "noplaylist": opts["scope"] == "one",
        # Keep going if one playlist entry is private, removed, etc.
        "ignoreerrors": opts["scope"] == "playlist",
    }
    if opts["scope"] == "one":
        # A playlist URL has no single video to pick, so take its first entry.
        ydl_opts["playlist_items"] = "1"

    fmt = opts["format"]
    if opts["kind"] == "audio":
        ydl_opts["format"] = "bestaudio/best"
        extract = {"key": "FFmpegExtractAudio", "preferredcodec": fmt}
        if opts["quality"] is not None:
            extract["preferredquality"] = opts["quality"]
        ydl_opts["postprocessors"] = [extract, {"key": "FFmpegMetadata"}]
    else:
        ydl_opts["format"] = "bestvideo*+bestaudio/best"
        res = "res" if opts["quality"] == "best" else f"res:{opts['quality']}"
        # Prefer streams that already fit the container, to avoid re-encoding.
        preferred = {
            "mp4": ["vcodec:h264", "acodec:aac"],
            "mov": ["vcodec:h264", "acodec:aac"],
            "webm": ["vcodec:vp9", "acodec:opus"],
            "mkv": [],
        }[fmt]
        ydl_opts["format_sort"] = [res, *preferred]
        # webm only accepts some codecs: merge into mkv otherwise, then convert.
        ydl_opts["merge_output_format"] = "webm/mkv" if fmt == "webm" else fmt
        ydl_opts["postprocessors"] = [
            # "preferedformat" is spelled this way in yt-dlp.
            {"key": "FFmpegVideoConvertor", "preferedformat": fmt},
            {"key": "FFmpegMetadata"},
        ]
    return ydl_opts


def download(url, opts):
    """Return True if everything downloaded and converted."""
    opts["folder"].mkdir(parents=True, exist_ok=True)
    try:
        with yt_dlp.YoutubeDL(build_ydl_opts(opts)) as ydl:
            return ydl.download([url]) == 0
    except yt_dlp.utils.DownloadError:
        return False  # yt-dlp has already printed the reason


def main():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        hint = "winget install Gyan.FFmpeg" if sys.platform == "win32" else "brew install ffmpeg"
        sys.exit(f"ffmpeg is required for conversion. Install it (e.g. {hint}) and reopen the terminal.")

    url = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        while True:
            if not url:
                url = ask(questionary.text("URL (empty to quit)")).strip()
                if not url:
                    return
            opts = ask_options(url)
            if ask(questionary.confirm("Start download?", default=True)):
                if download(url, opts):
                    print(f"\nDone. Saved to {opts['folder']}\n")
                else:
                    print("\nSomething failed, see the errors above.\n")
            url = None
    except (Cancelled, KeyboardInterrupt):
        print("\nBye.")


if __name__ == "__main__":
    main()
