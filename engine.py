"""Everything ytdlptui does that isn't drawing the screen."""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
RESOLUTIONS = {2160: "4K", 1440: "2K", 1080: "Full HD", 720: "HD", 480: "small"}
NO_COVER_ART = {"webm", "wav"}
BROWSERS = ["chrome", "firefox", "safari", "edge", "brave"]
DEFAULT_DIR = Path.home() / "Downloads"

if sys.platform == "win32":
    CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "ytdlptui"
else:
    CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ytdlptui"
SETTINGS_FILE = CONFIG_DIR / "settings.json"
ARCHIVE_FILE = CONFIG_DIR / "downloaded.txt"  # For "Only new videos".

# --- Settings ----------------------------------------------------------------


def load_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(settings):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    except OSError:
        pass  # Remembering choices is only a convenience.


# --- Folders -----------------------------------------------------------------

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


MAC_APP_PICKER = """on run argv
    activate
    POSIX path of (choose application with title "Open with" with prompt (item 1 of argv) as alias)
end run"""


def open_with(path):
    """Let the user choose an app for a file, on macOS and Windows.

    False if that didn't work. Cancelling the dialog counts as working.
    """
    try:
        if sys.platform == "win32":
            subprocess.Popen(["rundll32", "shell32.dll,OpenAs_RunDLL", str(path)])
            return True
        chosen = subprocess.run(
            ["osascript", "-e", MAC_APP_PICKER, f"Open {Path(path).name} with:"],
            capture_output=True,
            encoding="utf-8",
        )
        app = chosen.stdout.strip()
        if chosen.returncode or not app:
            return "-128" in chosen.stderr  # AppleScript's "user cancelled".
        subprocess.run(["open", "-a", app, str(path)], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def run_with(program, path):
    """Open a file with a named program. False if it couldn't be started."""
    try:
        subprocess.Popen(
            [program, str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,  # Or it would draw over the screen.
            start_new_session=True,
        )
    except OSError:
        return False
    return True


def open_path(path):
    """Open a file or folder with its default app. False if that didn't work."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.run([opener, str(path)], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


# --- Finding something to download -------------------------------------------


def clipboard_link():
    """The link on the clipboard, or an empty string."""
    if sys.platform == "darwin":
        command = ["pbpaste"]
    elif sys.platform == "win32":
        command = ["powershell", "-NoProfile", "-Command", "Get-Clipboard"]
    elif shutil.which("wl-paste"):
        command = ["wl-paste", "--no-newline"]
    else:
        command = ["xclip", "-selection", "clipboard", "-o"]
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8", errors="replace", timeout=3
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    text = result.stdout.strip()
    return text if re.fullmatch(r"https?://\S+", text) else ""


def as_url(text):
    """The text as a URL, or None if it looks like search words."""
    if re.match(r"(https?://|ytsearch)", text, re.I):
        return text
    if re.fullmatch(r"(www\.)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}/\S*|www\.\S+", text, re.I):
        return f"https://{text}"
    return None


def is_video_in_playlist(url):
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    return "list" in query and ("v" in query or parsed.netloc == "youtu.be")


def clock(seconds):
    if not seconds:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def notify(title, text):
    """Show a desktop notification, where the system makes that easy."""
    if sys.platform == "darwin":
        script = """on run argv
            display notification (item 2 of argv) with title (item 1 of argv)
        end run"""
        command = ["osascript", "-e", script, title, text]
    elif shutil.which("notify-send"):
        command = ["notify-send", "--", title, text]
    else:
        return
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        pass


def thumbnail_url(entry):
    """The address of a video's picture, or None."""
    if entry.get("thumbnail"):
        return entry["thumbnail"]
    pictures = [t for t in entry.get("thumbnails") or [] if t.get("url")]
    return max(pictures, key=lambda t: t.get("width") or 0)["url"] if pictures else None


def fetch_thumbnail(address):
    """Save a picture for previewing. Returns its path, or None."""
    if urlparse(address).scheme not in ("http", "https"):
        return None
    try:
        with urllib.request.urlopen(address, timeout=20) as response:
            data = response.read(8_000_000)
            kind = response.headers.get_content_subtype()
        suffix = {"jpeg": "jpg", "png": "png", "webp": "webp", "gif": "gif"}.get(kind, "jpg")
        folder = TEMP_DIR / "preview"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"thumbnail-{hashlib.sha1(address.encode()).hexdigest()[:10]}.{suffix}"
        path.write_bytes(data)
    except (OSError, ValueError):
        return None
    return path


def preview(path):
    """Show a picture: in Quick Look on macOS, else in the default viewer."""
    if sys.platform != "darwin":
        return open_path(path)
    try:
        subprocess.Popen(["qlmanage", "-p", str(path)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        return False
    return True


def describe(entry):
    title = entry.get("title")
    if not title and entry.get("ie_key") == "Youtube":
        title = "(private or unavailable video)"
    title = title or entry.get("url") or "Untitled"
    channel = entry.get("channel") or entry.get("uploader")
    # The length goes first so it stays visible when a long line is cut off.
    text = f"{clock(entry.get('duration')):>7}  {title}"
    return f"{text}  · {channel}" if channel else text


def fetch_info(url, one_video, browser):
    """Look up what a URL points to without downloading it. Returns (info, errors)."""
    info, errors = fetch_one(url, one_video, browser)
    if info and info.get("_type") == "playlist":
        name_entries(info, browser)
    return info, errors


def name_entries(info, browser):
    """Some sites (NRK among them) list a playlist without any titles.

    Then each video has to be looked up to learn its name.
    """
    entries = info.get("entries") or []
    unnamed = [
        e for e in entries
        # YouTube only leaves out the title of videos that are unavailable.
        if e and e.get("url") and not e.get("title") and e.get("ie_key") != "Youtube"
    ][:200]
    if not unnamed:
        return
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = list(pool.map(lambda e: fetch_one(e["url"], True, browser)[0], unnamed))
    for entry, video in zip(unnamed, found):
        if video:
            entry.update(title=video.get("title"), duration=video.get("duration"),
                         thumbnail=video.get("thumbnail"))
    series = next((v["series"] for v in found if v and v.get("series")), None)
    title = info.get("title") or ""
    if series and series.lower() not in title.lower():
        info["title"] = f"{series} - {title}" if title else series


def fetch_one(url, one_video, browser):
    """Look up what a URL points to without downloading it. Returns (info, errors)."""
    command = [
        "yt-dlp", "--ignore-config", "--flat-playlist", "--dump-single-json",
        "--no-warnings", "--color", "never", "--encoding", "utf-8",
    ]
    if one_video:
        command.append("--no-playlist")
    if browser:
        command += ["--cookies-from-browser", browser]
    try:
        result = subprocess.run(
            [*command, "--", url],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        info = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return None, [f"ERROR: {error}"]
    errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR")]
    if not info:
        return None, errors or result.stderr.splitlines()[-3:] or ["ERROR: Nothing found"]
    return info, errors


def available_heights(info):
    """Resolutions this video is offered in (the shorter side), highest first."""
    heights = set()
    for f in info.get("formats") or []:
        if f.get("vcodec") != "none" and f.get("height"):
            heights.add(min(f["height"], f.get("width") or f["height"]))
    return sorted(heights, reverse=True)


def rough_size(info, height):
    """Approximate download size for a resolution, or an empty string."""

    def size(f):
        return f.get("filesize") or f.get("filesize_approx") or 0

    formats = info.get("formats") or []
    video = [
        size(f)
        for f in formats
        if f.get("vcodec") != "none"
        and f.get("height")
        and min(f["height"], f.get("width") or f["height"]) == height
    ]
    audio = [
        size(f) for f in formats if f.get("vcodec") == "none" and f.get("acodec") != "none"
    ]
    total = max(video, default=0)
    if not total:
        return ""
    total += max(audio, default=0)
    return f"about {total / 1e9:.1f} GB" if total >= 1e9 else f"about {total / 1e6:.0f} MB"


def parse_time(text):
    """'90', '1:30' or '1:02:03' as seconds. None if it isn't a time."""
    if not re.fullmatch(r"(\d+:){0,2}\d+", text):
        return None
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def subtitle_choices(info):
    """(label, (language, is_automatic)) pairs. info is None for unknown videos."""
    if info is None:
        return [
            ("English, where available", ("en.*", True)),
            ("All uploaded subtitles", ("all", False)),
        ]
    written = {
        lang: tracks
        for lang, tracks in (info.get("subtitles") or {}).items()
        if lang != "live_chat"
    }
    automatic = info.get("automatic_captions") or {}
    choices = []
    for lang, tracks in sorted(written.items(), key=lambda i: (i[0][:2] != "en", i[0])):
        name = next((t["name"] for t in tracks if t.get("name")), lang)
        choices.append((f"{name} [{lang}]", (lang, False)))
    if choices:
        choices.insert(0, (f"All uploaded subtitles ({len(choices)})", ("all", False)))
    # YouTube offers machine translations into 100+ languages; keep it short.
    spoken = info.get("language")
    for lang in dict.fromkeys([spoken and f"{spoken}-orig", spoken, "en"]):
        if lang and lang in automatic and lang not in written:
            name = next((t["name"] for t in automatic[lang] if t.get("name")), lang)
            choices.append((f"{name} [{lang}], auto-generated", (lang, True)))
    return choices


# --- Downloading -------------------------------------------------------------


def build_args(opts, browser=None):
    """The answers as yt-dlp command-line arguments, without the URL."""
    # Titles are cut off (in bytes) so long ones don't exceed Windows' path limit.
    if opts["playlist"]:
        template = (
            # "Sesong 1" alone says little, so lead with the series when known.
            "%(series&{} - |).60B%(playlist_title,title).80B/"
            "%(playlist_index|1)03d - %(title).100B"
        )
    else:
        template = "%(title).150B"
    if opts["clip"]:
        # Without this, a clip would count as "already downloaded".
        start, end = opts["clip"]
        template += f" (clip {start}-{'end' if end is None else end}s)"

    args = ["--paths", str(opts["folder"]), "--output", f"{template}.%(ext)s"]
    args.append("--yes-playlist" if opts["playlist"] else "--no-playlist")
    if opts["items"]:
        args += ["--playlist-items", opts["items"]]
    if browser:
        args += ["--cookies-from-browser", browser]

    fmt, quality = opts["format"], opts["quality"]
    if opts["kind"] == "audio":
        args += ["--format", "bestaudio/best", "--extract-audio", "--audio-format", fmt]
        if quality is not None:
            args += ["--audio-quality", quality if quality == "0" else f"{quality}K"]
    else:
        res = "res" if quality == "best" else f"res:{quality}"
        # Prefer streams that already fit the container, to avoid re-encoding.
        preferred = {
            "mp4": ["vcodec:h264", "acodec:aac"],
            "mov": ["vcodec:h264", "acodec:aac"],
            "webm": ["vcodec:vp9", "acodec:opus"],
            "mkv": [],
        }[fmt]
        args += ["--format", "bestvideo*+bestaudio/best"]
        args += ["--format-sort", ",".join([res, *preferred])]
        # webm only accepts some codecs: merge into mkv otherwise, then convert.
        args += ["--merge-output-format", "webm/mkv" if fmt == "webm" else fmt]
        args += ["--recode-video", fmt]

    if opts["subtitles"]:
        lang, automatic = opts["subtitles"]
        # "all" would otherwise include the chat replay of live streams.
        args += ["--embed-subs", "--sub-langs", "all,-live_chat" if lang == "all" else lang]
        if automatic:
            args.append("--write-auto-subs")
            if lang.endswith(".*"):
                args.append("--write-subs")
        if fmt == "webm":
            args += ["--sub-format", "vtt/best"]

    if "chapters" in opts["extras"]:
        args += ["--split-chapters", "--output",
                 "chapter:%(title).100B/%(section_number)02d - %(section_title).100B.%(ext)s"]
    if "archive" in opts["extras"]:
        args += ["--download-archive", str(ARCHIVE_FILE)]
    args.append("--embed-metadata")
    if "cover" in opts["extras"]:
        args.append("--embed-thumbnail")
    if "sponsors" in opts["extras"]:
        args += ["--sponsorblock-remove", "sponsor,selfpromo,interaction"]
    if opts["clip"]:
        start, end = opts["clip"]
        args += ["--download-sections", f"*{start}-{'inf' if end is None else end}"]
        args.append("--force-keyframes-at-cuts")
    return args


def command_line(url, args):
    command = ["yt-dlp", *args, url]
    if sys.platform == "win32":
        return subprocess.list2cmdline(command)
    return shlex.join(command)


# Downloads are built here, inside the app's own folder, so they're easy to find.
TEMP_DIR = Path(__file__).resolve().parent / "temp"
KEEP_MARK = ".keep"  # Marks a temp folder holding finished files.
PARTIAL_LIFETIME = 24 * 60 * 60  # Only matters if the app was killed.


def staging_folder(url, opts):
    """Where one download is built before its files are moved into place.

    The same download with the same settings gets the same place, so yt-dlp
    can continue what an earlier attempt left there.
    """
    key = json.dumps(
        [url, str(opts["folder"]), opts["kind"], opts["format"], opts["quality"],
         opts["items"], opts["clip"], opts["subtitles"], sorted(opts["extras"])]
    )
    return TEMP_DIR / f"download-{hashlib.sha1(key.encode()).hexdigest()[:10]}"


def remove_old_partials():
    """Delete what a killed app left behind, once it's a day old."""
    if not TEMP_DIR.is_dir():
        return
    for path in TEMP_DIR.iterdir():
        try:
            if (path.is_dir() and not (path / KEEP_MARK).exists()
                    and time.time() - path.stat().st_mtime > PARTIAL_LIFETIME):
                shutil.rmtree(path)
        except OSError:
            pass


def download_command(url, opts, browser, staging):
    """The yt-dlp process to run, with output that is easy to follow."""
    progress = "|".join(
        [f"%(progress.{key})s" for key in ("_percent_str", "_speed_str", "_eta_str")]
        + [f"%(info.{key})s" for key in ("vcodec", "playlist_autonumber", "n_entries")]
    )
    # A resumed playlist must not fetch what it already delivered. The list lives
    # in the staging folder, so it goes away with it.
    delivered = []
    if opts["playlist"] and "archive" not in opts["extras"]:
        delivered = ["--download-archive", str(Path(staging) / ".done")]
    return [
        "yt-dlp", "--ignore-config", *delivered,
        *build_args({**opts, "folder": staging}, browser),
        # Keep going if one playlist entry is private, removed, etc.
        "--no-abort-on-error" if opts["playlist"] else "--abort-on-error",
        "--concat-playlist", "never",
        "--newline", "--progress", "--no-quiet", "--no-simulate",
        "--color", "never", "--encoding", "utf-8",
        "--progress-template", f"download:PROGRESS|{progress}",
        "--print", "after_move:SAVED|%(filepath)s",
        "--", url,
    ]


# --- Explaining problems -----------------------------------------------------

# (pattern, explanation, what might fix it)
PROBLEMS = [
    (r"confirm your age|age.restricted", "This video is age-restricted. You need to be signed in.", "cookies"),
    (r"not a bot|HTTP Error 429|Too Many Requests", "The site is limiting you. Wait a while, or use your browser's sign-in.", "cookies"),
    (r"Private video|members.only|Join this channel|login required|sign in|log in", "This needs an account that has access to it.", "cookies"),
    (r"could not (find|copy).*cookies|cookies database|failed to decrypt", "Could not read the browser's cookies. Close that browser, or pick another.", "cookies"),
    (r"Unsupported URL", "This link isn't one yt-dlp can download from. Is it the page with the video?", None),
    (r"Video unavailable|has been removed|does not exist|HTTP Error 404", "The video is gone, or the link is wrong.", None),
    (r"not available in your country|geo.restrict", "This is blocked in your country.", None),
    (r"DRM", "This is copy-protected (DRM) and can't be downloaded.", None),
    (r"is not a valid URL|Incomplete YouTube ID", "The link looks incomplete. Copy it again.", None),
    (r"Temporary failure|getaddrinfo|resolve host|nodename nor servname|timed out|Connection (refused|reset)", "Could not connect. Check your internet connection.", None),
    (r"No space left", "The disk is full.", None),
    (r"Permission denied|Read-only file system", "You can't write to that folder. Choose another.", None),
    (r"HTTP Error 403|Requested format is not available|Unable to extract|nsig|Signature", "The site may have changed. Updating yt-dlp usually fixes this.", "update"),
]


def diagnose(errors):
    """Return (explanation, fix) for the first known problem."""
    text = "\n".join(errors)
    for pattern, explanation, fix in PROBLEMS:
        if re.search(pattern, text, re.I):
            return explanation, fix
    return "See the error above. Updating yt-dlp fixes many problems.", "update"


def browsers():
    return [b for b in BROWSERS if b != "safari" or sys.platform == "darwin"]


def update_command():
    """Update yt-dlp the same way it was installed."""
    path = os.path.realpath(shutil.which("yt-dlp") or "yt-dlp")
    if "Cellar" in path:
        return ["brew", "upgrade", "yt-dlp"]
    if sys.platform == "win32":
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


def copy_text(text):
    """Put text on the clipboard. False if that isn't possible."""
    if sys.platform == "darwin":
        command = ["pbcopy"]
    elif sys.platform == "win32":
        command = ["clip"]
    elif shutil.which("wl-copy"):
        command = ["wl-copy"]
    else:
        command = ["xclip", "-selection", "clipboard"]
    try:
        subprocess.run(command, input=text, encoding="utf-8", check=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return True
