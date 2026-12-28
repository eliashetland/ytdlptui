"""Fixed choices and file locations."""

import os
import sys
from pathlib import Path

VIDEO_FORMATS = {
    "mp4": "plays on almost everything",
    "mkv": "holds anything, best for VLC",
    "webm": "for the web",
    "mov": "for Apple editing apps",
}
AUDIO_FORMATS = {
    "mp3": "plays on everything",
    "m4a": "better sound per MB, good for Apple devices",
    "opus": "best sound per MB, fewer players",
    "flac": "lossless, large files",
    "wav": "uncompressed, very large files",
}
LOSSLESS = {"flac", "wav"}
NO_COVER_ART = {"webm", "wav"}
RESOLUTIONS = {2160: "4K", 1440: "2K", 1080: "Full HD", 720: "HD", 480: "small"}
BROWSERS = [
    name for name in ("chrome", "firefox", "safari", "edge", "brave")
    if name != "safari" or sys.platform == "darwin"
]

DOWNLOADS_DIR = Path.home() / "Downloads"

# Downloads are built here, inside the app's own folder, so they're easy to find.
TEMP_DIR = Path(__file__).resolve().parents[2] / "temp"
PREVIEW_DIR = TEMP_DIR / "preview"

if sys.platform == "win32":
    CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "ytdlptui"
else:
    CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ytdlptui"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
ARCHIVE_FILE = CONFIG_DIR / "downloaded.txt"  # For "Only new videos".
