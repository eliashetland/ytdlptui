"""The download being set up, and the options that come out of it."""

from dataclasses import dataclass
from pathlib import Path

from . import media, space
from .config import DOWNLOADS_DIR, LOSSLESS, NO_COVER_ART, RESOLUTIONS
from .timecode import clock

# Extras that are simply on or off.
TOGGLES = ("cover", "chapters", "sponsors", "archive")


@dataclass(frozen=True)
class Options:
    """Everything that decides how something is downloaded."""

    playlist: bool
    items: tuple  # Playlist numbers to download; empty means all of them.
    kind: str  # "video" or "audio"
    format: str
    quality: str | None  # Height, kbps, "best" or "0"; None if there's no choice.
    subtitles: tuple | None  # (language, is_automatic)
    extras: frozenset  # Some of TOGGLES.
    clip: tuple | None  # (start, end) in seconds; end is None for "to the end".
    folder: Path


class Draft:
    """What is known about the next download so far.

    Remembered settings fill in whatever hasn't been chosen, adjusted to what
    the video offers.
    """

    def __init__(self, settings):
        self.settings = settings
        self.load(None, None)

    def load(self, url, info):
        """Start on the thing a link points to."""
        self.url, self.info = url, info
        self.items = ()
        self.clip = None
        self.resolution = None  # Once picked, for this download only.

    # --- What it is ----------------------------------------------------------

    @property
    def is_playlist(self):
        return bool(self.info) and self.info.get("_type") == "playlist"

    @property
    def video(self):
        """Details of the single video, or None for playlists and nothing."""
        return None if self.is_playlist else self.info

    @property
    def title(self):
        return self.info.get("title") or self.url

    def chosen_items(self):
        """(number, details) of the playlist videos that will be downloaded."""
        if not self.is_playlist:
            return []
        entries = self.info["entries"]
        numbers = self.items or range(1, len(entries) + 1)
        return [(n, entries[n - 1] or {}) for n in numbers]

    def item_titles(self):
        return [entry.get("title") or f"Video {n}" for n, entry in self.chosen_items()]

    def expected_sizes(self):
        """Rough bytes for each video. None where there's nothing to go by."""
        options = self.options()
        videos = [entry for _, entry in self.chosen_items()] or [self.info]
        return [space.expected_size(video, options) for video in videos]

    def clip_length(self):
        """Seconds in the chosen part, or None if unknown or not a part."""
        if not self.clip:
            return None
        start, end = self.clip
        end = end or self.info.get("duration")
        return end - start if end else None

    def clip_text(self):
        if not self.clip:
            return "off"
        start, end = self.clip
        return f"{clock(start) or '0:00'} to {clock(end) or 'the end'}"

    # --- Choices, with their defaults ----------------------------------------

    @property
    def kind(self):
        return self.settings.get("kind", "video")

    @property
    def format(self):
        default = "mp4" if self.kind == "video" else "mp3"
        return self.settings.get(f"{self.kind}_format", default)

    @property
    def folder(self):
        return Path(self.settings.get("folder") or DOWNLOADS_DIR)

    def available_heights(self):
        return media.available_heights(self.video) if self.video else []

    def offered_heights(self):
        """The standard resolutions worth offering for this video."""
        available = self.available_heights()
        return [h for h in RESOLUTIONS if not available or h <= available[0]]

    def default_resolution(self):
        """The remembered resolution, lowered if the video doesn't go that high."""
        wanted = self.settings.get("resolution", "1080")
        available, offered = self.available_heights(), self.offered_heights()
        if available and available[0] < min(RESOLUTIONS):
            return "best"
        if wanted != "best" and offered and int(wanted) > offered[0]:
            return str(offered[0])
        return wanted

    def subtitle_choices(self):
        choices = media.subtitle_choices(self.video)
        wanted = self.settings.get("subtitles")
        if self.video is None and wanted not in (None, "none", "en.*", "all"):
            choices.append((wanted, (wanted, True)))
        return choices

    @property
    def subtitles(self):
        wanted = self.settings.get("subtitles")
        return next((v for _, v in self.subtitle_choices() if v[0] == wanted), None)

    # --- Extras --------------------------------------------------------------

    def is_on(self, extra):
        return extra in self.settings.get("extras", [])

    def toggle(self, extra):
        self.settings.remember(extras=sorted(set(self.settings.get("extras", [])) ^ {extra}))

    def unavailable(self, extra):
        """Why an extra can't be used right now, or an empty string."""
        if extra == "subtitles" and self.kind == "audio":
            return "video only"
        if extra == "cover" and self.format in NO_COVER_ART:
            return f"not possible in {self.format}"
        if extra in ("chapters", "sponsors") and self.clip:
            return "not with a part"
        if extra == "chapters" and self.video and not self.video.get("chapters"):
            return "this video has none"
        if extra == "sponsors" and self.info:
            if "youtu" not in (self.info.get("extractor") or "").lower():
                return "YouTube only"
        if extra == "clip":
            if not self.video:
                return "pick one video first"
            if self.video.get("is_live"):
                return "not for live streams"
        return ""

    # --- Result --------------------------------------------------------------

    def options(self):
        if self.kind == "video":
            quality, subtitles = self.resolution or self.default_resolution(), self.subtitles
        else:
            lossless = self.format in LOSSLESS
            quality = None if lossless else self.settings.get("audio_quality", "0")
            subtitles = None
        return Options(
            playlist=self.is_playlist,
            items=self.items,
            kind=self.kind,
            format=self.format,
            quality=quality,
            subtitles=subtitles,
            extras=frozenset(
                extra for extra in TOGGLES if self.is_on(extra) and not self.unavailable(extra)
            ),
            clip=self.clip,
            folder=self.folder,
        )
