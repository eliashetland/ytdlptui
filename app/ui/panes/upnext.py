"""Pane 4: downloads waiting for their turn."""

from .base import ListPane


class UpNextPane(ListPane):
    hints = (("x", "remove"), ("J/K", "reorder"))

    def items(self):
        return self.app.queue.waiting()

    def key(self, key):
        job = self.selected()
        if not job:
            return
        if key in ("x", "delete"):
            self.app.queue.remove(job)
        elif key in ("J", "K"):
            self.app.queue.move(job, 1 if key == "J" else -1)
            self.move("down" if key == "J" else "up")
        else:
            self.move(key)

    def draw(self):
        jobs = self.items()
        self.draw_frame(f"[4] Up next ({len(jobs)})")
        if not jobs:
            self.draw_empty("Queue is empty")
            return
        self.cursor = min(self.cursor, len(jobs) - 1)
        self.draw_list([
            [(f"{number:>2}. ", "cyan"), (job.title, "normal"),
             (f"  [{job.options.format}]" if job.options else "", "dim")]
            for number, job in enumerate(jobs, 1)
        ])
