"""Finding out what a link points to, without downloading it."""

import hashlib
import json
import re
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlparse

from .config import PREVIEW_DIR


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


def fetch_info(url, one_video, browser):
    """Look up a link. Returns (info, errors); info is None if it failed."""
    info, errors = _ask_ytdlp(url, one_video, browser)
    if info and info.get("_type") == "playlist":
        _fill_in_titles(info, browser)
    return info, errors


def _ask_ytdlp(url, one_video, browser):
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
    lines = result.stderr.splitlines()
    errors = [line for line in lines if line.startswith("ERROR")]
    if not info:
        return None, errors or lines[-3:] or ["ERROR: Nothing found"]
    return info, errors


def _fill_in_titles(info, browser):
    """Some sites (NRK among them) list a playlist without any titles.

    Then each video has to be looked up to learn its name.
    """
    unnamed = [
        e for e in info.get("entries") or []
        # YouTube only leaves out the title of videos that are unavailable.
        if e and e.get("url") and not e.get("title") and e.get("ie_key") != "Youtube"
    ][:200]
    if not unnamed:
        return
    with ThreadPoolExecutor(max_workers=8) as pool:
        videos = list(pool.map(lambda e: _ask_ytdlp(e["url"], True, browser)[0], unnamed))
    for entry, video in zip(unnamed, videos):
        if video:
            entry.update({key: video.get(key) for key in ("title", "duration", "thumbnail")})

    # "Sesong 1" alone says little, so lead with the series.
    series = next((v["series"] for v in videos if v and v.get("series")), None)
    title = info.get("title") or ""
    if series and series.lower() not in title.lower():
        info["title"] = f"{series} - {title}" if title else series


def fetch_thumbnail(address):
    """Save a picture for previewing. Returns its path, or None."""
    if urlparse(address).scheme not in ("http", "https"):
        return None
    try:
        with urllib.request.urlopen(address, timeout=20) as response:
            data = response.read(8_000_000)
            kind = response.headers.get_content_subtype()
        suffix = kind if kind in ("png", "webp", "gif") else "jpg"
        name = hashlib.sha1(address.encode()).hexdigest()[:10]
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        path = PREVIEW_DIR / f"thumbnail-{name}.{suffix}"
        path.write_bytes(data)
    except (OSError, ValueError):
        return None
    return path
