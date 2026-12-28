"""Turning options into yt-dlp commands."""

import os
import shlex
import shutil
import subprocess
from dataclasses import replace
from datetime import date

from .config import ARCHIVE_FILE
from .system import WINDOWS

# How yt-dlp is told to mark the lines that the job reads back.
PROGRESS_MARK = "PROGRESS|"
SAVED_MARK = "SAVED|"
PROGRESS_FIELDS = (
    "progress._percent_str", "progress._speed_str", "progress._eta_str",
    "info.vcodec", "info.playlist_autonumber", "info.n_entries",
)

# Prefer streams that already fit the container, to avoid re-encoding.
PREFERRED_CODECS = {
    "mp4": ["vcodec:h264", "acodec:aac"],
    "mov": ["vcodec:h264", "acodec:aac"],
    "webm": ["vcodec:vp9", "acodec:opus"],
    "mkv": [],
}


# --- Building blocks ---------------------------------------------------------


def _output_args(options):
    # Titles are cut off (in bytes) so long ones don't exceed Windows' path limit.
    if options.playlist:
        template = (
            # "Sesong 1" alone says little, so lead with the series when known.
            "%(series&{} - |).60B%(playlist_title,title).80B/"
            "%(playlist_index|1)03d - %(title).100B"
        )
    else:
        template = "%(title).150B"
    if options.clip:
        start, end = options.clip
        template += f" (clip {start}-{'end' if end is None else end}s)"

    args = ["--paths", str(options.folder), "--output", f"{template}.%(ext)s"]
    args.append("--yes-playlist" if options.playlist else "--no-playlist")
    if options.items:
        args += ["--playlist-items", ",".join(map(str, options.items))]
    return args


def _audio_args(options):
    args = ["--format", "bestaudio/best", "--extract-audio", "--audio-format", options.format]
    if options.quality is not None:
        quality = options.quality if options.quality == "0" else f"{options.quality}K"
        args += ["--audio-quality", quality]
    return args


def _video_args(options):
    resolution = "res" if options.quality == "best" else f"res:{options.quality}"
    # webm only accepts some codecs: merge into mkv otherwise, then convert.
    container = "webm/mkv" if options.format == "webm" else options.format
    return [
        "--format", "bestvideo*+bestaudio/best",
        "--format-sort", ",".join([resolution, *PREFERRED_CODECS[options.format]]),
        "--merge-output-format", container,
        "--recode-video", options.format,
    ]


def _subtitle_args(options):
    if not options.subtitles:
        return []
    language, automatic = options.subtitles
    # "all" would otherwise include the chat replay of live streams.
    languages = "all,-live_chat" if language == "all" else language
    args = ["--embed-subs", "--sub-langs", languages]
    if automatic:
        args.append("--write-auto-subs")
        if language.endswith(".*"):
            args.append("--write-subs")
    if options.format == "webm":
        args += ["--sub-format", "vtt/best"]
    return args


def _extra_args(options):
    args = []
    if "chapters" in options.extras:
        args += [
            "--split-chapters", "--output",
            "chapter:%(title).100B/%(section_number)02d - %(section_title).100B.%(ext)s",
        ]
    if "archive" in options.extras:
        args += ["--download-archive", str(ARCHIVE_FILE)]
    args.append("--embed-metadata")
    if "cover" in options.extras:
        args.append("--embed-thumbnail")
    if "sponsors" in options.extras:
        args += ["--sponsorblock-remove", "sponsor,selfpromo,interaction"]
    if options.clip:
        start, end = options.clip
        args += ["--download-sections", f"*{start}-{'inf' if end is None else end}"]
        args.append("--force-keyframes-at-cuts")
    return args


def build_args(options, browser=None):
    """The options as yt-dlp command-line arguments, without the URL."""
    return [
        *_output_args(options),
        *(["--cookies-from-browser", browser] if browser else []),
        *(_audio_args(options) if options.kind == "audio" else _video_args(options)),
        *_subtitle_args(options),
        *_extra_args(options),
    ]


# --- Whole commands ----------------------------------------------------------


def shown_command(url, options, browser):
    """The command as you'd type it in a terminal."""
    command = ["yt-dlp", *build_args(options, browser), url]
    return subprocess.list2cmdline(command) if WINDOWS else shlex.join(command)


def download_command(url, options, browser, staging):
    """The process to run: downloads into staging, with output a job can read."""
    # A resumed playlist must not fetch what it already delivered. The list lives
    # in the staging folder, so it goes away with it.
    delivered = []
    if options.playlist and "archive" not in options.extras:
        delivered = ["--download-archive", str(staging / ".done")]
    progress = "|".join(f"%({field})s" for field in PROGRESS_FIELDS)
    return [
        "yt-dlp", "--ignore-config", *delivered,
        *build_args(replace(options, folder=staging), browser),
        # Keep going if one playlist entry is private, removed, etc.
        "--no-abort-on-error" if options.playlist else "--abort-on-error",
        # Joining a playlist into one file would need files we've moved away.
        "--concat-playlist", "never",
        "--newline", "--progress", "--no-quiet", "--no-simulate",
        "--color", "never", "--encoding", "utf-8",
        "--progress-template", f"download:{PROGRESS_MARK}{progress}",
        "--print", f"after_move:{SAVED_MARK}%(filepath)s",
        "--", url,
    ]


# --- yt-dlp itself -----------------------------------------------------------


def update_command():
    """Update yt-dlp the same way it was installed."""
    if "Cellar" in os.path.realpath(shutil.which("yt-dlp") or "yt-dlp"):
        return ["brew", "upgrade", "yt-dlp"]
    if WINDOWS:
        return ["winget", "upgrade", "yt-dlp.yt-dlp"]
    return ["yt-dlp", "-U"]


def outdated_warning():
    """yt-dlp versions are release dates, and old ones stop working."""
    try:
        version = subprocess.run(
            ["yt-dlp", "--version"], capture_output=True, encoding="utf-8", timeout=30
        ).stdout.strip()
        year, month, day = map(int, version.split(".")[:3])
        age = (date.today() - date(year, month, day)).days
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if age > 90:
        return f"yt-dlp is {age} days old. If downloads fail, press u to update it."
    return None
