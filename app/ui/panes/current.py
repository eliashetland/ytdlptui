"""Pane 3: the download that is running now."""

from .. import draw
from .base import Pane


class CurrentPane(Pane):
    title = "[3] Downloading"
    hints = (("x", "cancel"),)

    def wanted_height(self, room):
        """Rows needed, out of the room in this column."""
        job = self.app.queue.running()
        if job and job.playlist:  # A line per video.
            return max(8, min(len(job.playlist.titles) + 6, room * 2 // 3))
        return 6

    def key(self, key):
        job = self.app.queue.running()
        if key == "x" and job:
            self.app.confirm("Cancel this download?", "Yes, cancel it",
                             self.app.queue.cancel, job.title)

    # --- Drawing -------------------------------------------------------------

    def draw(self):
        self.draw_frame()
        job = self.app.queue.running()
        if not job:
            self.draw_empty("Nothing is downloading")
            return
        self.put(0, job.title, "bold")
        if job.playlist:
            self.draw_playlist(job)
        else:
            self.draw_bar(job.percent, done=bool(job.files))
            self.put(2, job.detail, "yellow")

    def draw_bar(self, percent, done):
        draw.progress_bar(self.app.win, self.y + 2, self.x + 2, self.inner_width,
                          percent, done, self.app.frame)

    def draw_playlist(self, job):
        """A bar for the whole playlist, then a smaller one for each video."""
        playlist = job.playlist
        done, failed = playlist.states.count("done"), playlist.states.count("failed")
        total = len(playlist.titles)
        self.draw_bar(playlist.overall, done=done == total)
        summary = f"{done} of {total} done" + (f", {failed} failed" if failed else "")
        self.put(2, f"{summary} · {job.detail}", "yellow")

        lines = [
            self.video_line(number, title, state, percent)
            for number, (title, state, percent) in enumerate(
                zip(playlist.titles, playlist.states, playlist.percents), 1)
        ]
        # Scrolls by itself to keep the current video in view.
        draw.rows(self.app.win, self.y + 4, self.x + 2, self.h - 5, self.inner_width,
                  lines, playlist.current or 0)

    def video_line(self, number, title, state, percent):
        size = max(8, self.inner_width // 4)
        filled = int(percent / 100 * size)
        failed = state == "failed"
        label = {"done": "done", "failed": "fail", "waiting": ""}.get(
            state, f"{min(int(percent), 99):3d}%")
        # These bars are a bit lower than the big one, so rows don't run together.
        return [
            (draw.pad(f"{number:>3}. {title}", self.inner_width - size - 8) + " ",
             "bold" if state == "active" else "normal"),
            ("▆" * filled, "failed" if failed else "fill"),
            ("▆" * (size - filled), "failed" if failed else "track"),
            (f" {label}", "red" if failed else "green"),
        ]
