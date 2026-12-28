"""One entry in the queue, and following its progress from yt-dlp's output."""

import re
from collections import deque
from pathlib import Path

from . import command
from .staging import Staging

FINISHED = ("done", "failed", "cancelled")


class PlaylistProgress:
    """How far each video of a playlist has come."""

    def __init__(self, titles):
        self.titles = titles
        self.states = ["waiting"] * len(titles)  # waiting, active, done or failed
        self.percents = [0.0] * len(titles)
        self.errors = {}  # Error lines, by position in the playlist.
        self.current = None
        self.overall = 0.0

    @property
    def current_title(self):
        return None if self.current is None else self.titles[self.current]

    @property
    def done(self):
        return self.states.count("done")

    def summary(self):
        return f"{self.done} of {len(self.titles)} done"

    def start(self, index):
        self.finish_current()
        if 0 <= index < len(self.titles):
            self.current = index
            self.states[index] = "active"

    def update(self, percent):
        if self.current is not None and percent is not None:
            self.percents[self.current] = percent
            self._update_overall()

    def add_error(self, line):
        if self.current is not None:
            self.errors.setdefault(self.current, []).append(line)

    def finish_current(self):
        """The current video is over, one way or the other."""
        i = self.current
        if i is None or self.states[i] != "active":
            return
        if i in self.errors:
            self.states[i] = "failed"
        else:
            self.states[i], self.percents[i] = "done", 100.0
        self._update_overall()

    def _update_overall(self):
        total = sum(
            100.0 if state in ("done", "failed") else percent
            for state, percent in zip(self.states, self.percents)
        )
        # Picture and sound download separately; don't let the bar go back.
        self.overall = max(self.overall, total / len(self.titles))


