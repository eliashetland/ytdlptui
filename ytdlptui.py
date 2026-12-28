#!/usr/bin/env python3
"""A small arrow-key terminal UI for yt-dlp."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import questionary
import yt_dlp
from questionary import Choice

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

HELP = """
How it works
  1. Paste a link to a video, song or playlist. YouTube and many other sites work.
     No link? Type a few words to search YouTube.
  2. Answer the questions. Arrow keys move, Enter picks. The highlighted answer
     is a sensible default, and your choices are remembered for next time.
  3. Check the summary and start.

Good to know
  Video or audio    Audio only keeps the sound, for music and podcasts.
  Resolution        Higher looks sharper and takes more space. 1080p suits most.
  Subtitles         Stored inside the video; turn them on in your video player.
  Sponsor removal   Cuts paid promotions from YouTube videos, using timestamps
                    that viewers submit to SponsorBlock.
  Existing files    A file with the same name is not downloaded again.
  Ctrl-C            Goes back to the start. At the start, it quits.
"""


class Cancelled(Exception):
    pass


# --- Prompts -----------------------------------------------------------------


def ask(question):
    """Run a prompt; Ctrl-C returns None, which we turn into Cancelled."""
    answer = question.ask()
    if answer is None:
        raise Cancelled
    return answer


def select(message, choices, default=None):
    """A menu. A default that isn't among the choices is ignored."""
    values = [c.value if isinstance(c, Choice) else c for c in choices]
    if default not in values:
        default = None
    return ask(questionary.select(message, choices=choices, default=default))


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


def ask_folder(last):
    while True:
        choices = [Choice(f"Downloads ({DEFAULT_DIR})", "default")]
        if last and last != DEFAULT_DIR:
            choices.insert(0, Choice(f"Same as last time ({last})", "last"))
        choices += [Choice("Pick in file explorer...", "pick"), Choice("Type a path", "type")]
        how = select("Save to", choices)
        if how == "default":
            return DEFAULT_DIR
        if how == "last":
            return last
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


