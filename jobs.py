"""The download queue: runs one yt-dlp process at a time in the background."""

import itertools
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

import engine

FINISHED = ("done", "failed", "cancelled")
FINISH_ORDER = itertools.count(1)  # So the newest can be listed first.


def free_name(path):
    """path, or "name (2).ext" and so on if something is already called that."""
    number, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


class Job:
    def __init__(self, title, command, folder=None, url=None, opts=None,
                 browser=None, clip_length=None, items=(), staging=None):
        self.title = title
        self.command = command
        self.folder = folder
        self.url = url
        self.opts = opts
        self.browser = browser
        self.clip_length = clip_length
        self.items = list(items)  # Video titles, for playlists only.
        self.staging = staging  # Temporary folder the download is built in.
        self.reset()

    def reset(self):
        self.status = "queued"  # queued, running, or one of FINISHED
        self.finished_at = 0
        self.on_ready = None  # Told about each finished playlist video.
        self.percent = None
        self.detail = ""
        self.log = deque(maxlen=500)
        self.errors = []
        self.files = []
        self.chapter_files = []
        self.cancel_requested = False
        self.reported = False  # Whether the screen has announced the result.
        # For playlists: waiting, active, done or failed, per video.
        self.states = ["waiting"] * len(self.items)
        self.percents = [0.0] * len(self.items)
        self.current = None
        self.item_error = False
        self.item_errors = {}  # Error lines per playlist video.
        self.overall = 0.0

    def start_item(self, index):
        self.close_item()
        if 0 <= index < len(self.items):
            self.current, self.item_error = index, False
            self.states[index] = "active"
            self.percent = None

    def close_item(self):
        """The current video is over, one way or the other."""
        i = self.current
        if i is None or self.states[i] != "active":
            return
        self.states[i] = "failed" if self.item_error else "done"
        if not self.item_error:
            self.percents[i] = 100.0
        self.update_overall()

    def update_overall(self):
        if not self.items:
            return
        total = sum(
            100.0 if state in ("done", "failed") else percent
            for state, percent in zip(self.states, self.percents)
        )
        # Picture and sound download separately; don't let the big bar go back.
        self.overall = max(self.overall, total / len(self.items))

    def relocate(self, name):
        """Move one finished file out of staging. Returns where it ended up."""
        source = Path(name).resolve()
        if not self.staging or self.staging not in source.parents or not source.is_file():
            return name
        target = self.folder / source.relative_to(self.staging)
        target.parent.mkdir(parents=True, exist_ok=True)
        target = free_name(target)
        try:
            source.replace(target)
        except OSError:
            # Another disk: copy under a hidden name, so only whole files show up.
            partial = target.with_name(f".{target.name}.moving")
            try:
                shutil.copy2(source, partial)
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
            source.unlink()
        return str(target)

    def deliver(self, name):
        """A video is completely ready: move it (and its chapters) out now."""
        try:
            path = self.relocate(name)
            self.files.append(path)
            earlier = [n for n in self.chapter_files if self.staging
                       and self.staging in Path(n).resolve().parents]
            chapters = [self.relocate(n) for n in earlier]
            self.chapter_files = [n for n in self.chapter_files if n not in earlier]
            self.chapter_files += chapters
            if self.items and self.on_ready:
                title = (self.items[self.current]
                         if self.current is not None else Path(path).stem)
                self.on_ready(self, title, [path, *chapters])
        except OSError as error:  # Tried again when the job ends.
            self.log.append(f"Could not move yet: {error}")
            if name not in self.files:
                self.files.append(name)

    def move_into_place(self, succeeded):
        """Move finished files out of staging, renaming instead of overwriting.

        After a success everything in staging is finished. Otherwise only the
        files yt-dlp reported are, and the rest are partial downloads.
        """
        if not self.staging or not self.staging.exists():
            return
        reported = [Path(n).resolve() for n in [*self.files, *self.chapter_files]]
        found = [
            p for p in self.staging.rglob("*")
            if p.is_file() and p.name not in (".done", engine.KEEP_MARK) and not re.search(r"\.(part|ytdl|temp)\b", p.name)
        ] if succeeded else []
        moved = {}
        for source in dict.fromkeys([*reported, *found]):
            target = self.relocate(source)
            if target != source:
                moved[source] = str(target)
        # Files that were delivered earlier keep their paths.
        self.files = [moved.get(Path(n).resolve(), n) for n in self.files]
        # Running sponsor removal again on a half-processed file would cut twice.
        if succeeded or (self.opts and "sponsors" in self.opts["extras"]):
            shutil.rmtree(self.staging, ignore_errors=True)

    def read_line(self, line):
        """Take in one line of output."""
        if line.startswith("PROGRESS|"):
            fields = [f.strip() for f in line.split("|")[1:]]
            if len(fields) < 6:
                return
            percent, speed, eta, vcodec, number, total = fields[:6]
            match = re.match(r"[\d.]+", percent)
            self.percent = float(match[0]) if match else None
            parts = ["audio" if vcodec == "none" else "video"]
            if total.isdigit() and int(total) > 1:
                parts.append(f"item {number} of {total}")
            if speed not in ("NA", ""):
                parts.append(speed)
            if eta not in ("NA", "Unknown", ""):
                parts.append(f"ETA {eta}")
            self.detail = " · ".join(parts)
            if self.current is not None and self.percent is not None:
                self.percents[self.current] = self.percent
                self.update_overall()
        elif line.startswith("SAVED|"):
            self.deliver(line[6:])
            self.close_item()
        elif line.startswith("[SplitChapters] Chapter ") and "; Destination: " in line:
            self.chapter_files.append(line.split("; Destination: ", 1)[1])
            self.log.append(line)
        elif line.startswith(("frame=", "size=")):
            # ffmpeg, which downloads the parts of a clip.
            match = re.search(r"time=(\d+):(\d+):(\d+)", line)
            if match and self.clip_length:
                hours, minutes, seconds = map(int, match.groups())
                done = hours * 3600 + minutes * 60 + seconds
                self.percent = min(100.0, done * 100 / self.clip_length)
            self.detail = "cutting out the part"
        elif line.strip():
            self.log.append(line)
            item = re.match(r"\[download\] Downloading item (\d+) of", line)
            if item:
                self.start_item(int(item[1]) - 1)
            elif line.startswith(("ERROR", "Error:")):
                self.errors.append(line)
                self.item_error = True
                if self.current is not None:
                    self.item_errors.setdefault(self.current, []).append(line)
            elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoConvertor]")):
                self.detail = "converting"
            elif line.startswith(("[Metadata]", "[EmbedSubtitle]", "[EmbedThumbnail]")):
                self.detail = "finishing"


