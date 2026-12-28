"""Pane 5: finished downloads, and what you can do with them."""

from pathlib import Path

from ...core import problems, system
from ..prompts import Menu, TextInput, Viewer
from .base import ListPane

MARKS = {
    "done": [("✓ ", "green"), ("done  ", "green")],
    "failed": [("✗ ", "red")],
    "cancelled": [("- ", "yellow")],
}


class FinishedPane(ListPane):
    hints = (("Enter", "options"), ("e", "error"), ("c", "clear"))

    def items(self):
        return self.app.queue.finished()

    # --- Input ---------------------------------------------------------------

    def key(self, key):
        job = self.selected()
        if key == "c":
            self.app.queue.clear_finished()
        elif not job:
            return
        elif key == "enter":
            self.show_menu(job)
        elif key == "e" and job.status == "failed":
            self.show_error(job)
        else:
            self.move(key)

    def clicked(self):
        self.show_menu(self.selected())

    # --- Options for a download ----------------------------------------------

    def show_menu(self, job):
        choices = []
        if job.status == "failed":
            choices.append(("See the error", lambda: self.show_error(job)))
        if job.files:
            choices.append(("Open a file..." if len(job.files) > 1 else "Open the file",
                            lambda: self.with_file(job, self.open_file)))
            choices.append(("Open with...", lambda: self.with_file(job, self.open_with)))
        if job.options:
            choices.append(("Open the folder", lambda: self.open_folder(job)))
        if job.log:
            choices.append(("Show the log", lambda: self.show_log(job)))
        if job.status != "done":
            choices.append(("Try the missing ones again" if job.partly_done else "Try again",
                            lambda: self.app.queue.retry(job)))
            if job.url:
                choices.append(("Try again with my browser's sign-in",
                                lambda: self.retry_signed_in(job)))
                choices.append(("Update yt-dlp", self.app.update_ytdlp))
        choices.append(("Remove from the list", lambda: self.app.queue.remove(job)))

        note = problems.diagnose(job.errors)[0] if job.status == "failed" else ""
        if job.partly_done:
            note = f"{job.playlist.summary()}. The rest: {note}"
        self.app.show(Menu(job.title, choices, lambda act: act(), note=note))

    def show_error(self, job):
        self.app.show(Viewer("What went wrong", problems.error_report(job)))

    def show_log(self, job):
        lines = [*job.log, *(f"Saved: {name}" for name in job.files)]
        self.app.show(Viewer("Log", "\n".join(lines)))

    def retry_signed_in(self, job):
        def retry():
            job.use_browser(self.app.browser)
            self.app.queue.retry(job)

        self.app.choose_browser(retry)

    # --- Opening files -------------------------------------------------------

    def with_file(self, job, action):
        """Do something with the job's file, asking which if there are several."""
        def checked(name):
            if Path(name).exists():
                action(name)
            else:
                self.app.say("That file has been moved or deleted.", "yellow")

        if len(job.files) == 1:
            checked(job.files[0])
        else:
            self.app.show(Menu("Which file?", [(Path(n).name, n) for n in job.files], checked))

    def open_file(self, name):
        if not system.open_path(name):
            self.app.say(f"Could not open {name}", "yellow")

    def open_with(self, name):
        def typed(program):
            if program and not system.launch([program, name]):
                self.app.say(f"Could not start {program}", "yellow")

        if system.HAS_APP_PICKER:
            if not system.open_with_picker(name):
                self.app.say(f"Could not open {name}", "yellow")
            self.app.repaint()
        else:
            self.app.show(TextInput("Open with which program?", typed,
                                    placeholder="vlc, mpv ..."))

    def open_folder(self, job):
        folder = job.folder()
        if not system.open_path(folder):
            self.app.say(f"The files are in {folder}", "yellow")

    # --- Drawing -------------------------------------------------------------

    def draw(self):
        jobs = self.items()
        self.draw_frame(f"[5] Finished ({len(jobs)})")
        if not jobs:
            self.draw_empty("Finished downloads show up here")
            return
        self.cursor = min(self.cursor, len(jobs) - 1)
        lines = []
        for job in jobs:
            if job.partly_done:
                line = [("! ", "yellow"), (f"{job.playlist.summary()}  ", "yellow"),
                        (job.title, "normal")]
            else:
                line = [*MARKS[job.status], (job.title, "normal")]
            if job.status == "failed" and not job.partly_done:
                line.append((f"  {problems.diagnose(job.errors)[0]}", "red"))
            lines.append(line)
        self.draw_list(lines)
