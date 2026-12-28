"""Guessing how big a download gets, and whether there is room for it."""

import os
import shutil

from . import media
from .config import TEMP_DIR

# Typical megabits per second, for when the site doesn't tell sizes.
VIDEO_RATES = {2160: 14, 1440: 7, 1080: 3, 720: 1.6, 480: 0.8}
BEST_RATE = VIDEO_RATES[1080]  # Few videos go higher.
AUDIO_KBPS = {"mp3": 245, "m4a": 130, "opus": 130, "flac": 900, "wav": 1411}


def human(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{max(1, size / 1e6):.0f} MB"


# --- How big -----------------------------------------------------------------


def expected_size(info, options):
    """Rough number of bytes for one video, or None if there's nothing to go by."""
    duration = info.get("duration")
    if options.kind == "audio":
        kbps = int(options.quality or 0) or AUDIO_KBPS[options.format]
        size = duration and duration * kbps * 1000 / 8
    else:
        size = _video_size(info, options.quality)
    if size and options.clip and duration:
        start, end = options.clip
        size *= ((end or duration) - start) / duration
    if size and "chapters" in options.extras:
        size *= 2  # The whole video and its chapters.
    return size or None


def _video_size(info, quality):
    heights = media.available_heights(info)
    if heights:
        fitting = [h for h in heights if quality == "best" or h <= int(quality)]
        size = media.download_size(info, fitting[0] if fitting else heights[-1])
        if size:
            return size
    rate = BEST_RATE if quality == "best" else VIDEO_RATES[int(quality)]
    return (info.get("duration") or 0) * rate * 1e6 / 8


# --- Whether it fits ---------------------------------------------------------


class Disk:
    """The disk a folder is on. The folder itself may not exist yet."""

    def __init__(self, folder):
        folder = folder.absolute()
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        try:
            self.free = shutil.disk_usage(folder).free
            self.id = os.stat(folder).st_dev
        except OSError:
            self.free = self.id = None  # Unknown.


class Room:
    """The free space for a download, looked up once."""

    def __init__(self, folder):
        self.target, self.temp = Disk(folder), Disk(TEMP_DIR)

    def problem(self, sizes):
        """Why videos of these sizes won't fit, or an empty string."""
        if not sizes:
            return ""
        total, biggest = sum(sizes), max(sizes)
        # Picture and sound are joined into a new file before the parts go away.
        if self.target.id == self.temp.id:
            checks = [(self.target, total + biggest, "there")]
        else:
            checks = [(self.target, total, "there"),
                      (self.temp, 2 * biggest, "for temporary files")]
        for disk, needed, where in checks:
            if disk.free is not None and needed > disk.free:
                return (f"This may not fit: it needs about {human(needed)}, "
                        f"and {human(disk.free)} is free {where}.")
        return ""
