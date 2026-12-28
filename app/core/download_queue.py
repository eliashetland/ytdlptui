"""The download queue: runs one job at a time in the background."""

import itertools
import os
import re
import signal
import subprocess
import threading

from .job import FINISHED, Job
from .system import WINDOWS


class DownloadQueue:
    def __init__(self):
        self.jobs = []
        self.process = None
        self.closing = False
        self.stagings = {}  # By path. Deleted when the app closes.
        self.finish_order = itertools.count(1)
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
        """Stop the running job."""
        with self.changed:
            job = self.running()
            if job:
                job.cancel_requested = True
                self._kill()

    def shutdown(self):
        """Stop everything and delete half-finished files."""
        with self.changed:
            self.closing = True
            self.cancel()
            self.changed.notify_all()
        self.worker.join(timeout=5)
        for staging in self.stagings.values():
            staging.delete()

    # --- Running -------------------------------------------------------------

    def _work(self):
        while job := self._next_job():
            try:
                succeeded = self._run(job) == 0
            except Exception as error:  # One broken job must not stop the queue.
                job.add_error(f"ERROR: {error}")
                succeeded = False
            self._finish(job, succeeded)

    def _next_job(self):
        """Wait for a job and mark it as running. None when closing."""
        with self.changed:
            self.changed.wait_for(lambda: self.closing or self.waiting())
            if self.closing:
                return None
            job = self.waiting()[0]
            job.status, job.detail = "running", "starting"
            job.on_ready = self._add_ready_video
            return job

    def _run(self, job):
        """Run the job's command and feed it the output. Returns the exit code."""
        if job.staging:
            self.stagings[job.staging.path] = job.staging
            job.staging.prepare()
        with self.changed:
            if job.cancel_requested:
                return 1
            process = self.process = self._start(job.command)
        with process.stdout:
            buffer = b""
            while chunk := os.read(process.stdout.fileno(), 4096):
                # ffmpeg redraws its progress with \r, so split on that too.
                *lines, buffer = re.split(rb"[\r\n]+", buffer + chunk)
                for line in lines:
                    job.read_line(line.decode("utf-8", "replace"))
            job.read_line(buffer.decode("utf-8", "replace"))
        return process.wait()

    def _finish(self, job, succeeded):
        try:
            job.collect_files(succeeded and not job.cancel_requested)
        except OSError as error:
            job.add_error(f"ERROR: {error}")
            job.log.append(f"The files are in {job.staging.path}")
            succeeded = False
            job.staging.keep()
            self.stagings.pop(job.staging.path, None)
        with self.changed:
            self.process = None
            if job.cancel_requested:
                job.status = "cancelled"
            else:
                if job.playlist:
                    job.playlist.finish_current()
                job.status = "done" if succeeded else "failed"
            job.finished_at = next(self.finish_order)

    def _add_ready_video(self, job):
        """List one video of a running playlist under finished, right away."""
        job.finished_at = next(self.finish_order)
        self.add(job)

    # --- Processes -----------------------------------------------------------

    @staticmethod
    def _start(command):
        # A group of its own, so that stopping it takes ffmpeg along.
        group = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            if WINDOWS
            else {"start_new_session": True}
        )
        return subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,  # ffmpeg must not read our key presses.
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
            **group,
        )

    def _kill(self):
        process = self.process
        if not process or process.poll() is not None:
            return
        try:
            if WINDOWS:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                               capture_output=True)
            else:
                os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            pass
