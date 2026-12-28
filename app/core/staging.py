"""Temporary folders: downloads are built there and moved out when complete."""

import hashlib
import os
import re
import shutil
import time
from pathlib import Path

from .config import TEMP_DIR

KEEP_MARK = ".keep"  # Marks a folder with finished files that couldn't be moved.
LIFETIME = 24 * 60 * 60  # Only matters if the app was killed.


def free_name(path):
    """path, or "name (2).ext" and so on if something is already called that."""
    number, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def remove_old():
    """Delete what a killed app left behind, once it's a day old."""
    if not TEMP_DIR.is_dir():
        return
    for path in TEMP_DIR.iterdir():
        try:
            if (path.is_dir() and not (path / KEEP_MARK).exists()
                    and time.time() - path.stat().st_mtime > LIFETIME):
                shutil.rmtree(path)
        except OSError:
            pass


class Staging:
    """The temporary folder of one download.

    The same download with the same options gets the same folder, so yt-dlp can
    continue what an earlier attempt left there.
    """

    def __init__(self, url, options):
        key = repr((url, options.playlist, options.items, options.kind, options.format,
                    options.quality, options.subtitles, sorted(options.extras),
                    options.clip, str(options.folder)))
        self.path = TEMP_DIR / f"download-{hashlib.sha1(key.encode()).hexdigest()[:10]}"
        self.destination = options.folder

    def prepare(self):
        self.destination.mkdir(parents=True, exist_ok=True)
        self.path.mkdir(parents=True, exist_ok=True)
        os.utime(self.path)  # Restart its day, in case the app is killed.

    def move_out(self, name):
        """Move a finished file to its destination and return the new path.

        Renames instead of overwriting. A file that isn't in here stays put.
        """
        source = Path(name).resolve()
        if self.path not in source.parents or not source.is_file():
            return str(name)
        target = self.destination / source.relative_to(self.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target = free_name(target)
        try:
            source.replace(target)
        except OSError:
            self._copy_to_other_disk(source, target)
        return str(target)

    @staticmethod
    def _copy_to_other_disk(source, target):
        # Copy under a hidden name first, so only whole files show up.
        partial = target.with_name(f".{target.name}.moving")
        try:
            shutil.copy2(source, partial)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        source.unlink()

    def leftovers(self):
        """Files in here that aren't partial downloads or our own notes."""
        return [
            path for path in self.path.rglob("*")
            if path.is_file()
            and path.name not in (".done", KEEP_MARK)
            and not re.search(r"\.(part|ytdl|temp)\b", path.name)
        ]

    def keep(self):
        """Protect the folder, because finished files are stuck in it."""
        try:
            (self.path / KEEP_MARK).touch()
        except OSError:
            pass

    def delete_unfinished(self):
        """Delete everything except the list of what was delivered already."""
        for path in self.path.iterdir():
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            elif path.name != ".done":
                path.unlink(missing_ok=True)

    def delete(self):
        shutil.rmtree(self.path, ignore_errors=True)
