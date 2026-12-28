"""Puts the panes on the screen and passes keys and clicks to them."""

import queue
import shutil
import threading
import time

from ..core import staging, system
from ..core.command import outdated_warning
from ..core.config import BROWSERS, PREVIEW_DIR
from ..core.download_queue import DownloadQueue
from ..core.job import Job
from ..core.settings import Settings
from . import draw, keys
from .help import HELP
from .panes.create import CreatePane
from .panes.current import CurrentPane
from .panes.extras import ExtrasPane
from .panes.finished import FinishedPane
from .panes.upnext import UpNextPane
from .prompts import Menu, Viewer

MIN_HEIGHT, MIN_WIDTH = 24, 72
HEADER_HEIGHT = 3  # The logo and a blank line.
FOOTER_HEIGHT = 2  # Messages and keys.


class App:
    def __init__(self, win):
        self.win = win
        self.settings = Settings()
        self.queue = DownloadQueue()
        self.browser = None  # Whose sign-in to use. Not remembered.
        self.popup = None
        self.quit_popup = None
        self.quitting = False
        self.results = queue.Queue()  # From background threads.
        self.message, self.message_style, self.message_until = "", "normal", 0
        self.size = None
        self.frame = 0  # Counts redraws, for animations.

        self.create = CreatePane(self)
        self.extras = ExtrasPane(self)
        self.current = CurrentPane(self)
        self.upnext = UpNextPane(self)
        self.finished = FinishedPane(self)
        self.panes = [self.create, self.extras, self.current, self.upnext, self.finished]
        self.focused = self.create

    # --- Services for the panes ----------------------------------------------

    def focus(self, pane):
        self.focused = pane

    def say(self, text, style="normal", seconds=8):
        """Show a message at the bottom for a while."""
        self.message, self.message_style = text, style
        self.message_until = time.time() + seconds

    def show(self, prompt):
        """Show a prompt as a popup. It closes when answered."""
        on_done = prompt.on_done

        def answered(value):
            self.popup = None
            on_done(value)

        prompt.on_done = answered
        self.popup = prompt

    def confirm(self, question, yes, then, note=""):
        self.show(Menu(question, [("No", False), (yes, True)],
                       lambda sure: then() if sure else None, note=note))

    def background(self, work, then):
        """Run work() in a thread, then then(result) on the screen's thread."""
        def run():
            result = work()
            self.results.put(lambda: then(result))

        threading.Thread(target=run, daemon=True).start()

    def repaint(self):
        """Draw everything afresh, e.g. after a system dialog."""
        self.size = None

    # --- Actions used in several places --------------------------------------

    def choose_browser(self, then=None):
        """Pick a browser to sign in with. then() runs unless it's none."""
        def chosen(browser):
            self.browser = browser
            if browser and then:
                then()

        self.show(Menu(
            "Which browser are you signed in with?",
            [("Don't use it", None), *((name.title(), name) for name in BROWSERS)],
            chosen,
            current=self.browser,
            note="yt-dlp reads that browser's cookies on this computer and sends the "
                 "site's own cookies back to that site.",
        ))

    def update_ytdlp(self):
        def add():
            self.queue.add(Job.update_ytdlp())
            self.say("The update is in the queue.", "green")

        self.confirm("Update yt-dlp?", "Yes, update", add,
                     "It runs in the queue, after the downloads ahead of it.")

    def show_help(self):
        self.show(Viewer("Help", HELP))

    def forget_defaults(self):
        def forget():
            self.settings.forget()
            self.say("Forgot your defaults.", "cyan")

        self.confirm("Forget your remembered choices?", "Yes, forget them", forget)

    def quit(self):
        def stop():
            self.quitting = True

        if self.queue.running() or self.queue.waiting():
            self.confirm("Downloads are not finished. Quit anyway?", "Yes, stop them and quit",
                         stop, "Half-finished files are deleted.")
            self.quit_popup = self.popup
        else:
            stop()

    # --- Input ---------------------------------------------------------------

    def handle(self, key):
        if key == "mouse":
            self.handle_mouse()
        elif key in ("ctrl-c", "ctrl-q"):
            if self.popup and self.popup is self.quit_popup:
                self.quitting = True  # Pressed twice.
            else:
                self.quit()
        elif self.popup:
            if key == "esc" or (key == "q" and not self.popup.typing):
                self.popup = None
            else:
                self.popup.key(key)
        elif key in ("tab", "btab"):
            step = 1 if key == "tab" else -1
            self.focus(self.panes[(self.panes.index(self.focused) + step) % len(self.panes)])
        elif self.focused.typing or not self.handle_shortcut(key):
            if key == "esc" and self.focused is not self.create:
                self.focus(self.create)
            else:
                self.focused.key(key)

    def handle_shortcut(self, key):
        """Keys that work in every pane. False if this isn't one."""
        shortcuts = {
            "q": self.quit,
            "?": self.show_help,
            "n": self.create.start_new,
            "u": self.update_ytdlp,
            "r": self.forget_defaults,
            **{str(n): lambda pane=pane: self.focus(pane) for n, pane in enumerate(self.panes, 1)},
        }
        if key not in shortcuts:
            return False
        shortcuts[key]()
        return True

    def handle_mouse(self):
        event = keys.read_mouse()
        if not event:
            return
        action, y, x = event
        if self.popup:
            if action != "click":
                if self.popup.scrolls:
                    self.popup.key(action)
            elif self.in_popup(y, x):
                self.popup.click(y, x)
            else:
                self.popup = None
            return
        pane = next((pane for pane in self.panes if pane.contains(y, x)), None)
        if not pane:
            return
        if action == "click":
            self.focus(pane)
            pane.click(y, x)
        else:
            pane.scroll(action)

    # --- Drawing -------------------------------------------------------------

    def draw(self):
        height, width = self.win.getmaxyx()
        if (height, width) != self.size:
            self.size = (height, width)
            self.win.clear()  # Repaint every cell, not just what curses thinks changed.
        else:
            self.win.erase()
        if height < MIN_HEIGHT or width < MIN_WIDTH:
            message = f"Make the window bigger (at least {MIN_WIDTH} x {MIN_HEIGHT})."
            draw.put(self.win, 0, 0, message, width - 1)
            draw.put(self.win, 1, 0, "Ctrl-Q quits.", width - 1)
        else:
            self.place_panes(height, width)
            self.draw_header(width)
            for pane in self.panes:
                pane.draw()
            self.draw_footer(height, width)
            if self.popup:
                self.draw_popup()
        self.win.refresh()

    def place_panes(self, height, width):
        top, room = HEADER_HEIGHT, height - HEADER_HEIGHT - FOOTER_HEIGHT
        left, right = width // 2, width - width // 2

        extras = max(8, min(self.extras.wanted_height, room - 16))
        self.create.place(top, 0, room - extras, left)
        self.extras.place(top + room - extras, 0, extras, left)

        current = self.current.wanted_height(room)
        upnext = (room - current) // 2
        self.current.place(top, left, current, right)
        self.upnext.place(top + current, left, upnext, right)
        self.finished.place(top + current + upnext, left, room - current - upnext, right)

    def draw_header(self, width):
        """A small two-row logo on the left, the state of the queue on the right."""
        draw.segments(self.win, 0, 1, [("█▄█ ▀█▀ ", "failed"), ("█▀▄ █   █▀█", "bold")], width - 2)
        draw.segments(self.win, 1, 1, [(" █   █  ", "failed"), ("█▄▀ █▄▄ █▀▀", "bold")], width - 2)

        waiting, finished = len(self.queue.waiting()), self.queue.finished()
        failed = sum(job.status == "failed" and not job.partly_done for job in finished)
        parts = []
        if self.queue.running():
            parts.append((" ● downloading ", "green"))
        if waiting:
            parts.append((f"· {waiting} queued ", "cyan"))
        if len(finished) > failed:
            parts.append((f"· {len(finished) - failed} done ", "normal"))
        if failed:
            parts.append((f"· {failed} failed ", "red"))
        size = sum(draw.width_of(text) for text, _ in parts)
        draw.segments(self.win, 1, width - size - 1, parts, size)

    def draw_footer(self, height, width):
        if time.time() < self.message_until:
            draw.put(self.win, height - 2, 1, self.message, width - 2, self.message_style)
        if self.focused.typing and not self.popup:
            general = [("Tab", "next"), ("Ctrl-Q", "quit")]
        else:
            general = [("n", "new"), ("Tab", "next"), ("?", "help"), ("q", "quit")]
        parts = []
        for key, label in [*self.focused.hints, *general]:
            parts += [(f" {key} ", "key"), (f"{label}   ", "dim")]
        draw.segments(self.win, height - 1, 0, parts, width - 1)

    def popup_area(self):
        height, width = self.size
        w = min(76, width - 4)
        h = min(self.popup.height(w - 4) + 2, height - 2)
        return (height - h) // 2, (width - w) // 2, h, w

    def in_popup(self, y, x):
        top, left, h, w = self.popup_area()
        return top <= y < top + h and left <= x < left + w

    def draw_popup(self):
        y, x, h, w = self.popup_area()
        draw.box(self.win, y, x, h, w, focused=True, hint=f"{self.popup.hint} · Esc close")
        self.popup.draw(self.win, y + 1, x + 2, h - 2, w - 4, True, self.frame)

    # --- Main loop -----------------------------------------------------------

    def run(self, target):
        """Run until the user quits. target is a link or search words, or empty."""
        try:
            self.start(target)
            while not self.quitting:
                while not self.results.empty():
                    self.results.get()()
                self.announce_finished()
                self.draw()
                key = keys.read_key(self.win)
                if key:
                    self.handle(key)
                self.frame += 1
        finally:
            self.queue.shutdown()
            shutil.rmtree(PREVIEW_DIR, ignore_errors=True)

    def start(self, target):
        staging.remove_old()
        self.win.timeout(100)  # Redraw ten times a second.
        self.create.open_target(target)
        missing = [name for name in ("ffmpeg", "ffprobe", "deno") if not shutil.which(name)]
        if missing:
            self.say(f"Missing: {', '.join(missing)}. See the README.", "red", 30)
        self.background(outdated_warning,
                        lambda warning: warning and self.say(warning, "yellow", 30))

    def announce_finished(self):
        for job in reversed(self.queue.finished()):  # The latest message stays.
            if job.reported:
                continue
            job.reported = True
            # Playlist videos have no command, and only the playlist notifies.
            if job.command and job.status != "cancelled":
                if job.partly_done:
                    title = f"Playlist finished, {job.playlist.summary()}"
                else:
                    title = "Download finished" if job.status == "done" else "Download failed"
                system.notify(title, job.title, job.result_path())
            if job.status == "done":
                self.say(f"Finished: {job.title}", "green")
            elif job.partly_done:
                self.say(f"{job.playlist.summary()}: {job.title}. Press 5, then e to see "
                         "what went wrong.", "yellow", 30)
            elif job.status == "failed":
                self.say(f"Failed: {job.title}. Press 5, then e to see why.", "red", 30)
