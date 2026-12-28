"""Pane 1: setting up a download, one question at a time."""

from ...core import lookup, media, problems
from ...core.draft import Draft
from ...core.system import show_picture
from ...core.timecode import clock
from .. import draw
from ..prompts import Loading, Menu
from ..steps import STEPS, USUAL_STEPS, space_note
from .base import Pane


class CreatePane(Pane):
    title = "[1] Create download"

    def __init__(self, app):
        super().__init__(app)
        self.seen_links = set()  # Not offered from the clipboard again.
        self.lookups = 0  # To ignore answers to lookups that were given up.
        self.restart()

    @property
    def typing(self):
        return self.prompt.typing

    @property
    def hints(self):
        if self.typing:
            return (("Enter", "choose"), ("Esc", "back"))
        usual = [("d", "my usual")] if self.can_use_usual() else []
        return (("↑↓", "move"), ("Enter", "choose"), *usual, ("Esc", "back"), ("p", "preview"))

    # --- Moving through the steps --------------------------------------------

    def restart(self):
        self.lookups += 1
        self.draft = Draft(self.app.settings)
        self.results = []  # Search results.
        self.room = None  # Free space for the chosen folder.
        self.pending_url = None  # A video in a playlist, until it's clear which.
        self.steps = []  # Names of the steps so far; the last is the current one.
        self.answers = {}  # Shown answers, by step.
        self.goto("link")

    def start_new(self):
        """Begin a new download, after asking if one is being set up."""
        def start():
            self.app.focus(self)
            self.restart()

        if len(self.steps) > 1:
            self.app.confirm("Drop the download you're setting up and start a new one?",
                             "Yes, start a new one", start)
        else:
            start()

    @property
    def step(self):
        return self.steps[-1]

    def goto(self, name):
        self.steps.append(name)
        self.ask()

    def ask(self):
        """Show the question of the current step."""
        self.prompt = STEPS[self.step].ask(self)

    def answer(self, label, next_step):
        self.answers[self.step] = label
        self.goto(next_step)

    def back(self):
        if isinstance(self.prompt, Loading):
            self.lookups += 1
        elif len(self.steps) > 1:
            self.steps.pop()
        self.answers.pop(self.step, None)
        self.ask()

    def can_use_usual(self):
        return self.step in USUAL_STEPS and not isinstance(self.prompt, Loading)

    def use_usual(self):
        """Answer the remaining questions with the defaults, up to the last one."""
        if self.step == "items":
            self.prompt.key("enter")  # Keeps what is ticked.
            if self.step == "items":
                return  # Nothing was.
        while self.can_use_usual():
            self.ask()  # Highlights the default, wherever the cursor was.
            self.prompt.key("enter")

    # --- Looking things up ---------------------------------------------------

    def open_target(self, text):
        """Handle a link or search words."""
        if not text:
            return
        if text == "?":
            self.app.show_help()
            return
        self.seen_links.add(text)
        url = lookup.as_url(text)
        if not url:
            self.answers["link"] = f"search: {text}"
            self.look_up(f"ytsearch15:{text}", search=text)
        elif lookup.is_video_in_playlist(url):
            self.pending_url = url
            self.answer(url, "scope")
        else:
            self.answers["link"] = url
            self.look_up(url)

    def look_up(self, url, one_video=False, search=None):
        self.lookups += 1
        number = self.lookups
        self.prompt = Loading(f"Searching for {search}" if search else "Looking it up")

        def done(result):
            if number != self.lookups:
                return
            info, errors = result
            self.ask()  # In case we stay on this step.
            if not info:
                self.lookup_failed(errors, lambda: self.look_up(url, one_video, search))
            elif search:
                self.show_results(info)
            else:
                self.show_info(url, info)

        browser = self.app.browser
        self.app.background(lambda: lookup.fetch_info(url, one_video, browser), done)

    def show_results(self, info):
        self.results = [e for e in info.get("entries") or [] if e.get("url")]
        if self.results:
            self.goto("results")
        else:
            self.app.say("Nothing found. Try other words.", "yellow")

    def show_info(self, url, info):
        entries = info.get("entries")
        if info.get("_type") == "playlist" and not entries:
            self.app.say("That playlist is empty.", "yellow")
            return
        self.draft.load(url, info)
        several = self.draft.is_playlist and len(entries) > 1
        self.goto("items" if several else "type")

    def lookup_failed(self, errors, retry):
        explanation, fix = problems.diagnose(errors)
        choices = [("Try again", retry), ("Close", lambda: None)]
        if fix == "cookies":
            choices.insert(0, ("Use my browser's sign-in and try again",
                               lambda: self.app.choose_browser(retry)))
        elif fix == "update":
            choices.insert(1, ("Update yt-dlp", self.app.update_ytdlp))
        note = "\n".join([explanation, *errors[-2:]])[:400]
        self.app.show(Menu("Something went wrong", choices, lambda act: act(), note=note))

    # --- Preview -------------------------------------------------------------

    def highlighted_video(self):
        """The video a preview would show, or None."""
        if isinstance(self.prompt, Loading) or self.step in ("link", "scope"):
            return None
        if self.step == "results":
            return next(e for e in self.results if e["url"] == self.prompt.highlighted)
        if self.step == "items":
            return self.draft.info["entries"][self.prompt.highlighted - 1]
        return self.draft.info

    def preview(self):
        video = self.highlighted_video()
        address = video and media.thumbnail_url(video)
        if not address:
            self.app.say("There is no picture for this one.", "yellow")
            return

        def fetched(path):
            if not path or not show_picture(path):
                self.app.say("Could not show the picture.", "yellow")

        self.app.say("Fetching the picture...", "cyan", 3)
        self.app.background(lambda: lookup.fetch_thumbnail(address), fetched)

    # --- Input ---------------------------------------------------------------

    def key(self, key):
        if key == "esc":
            self.back()
        elif key == "p" and not self.typing:
            self.preview()
        elif key == "d" and self.can_use_usual():
            self.use_usual()
        else:
            self.prompt.key(key)

    def click(self, y, x):
        self.prompt.click(y, x)

    def scroll(self, direction):
        if self.prompt.scrolls:
            self.prompt.key(direction)

    # --- Drawing -------------------------------------------------------------

    def draw(self):
        if self.step == "confirm":  # Extra options can change the size.
            self.prompt.note, self.prompt.note_style = space_note(self)
        self.draw_frame(hint=self.prompt.hint)
        room = self.h - 2
        row = self.draw_answers()
        if self.draft.info and self.step not in ("link", "results"):
            row = self.draw_video(row + 1)
        if 0 < row < room - 6:
            self.put(row, "─" * self.inner_width, "frame")
            row += 1

        # Always leave room for the question, over the answers if need be.
        row = min(row, room - 6)
        for line in range(row, room):
            self.put(line, " " * self.inner_width)
        self.prompt.draw(self.app.win, self.y + 1 + row, self.x + 2, room - row,
                         self.inner_width, self.focused and not self.app.popup, self.app.frame)

    def draw_answers(self):
        """The finished steps. Returns the next free row."""
        row = 0
        for name in self.steps[:-1]:
            if name in self.answers:
                self.segments(row, [("✓ ", "green"), (f"{STEPS[name].label:<10}", "cyan"),
                                    (self.answers[name], "normal")])
                row += 1
        return row

    def draw_video(self, row):
        info = self.draft.info
        details = [media.channel_of(info), clock(info.get("duration"))]
        self.put(row, self.draft.title, "bold")
        self.put(row + 1, " · ".join(filter(None, details)), "dim")
        return row + 2