class Queue:
    def __init__(self):
        self.jobs = []
        self.process = None
        self.closing = False
        self.staging_used = set()  # Deleted when the app closes.
        self.changed = threading.Condition(threading.RLock())
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    # --- Looking -------------------------------------------------------------

    def running(self):
        with self.changed:
            return next((j for j in self.jobs if j.status == "running"), None)

    def waiting(self):
        with self.changed:
            return [j for j in self.jobs if j.status == "queued"]

    def finished(self):
        """Newest first."""
        with self.changed:
            done = [j for j in self.jobs if j.status in FINISHED]
            return sorted(done, key=lambda j: j.finished_at, reverse=True)

    # --- Changing ------------------------------------------------------------

    def add(self, job):
        with self.changed:
            self.jobs.append(job)
            self.changed.notify_all()

    def remove(self, job):
        with self.changed:
            if job in self.jobs and job.status != "running":
                self.jobs.remove(job)

    def move(self, job, step):
        """Move a waiting job earlier (-1) or later (1)."""
        with self.changed:
            waiting = self.waiting()
            if job not in waiting:
                return
            other = waiting.index(job) + step
            if 0 <= other < len(waiting):
                a, b = self.jobs.index(job), self.jobs.index(waiting[other])
                self.jobs[a], self.jobs[b] = self.jobs[b], self.jobs[a]

    def retry(self, job):
        with self.changed:
            if job in self.jobs and job.status in FINISHED:
                self.jobs.remove(job)
                job.reset()
                self.add(job)

    def clear_finished(self):
        with self.changed:
            self.jobs = [j for j in self.jobs if j.status not in FINISHED]

    def cancel(self):
        with self.changed:
            job = self.running()
            if job:
                job.cancel_requested = True
                self._kill()

    def shutdown(self):
        with self.changed:
            self.closing = True
            self.cancel()
            self.changed.notify_all()
        self.worker.join(timeout=5)
        for staging in self.staging_used:
            shutil.rmtree(staging, ignore_errors=True)

    # --- Running -------------------------------------------------------------

    def _video_ready(self, playlist, title, files):
        """List one video of a running playlist under finished, right away."""
        video = Job(title, None, folder=playlist.folder, opts=playlist.opts)
        video.status, video.files = "done", files
        video.finished_at = next(FINISH_ORDER)
        self.add(video)

    def _kill(self):
        process = self.process
        if not process or process.poll() is not None:
            return
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True
                )
            else:
                os.killpg(process.pid, signal.SIGTERM)  # Takes ffmpeg with it.
        except OSError:
            pass

    def _work(self):
        while True:
            with self.changed:
                while not self.closing and not self.waiting():
                    self.changed.wait()
                if self.closing:
                    return
                job = self.waiting()[0]
                job.status = "running"
                job.detail = "starting"
                job.on_ready = self._video_ready
            try:
                code = self._run(job)
            except Exception as error:  # One broken job must not stop the queue.
                job.errors.append(f"ERROR: {error}")
                job.log.append(f"ERROR: {error}")
                code = 1
            try:
                job.move_into_place(code == 0 and not job.cancel_requested)
            except OSError as error:  # The files stay in the staging folder.
                job.errors.append(f"ERROR: {error}")
                job.log.append(f"ERROR: {error} (files are in {job.staging})")
                code = 1
                # Finished files are stuck in there, so don't delete it.
                self.staging_used.discard(job.staging)
                try:
                    (job.staging / engine.KEEP_MARK).touch()
                except OSError:
                    pass
            with self.changed:
                self.process = None
                if job.cancel_requested:
                    job.status = "cancelled"
                else:
                    job.close_item()
                    job.status = "done" if code == 0 else "failed"
                job.finished_at = next(FINISH_ORDER)

    def _run(self, job):
        if job.folder:
            job.folder.mkdir(parents=True, exist_ok=True)
        if job.staging:
            job.staging.mkdir(parents=True, exist_ok=True)
            self.staging_used.add(job.staging)
            os.utime(job.staging)  # Restart its day, in case the app is killed.
        group = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            if sys.platform == "win32"
            else {"start_new_session": True}
        )
        with self.changed:
            if job.cancel_requested:
                return 1
            self.process = subprocess.Popen(
                job.command,
                stdin=subprocess.DEVNULL,  # ffmpeg must not read our key presses.
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                **group,
            )
        buffer = b""
        while chunk := os.read(self.process.stdout.fileno(), 4096):
            # ffmpeg redraws its progress with \r, so split on that too.
            *lines, buffer = re.split(rb"[\r\n]+", buffer + chunk)
            for line in lines:
                job.read_line(line.decode("utf-8", "replace"))
        if buffer:
            job.read_line(buffer.decode("utf-8", "replace"))
        self.process.stdout.close()
        return self.process.wait()