class Job:
    def __init__(self, title, run, url=None, options=None, browser=None,
                 staging=None, playlist_titles=(), clip_length=None):
        self.title = title
        self.command = run  # None for a playlist video that is listed on its own.
        self.url = url
        self.options = options
        self.browser = browser
        self.staging = staging
        self.playlist_titles = list(playlist_titles)
        self.clip_length = clip_length
        self.reset()

    # --- Kinds of jobs -------------------------------------------------------

    @classmethod
    def from_draft(cls, draft, browser):
        options = draft.options()
        titles = draft.item_titles()
        staging = Staging(draft.url, options)
        return cls(
            f"{draft.title} ({len(titles)} items)" if titles else draft.title,
            command.download_command(draft.url, options, browser, staging.path),
            url=draft.url,
            options=options,
            browser=browser,
            staging=staging,
            playlist_titles=titles,
            clip_length=draft.clip_length(),
        )

    @classmethod
    def update_ytdlp(cls):
        return cls("Update yt-dlp", command.update_command())

    @classmethod
    def ready_video(cls, playlist_job, title, files):
        """A finished video of a playlist that is still downloading."""
        job = cls(title, None, options=playlist_job.options)
        job.status, job.files = "done", files
        return job

    # --- State ---------------------------------------------------------------

    def reset(self):
        self.status = "queued"  # queued, running, or one of FINISHED
        self.finished_at = 0  # Order of finishing, set by the queue.
        self.on_ready = None  # Called with each finished playlist video.
        self.cancel_requested = False
        self.reported = False  # Whether the screen has announced the result.
        self.percent = None
        self.detail = ""
        self.log = deque(maxlen=500)
        self.errors = []
        self.files = []
        self.chapter_files = []  # Reported, but still in staging.
        self.playlist = (
            PlaylistProgress(self.playlist_titles) if self.playlist_titles else None
        )

    @property
    def partly_done(self):
        """Whether this is a playlist that failed for only some of its videos."""
        return self.status == "failed" and bool(self.playlist) and self.playlist.done > 0

    def use_browser(self, browser):
        """Sign in with a browser's cookies from now on."""
        self.browser = browser
        self.command = command.download_command(
            self.url, self.options, browser, self.staging.path
        )

    def add_error(self, line):
        self.log.append(line)
        self.errors.append(line)

    # --- Finished files ------------------------------------------------------

    def result_path(self):
        """What to open when it's done: the file, or a playlist's folder."""
        if self.status != "done" and not self.partly_done:
            return None
        if self.playlist:
            return self.folder()
        return Path(self.files[0]) if self.files else None

    def folder(self):
        """Where the files are, or would have been."""
        return Path(self.files[-1]).parent if self.files else self.options.folder

    def _deliver(self, name):
        """A video is completely ready: move it and its chapters out now."""
        if not self.staging:
            self.files.append(name)
            return
        try:
            path = self.staging.move_out(name)
            self.files.append(path)
        except OSError as error:  # Tried again when the job ends.
            self.log.append(f"Could not move yet: {error}")
            self.files.append(name)
            return
        chapters = []
        try:
            while self.chapter_files:
                chapters.append(self.staging.move_out(self.chapter_files[0]))
                self.chapter_files.pop(0)
        except OSError as error:
            self.log.append(f"Could not move yet: {error}")
        if self.playlist and self.on_ready:
            title = self.playlist.current_title or Path(path).stem
            self.on_ready(Job.ready_video(self, title, [path, *chapters]))

    def collect_files(self, succeeded):
        """At the end: move out what is finished and tidy up.

        After a success everything in staging is finished. Otherwise only the
        files yt-dlp reported are, and the rest is kept for trying again.
        """
        if not self.staging or not self.staging.path.exists():
            return
        self.files = [self.staging.move_out(name) for name in self.files]
        for name in self.chapter_files:
            self.staging.move_out(name)
        self.chapter_files = []
        if succeeded:
            for path in self.staging.leftovers():
                self.staging.move_out(path)
        if succeeded:
            self.staging.delete()
        elif "sponsors" in self.options.extras:
            # Running sponsor removal again on a half-processed file would cut twice.
            self.staging.delete_unfinished()

    # --- Reading yt-dlp's output ---------------------------------------------

    def read_line(self, line):
        if line.startswith(command.PROGRESS_MARK):
            self._read_progress(line.removeprefix(command.PROGRESS_MARK))
        elif line.startswith(command.SAVED_MARK):
            self._deliver(line.removeprefix(command.SAVED_MARK))
            if self.playlist:
                self.playlist.finish_current()
        elif line.startswith(("frame=", "size=")):
            self._read_ffmpeg(line)
        elif line.strip():
            self._read_message(line)

    def _read_progress(self, text):
        fields = [field.strip() for field in text.split("|")]
        if len(fields) < len(command.PROGRESS_FIELDS):
            return
        percent, speed, eta, vcodec, number, total = fields[:6]
        match = re.match(r"[\d.]+", percent)
        self.percent = float(match[0]) if match else None
        if self.playlist:
            self.playlist.update(self.percent)

        parts = ["audio" if vcodec == "none" else "video"]
        if total.isdigit() and int(total) > 1:
            parts.append(f"item {number} of {total}")
        if speed not in ("NA", ""):
            parts.append(speed)
        if eta not in ("NA", "Unknown", ""):
            parts.append(f"ETA {eta}")
        self.detail = " · ".join(parts)

    def _read_ffmpeg(self, line):
        """ffmpeg downloads the parts of a clip and has its own progress."""
        match = re.search(r"time=(\d+):(\d+):(\d+)", line)
        if match and self.clip_length:
            hours, minutes, seconds = map(int, match.groups())
            done = hours * 3600 + minutes * 60 + seconds
            self.percent = min(100.0, done * 100 / self.clip_length)
        self.detail = "cutting out the part"

    def _read_message(self, line):
        if line.startswith(("ERROR", "Error:")):
            self.add_error(line)
            if self.playlist:
                self.playlist.add_error(line)
            return
        self.log.append(line)
        item = re.match(r"\[download\] Downloading item (\d+) of", line)
        if item and self.playlist:
            self.playlist.start(int(item[1]) - 1)
            self.percent = None
        elif line.startswith("[SplitChapters] Chapter ") and "; Destination: " in line:
            self.chapter_files.append(line.split("; Destination: ", 1)[1])
        elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoConvertor]")):
            self.detail = "converting"
        elif line.startswith(("[Metadata]", "[EmbedSubtitle]", "[EmbedThumbnail]")):
            self.detail = "finishing"
