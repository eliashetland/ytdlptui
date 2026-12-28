"""Reading what yt-dlp tells us about a video or playlist."""

from .timecode import clock


def title_of(entry):
    title = entry.get("title")
    if not title and entry.get("ie_key") == "Youtube":
        return "(private or unavailable video)"
    return title or entry.get("url") or "Untitled"


def channel_of(entry):
    return entry.get("channel") or entry.get("uploader") or ""


def describe(entry):
    """Length, title and channel on one line."""
    text = f"{clock(entry.get('duration'))}  {title_of(entry)}".strip()
    channel = channel_of(entry)
    return f"{text}  · {channel}" if channel else text


def thumbnail_url(entry):
    """The address of a video's picture, or None."""
    if entry.get("thumbnail"):
        return entry["thumbnail"]
    pictures = [t for t in entry.get("thumbnails") or [] if t.get("url")]
    return max(pictures, key=lambda t: t.get("width") or 0)["url"] if pictures else None


# --- Resolutions and sizes ---------------------------------------------------


def _resolution(fmt):
    """The shorter side of a video format, or None for sound."""
    if fmt.get("vcodec") == "none" or not fmt.get("height"):
        return None
    return min(fmt["height"], fmt.get("width") or fmt["height"])


def _size(fmt):
    return fmt.get("filesize") or fmt.get("filesize_approx") or 0


def available_heights(info):
    """Resolutions this video is offered in, highest first."""
    heights = {_resolution(f) for f in info.get("formats") or []}
    return sorted(heights - {None}, reverse=True)


def rough_size(info, height):
    """Approximate download size for a resolution, or an empty string."""
    formats = info.get("formats") or []
    video = max((_size(f) for f in formats if _resolution(f) == height), default=0)
    if not video:
        return ""
    audio = max(
        (_size(f) for f in formats
         if f.get("vcodec") == "none" and f.get("acodec") != "none"),
        default=0,
    )
    total = video + audio
    return f"about {total / 1e9:.1f} GB" if total >= 1e9 else f"about {total / 1e6:.0f} MB"


# --- Subtitles ---------------------------------------------------------------


def _language_name(tracks, language):
    return next((t["name"] for t in tracks if t.get("name")), language)


def subtitle_choices(info):
    """(label, (language, is_automatic)) pairs. info is None for unknown videos."""
    if info is None:
        return [
            ("English, where available", ("en.*", True)),
            ("All uploaded subtitles", ("all", False)),
        ]
    uploaded = {
        language: tracks
        for language, tracks in (info.get("subtitles") or {}).items()
        if language != "live_chat"
    }
    english_first = sorted(uploaded, key=lambda language: (language[:2] != "en", language))
    choices = [
        (f"{_language_name(uploaded[language], language)} [{language}]", (language, False))
        for language in english_first
    ]
    if choices:
        choices.insert(0, (f"All uploaded subtitles ({len(choices)})", ("all", False)))

    # YouTube offers machine translations into 100+ languages; keep it short.
    automatic = info.get("automatic_captions") or {}
    spoken = info.get("language")
    for language in dict.fromkeys([spoken and f"{spoken}-orig", spoken, "en"]):
        if language and language in automatic and language not in uploaded:
            name = _language_name(automatic[language], language)
            choices.append((f"{name} [{language}], auto-generated", (language, True)))
    return choices