def open_folder(folder):
    try:
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.run([opener, str(folder)], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        print(f"Could not open it. The files are in {folder}")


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


def describe(entry):
    title = entry.get("title")
    if not title and entry.get("ie_key") == "Youtube":
        title = "(private or unavailable video)"
    title = title or entry.get("url") or "Untitled"
    details = [entry.get("channel") or entry.get("uploader"), clock(entry.get("duration"))]
    details = ", ".join(d for d in details if d)
    return f"{title}  ({details})" if details else title


class Downloader(yt_dlp.YoutubeDL):
    """YoutubeDL that also remembers its error messages, so we can explain them."""

    def __init__(self, params):
        self.errors = []
        super().__init__(params)

    def trouble(self, message=None, *args, **kwargs):
        if message:
            self.errors.append(message)
        return super().trouble(message, *args, **kwargs)


def fetch_info(url, one_video, browser):
    """Look up what a URL points to without downloading it. Returns (info, errors)."""
    args = ["--ignore-config", "--flat-playlist", "--quiet", "--no-warnings"]
    if one_video:
        args.append("--no-playlist")
    if browser:
        args += ["--cookies-from-browser", browser]
    params = yt_dlp.parse_options(args).ydl_opts
    params["ignoreerrors"] = False
    errors = []
    try:
        with Downloader(params) as ydl:
            errors = ydl.errors
            return ydl.extract_info(url, download=False), errors
    except Exception as error:  # Extractors and cookie loading raise many types.
        return None, errors or [str(error)]


def search(words):
    """Search YouTube and let the user pick a result. None to go back."""
    print("Searching YouTube...")
    info, errors = fetch_info(f"ytsearch10:{words}", False, None)
    if info is None:
        explain(errors)
        return None
    results = [e for e in info.get("entries") or [] if e.get("url")]
    if not results:
        print("Nothing found. Try other words.")
        return None
    choices = [Choice(describe(e), e["url"]) for e in results]
    choices.append(Choice("None of these, go back", ""))
    return select("Which one?", choices) or None


# --- Questions about how to download -----------------------------------------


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


def ask_resolution(info, last):
    """Return (answer, what to remember). None keeps the previous default."""
    heights = available_heights(info) if info else []
    offered = [h for h in RESOLUTIONS if not heights or h <= heights[0]]
    if heights and heights[0] < 480:
        return "best", None
    choices = [Choice("Best available", "best")]
    for h in offered:
        size = rough_size(info, h) if h in heights else ""
        label = f"{h}p  {RESOLUTIONS[h]}" + (f", {size}" if size else "")
        choices.append(Choice(label, str(h)))
    wanted = last or "1080"
    if wanted != "best" and offered and int(wanted) > offered[0]:
        wanted = str(offered[0])
    picked = select("Max resolution", choices, wanted)
    # Accepting a default lowered to fit this video isn't a new preference.
    lowered = last and wanted != last and picked == wanted
    return picked, None if lowered else picked


def ask_subtitles(info, last):
    """Return (answer, what to remember). None keeps the previous default.

    The answer is (language, is_automatic), or None for no subtitles.
    """
    choices = [Choice("No subtitles", "none")]
    if info:
        written = {
            lang: tracks
            for lang, tracks in (info.get("subtitles") or {}).items()
            if lang != "live_chat"
        }
        automatic = info.get("automatic_captions") or {}
        for lang, tracks in sorted(written.items(), key=lambda i: (i[0][:2] != "en", i[0])):
            name = next((t["name"] for t in tracks if t.get("name")), lang)
            choices.append(Choice(f"{name} [{lang}]", (lang, False)))
        # YouTube offers machine translations into 100+ languages; keep it short.
        spoken = info.get("language")
        for lang in dict.fromkeys([spoken and f"{spoken}-orig", spoken, "en"]):
            if lang and lang in automatic and lang not in written:
                name = next((t["name"] for t in automatic[lang] if t.get("name")), lang)
                choices.append(Choice(f"{name} [{lang}], auto-generated", (lang, True)))
        if len(choices) == 1:
            return None, None
    else:
        choices += [
            Choice("English, where available", ("en.*", True)),
            Choice("Another language...", "other"),
        ]

    # Values are tuples, so match the remembered language by hand.
    default = next(
        (c.value for c in choices if isinstance(c.value, (tuple, list)) and c.value[0] == last),
        "none",
    )
    picked = select("Subtitles", choices, default)
    if picked == "other":
        code = ask(questionary.text("Language code (e.g. es, fr, de, no)")).strip()
        return ((f"{code}.*", True), f"{code}.*") if code else (None, None)
    if picked != "none":
        return tuple(picked), picked[0]
    # "No subtitles" only counts if the remembered language was on offer.
    return None, "none" if not last or last == "none" or default != "none" else None


def parse_time(text):
    """'90', '1:30' or '1:02:03' as seconds. None if it isn't a time."""
    if not re.fullmatch(r"(\d+:){0,2}\d+", text):
        return None
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def ask_time(message, fallback, limit):
    def check(text):
        text = text.strip()
        if not text:
            return True
        seconds = parse_time(text)
        if seconds is None:
            return "Write it like 90, 1:30 or 1:02:03"
        if limit and seconds > limit:
            return f"The video is only {clock(limit)} long"
        return True

    text = ask(questionary.text(message, validate=check)).strip()
    return parse_time(text) if text else fallback


def ask_clip(info):
    """Return (start, end) in seconds; end is None for 'to the end'."""
    duration = info.get("duration")
    while True:
        start = ask_time("Start at (Enter = beginning)", 0, duration)
        end = ask_time("End at (Enter = end)", None, duration)
        if end is None or end > start:
            return start, end
        print("The end must be after the start.")


def ask_playlist_items(entries):
    """Return '' for everything, or a yt-dlp item list such as '1,4,5'."""
    how = select(
        f"Which of the {len(entries)} items?",
        [Choice("All of them", "all"), Choice("Let me tick the ones I want", "pick")],
    )
    if how == "all":
        return ""
    choices = [Choice(f"{n:>3}. {describe(e)}", n) for n, e in enumerate(entries, 1) if e]
    picked = ask(
        questionary.checkbox(
            "Items (Space ticks, a ticks all, Enter confirms)",
            choices=choices,
            validate=lambda chosen: True if chosen else "Tick at least one",
        )
    )
    return ",".join(map(str, picked))


def ask_extras(info, opts, last):
    single = info is not None
    youtube = opts["youtube"]
    choices = []
    if opts["format"] not in NO_COVER_ART:
        choices.append(Choice("Add cover art (thumbnail inside the file)", "cover"))
    if youtube:
        choices.append(Choice("Cut out sponsor segments", "sponsors"))
    if single and not info.get("is_live"):
        choices.append(Choice("Only download part of it", "clip"))
    if not choices:
        return set(), last
    offered = {choice.value for choice in choices}
    for choice in choices:
        choice.checked = choice.value in last
    picked = set(
        ask(questionary.checkbox("Extras (Space ticks, Enter continues)", choices=choices))
    )
    # Clipping is a one-off, never preselect it. Hidden choices stay as they were.
    keep = sorted((picked - {"clip"}) | (set(last) - offered))
    if {"clip", "sponsors"} <= picked:
        # Sponsor timestamps refer to the whole video, so they'd cut a clip wrongly.
        print("Sponsor removal is skipped when you only download part of a video.")
        picked.remove("sponsors")
    return picked, keep


def ask_options(info, settings):
    """Ask how to download. info is the looked-up page.

    opts["remember"] holds the new defaults. Questions that weren't asked, or
    couldn't offer the previous default, are left out so it survives.
    """
    entries = list(info.get("entries") or [])
    is_playlist = info.get("_type") == "playlist"
    single = None if is_playlist else info
    opts = {
        "playlist": is_playlist,
        "items": ask_playlist_items(entries) if len(entries) > 1 else "",
        "youtube": "youtu" in (info.get("extractor") or "").lower(),
        "subtitles": None,
        "clip": None,
    }

    kind = select(
        "Type",
        [Choice("Video", "video"), Choice("Audio only (music, podcasts)", "audio")],
        settings.get("kind", "video"),
    )
    opts["kind"] = kind
    defaults = opts["remember"] = {"kind": kind}
    formats = VIDEO_FORMATS if kind == "video" else AUDIO_FORMATS
    opts["format"] = select(
        "File format",
        [Choice(f"{name:<5} {text}", name) for name, text in formats.items()],
        settings.get(f"{kind}_format", "mp4" if kind == "video" else "mp3"),
    )

    defaults[f"{kind}_format"] = opts["format"]

    opts["quality"] = None
    if kind == "video":
        opts["quality"], resolution = ask_resolution(single, settings.get("resolution"))
        opts["subtitles"], language = ask_subtitles(single, settings.get("subtitles"))
        if resolution:
            defaults["resolution"] = resolution
        if language:
            defaults["subtitles"] = language
    elif opts["format"] not in LOSSLESS:
        opts["quality"] = select(
            "Audio quality",
            [Choice("Best (recommended)", "0")]
            + [Choice(f"{k} kbps", k) for k in ("320", "192", "128")],
            settings.get("audio_quality", "0"),
        )
        defaults["audio_quality"] = opts["quality"]

    opts["extras"], defaults["extras"] = ask_extras(single, opts, settings.get("extras", []))
    if "clip" in opts["extras"]:
        opts["clip"] = ask_clip(info)

    last = settings.get("folder")
    opts["folder"] = ask_folder(Path(last) if last else None)
    defaults["folder"] = str(opts["folder"])
    return opts


def remember(settings, opts):
    settings.update(opts["remember"])
    save_settings(settings)


# --- Downloading -------------------------------------------------------------


def build_args(opts, browser=None):
    """The answers as yt-dlp command-line arguments, without the URL."""
    # Titles are cut off (in bytes) so long ones don't exceed Windows' path limit.
    if opts["playlist"]:
        template = (
            "%(playlist_title,title).80B/"
            "%(playlist_index|1)03d - %(title).100B [%(id)s]"
        )
    else:
        template = "%(title).150B [%(id)s]"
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
        args += ["--embed-subs", "--sub-langs", lang]
        if automatic:
            args.append("--write-auto-subs")
            if lang.endswith(".*"):
                args.append("--write-subs")
        if fmt == "webm":
            args += ["--sub-format", "vtt/best"]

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


def download(url, opts, browser):
    """Return (succeeded, finished files, error messages)."""
    files, errors = [], []
    try:
        opts["folder"].mkdir(parents=True, exist_ok=True)
        args = ["--ignore-config", *build_args(opts, browser)]
        params = yt_dlp.parse_options(args).ydl_opts
        # Keep going if one playlist entry is private, removed, etc.
        params["ignoreerrors"] = "only_download" if opts["playlist"] else False
        with Downloader(params) as ydl:
            errors = ydl.errors
            ydl.add_post_hook(files.append)
            succeeded = ydl.download([url]) == 0
    except yt_dlp.utils.DownloadError:
        succeeded = False  # yt-dlp has already printed the reason
    except Exception as error:  # e.g. unwritable folder, unreadable cookies
        print(f"ERROR: {error}")
        errors.append(str(error))
        succeeded = False
    return succeeded, files, errors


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


def explain(errors):
    explanation, fix = diagnose(errors)
    print(f"\nWhat went wrong: {explanation}\n")
    return fix


def ask_browser():
    print(
        "yt-dlp can use the sign-in from your browser. It reads that browser's cookies\n"
        "on this computer and sends the site's own cookies back to that site."
    )
    choices = [Choice(b.title(), b) for b in BROWSERS if b != "safari" or sys.platform == "darwin"]
    return select("Which browser are you signed in with?", choices + [Choice("Go back", "")]) or None


def update_ytdlp():
    command = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"]
    if sys.prefix == sys.base_prefix and sys.platform != "win32":
        command[4:4] = ["--user", "--break-system-packages"]
    if subprocess.run(command).returncode:
        print("\nThe update failed, see above.\n")
        return
    print("\nUpdated. Start ytdlptui again to use the new version.")
    sys.exit(0)


def outdated_warning():
    """yt-dlp versions are release dates, and old ones stop working."""
    try:
        year, month, day = map(int, yt_dlp.version.__version__.split(".")[:3])
        age = (date.today() - date(year, month, day)).days
    except ValueError:
        return None
    if age > 90:
        return f"yt-dlp is {age} days old. If downloads fail, type ? and choose update."
    return None


# --- Screens -----------------------------------------------------------------


def help_menu(settings):
    print(HELP)
    how = select(
        "Anything else?",
        [
            Choice("Back", "back"),
            Choice("Update yt-dlp", "update"),
            Choice("Forget my remembered choices", "forget"),
        ],
    )
    if how == "update":
        update_ytdlp()
    elif how == "forget":
        settings.clear()
        SETTINGS_FILE.unlink(missing_ok=True)
        print("Forgotten.")


def summary(info, opts):
    what = describe(info)
    if opts["playlist"]:
        count = len(opts["items"].split(",")) if opts["items"] else len(info.get("entries") or [])
        what = f"{info.get('title') or 'Playlist'}  ({count} items)"
    quality = opts["quality"]
    if quality is None:
        quality = ""
    elif opts["kind"] == "video":
        quality = "best resolution" if quality == "best" else f"up to {quality}p"
    else:
        quality = "best quality" if quality == "0" else f"{quality} kbps"

    lines = [
        ("What", what),
        ("As", ", ".join(filter(None, [f"{opts['format']} {opts['kind']}", quality]))),
    ]
    if opts["subtitles"]:
        lines.append(("Subtitles", opts["subtitles"][0]))
    if opts["clip"]:
        start, end = opts["clip"]
        lines.append(("Part", f"{clock(start) or '0:00'} to {clock(end) or 'the end'}"))
    names = {"cover": "cover art", "sponsors": "remove sponsors"}
    extras = [text for key, text in names.items() if key in opts["extras"]]
    if extras:
        lines.append(("Extras", ", ".join(extras)))
    lines.append(("Save to", str(opts["folder"])))
    print()
    for label, value in lines:
        print(f"  {label:<10}{value}")
    print()


def run_download(url, info, opts):
    """Download, offering fixes until it works or the user gives up."""
    browser = None
    while True:
        succeeded, files, errors = download(url, opts, browser)
        if files:
            print(f"\nSaved {len(files)} file{'s' * (len(files) != 1)}:")
            for name in files:
                print(f"  {name}")
        if succeeded:
            print("\nDone.\n")
            break
        fix = explain(errors)
        choices = [Choice("Try again", "retry")]
        if fix == "cookies":
            choices.insert(0, Choice("Use my browser's sign-in and try again", "cookies"))
        if fix == "update":
            choices.append(Choice("Update yt-dlp", "update"))
        choices.append(Choice("Give up", "stop"))
        how = select("What now?", choices)
        if how == "stop":
            break
        if how == "update":
            update_ytdlp()
        if how == "cookies":
            browser = ask_browser() or browser

    if not files and not succeeded:
        return
    how = select(
        "Next",
        [
            Choice("Download something else", "again"),
            Choice("Open the folder", "open"),
            Choice("Quit", "quit"),
        ],
    )
    if how == "open":
        # For playlists, open the playlist's own subfolder.
        open_folder(Path(files[-1]).parent if files else opts["folder"])
    elif how == "quit":
        sys.exit(0)


def handle(url, settings):
    """Everything from a URL to a finished download."""
    one_video = False
    if is_video_in_playlist(url):
        one_video = select(
            "This link is a video inside a playlist. Download",
            [Choice("Just this video", True), Choice("The playlist", False)],
        )

    print("Looking it up...")
    browser = None
    while True:
        info, errors = fetch_info(url, one_video, browser)
        if info:
            break
        print("\n".join(errors))
        if explain(errors) != "cookies":
            return
        browser = ask_browser()
        if not browser:
            return

    if info.get("_type") == "playlist":
        info["entries"] = list(info.get("entries") or [])
        if not info["entries"]:
            print("That playlist is empty.")
            return
        print(f"\nPlaylist: {info.get('title') or url}  ({len(info['entries'])} items)\n")
    else:
        print(f"\nFound: {describe(info)}\n")
        if info.get("is_live"):
            print("This is live right now. The download runs until the stream ends.\n")

    while True:
        opts = ask_options(info, settings)
        remember(settings, opts)
        summary(info, opts)
        while True:
            how = select(
                "Ready?",
                [
                    Choice("Start download", "start"),
                    Choice("Change the settings", "change"),
                    Choice("Show the yt-dlp command for this", "command"),
                    Choice("Cancel", "cancel"),
                ],
            )
            if how != "command":
                break
            print(f"\n{command_line(url, build_args(opts, browser))}\n")
        if how == "cancel":
            return
        if how == "start":
            break

    run_download(url, info, opts)


def ask_target(seen):
    """Ask for a link or search words. Offers a new link from the clipboard."""
    link = clipboard_link()
    if link in seen:
        link = ""
    if link:
        print("Found a link on your clipboard: press Enter to use it, or Ctrl-U to clear.")
    text = ask(
        questionary.text("Paste a link or type to search (? = help, empty = quit)", default=link)
    ).strip()
    if link:
        seen.add(link)
    return text


def main():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        hint = "winget install Gyan.FFmpeg" if sys.platform == "win32" else "brew install ffmpeg"
        sys.exit(f"ffmpeg is required for conversion. Install it (e.g. {hint}) and reopen the terminal.")

    print("\nytdlptui: download video and audio. Type ? for help.\n")
    if not shutil.which("deno"):
        print("Deno is not installed, so some YouTube downloads may fail. See the README.\n")
    warning = outdated_warning()
    if warning:
        print(f"{warning}\n")

    settings = load_settings()
    seen = set()
    text = " ".join(sys.argv[1:]).strip()
    while True:
        try:
            if not text:
                text = ask_target(seen)
                if not text:
                    break
        except (Cancelled, KeyboardInterrupt):
            break

        try:
            if text == "?":
                help_menu(settings)
            else:
                url = as_url(text) or search(text)
                if url:
                    handle(url, settings)
        except (Cancelled, KeyboardInterrupt, yt_dlp.utils.DownloadCancelled):
            print("\nCancelled. Back to the start.\n")
        text = ""
    print("\nBye.")


if __name__ == "__main__":
    main()
