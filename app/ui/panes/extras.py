"""Pane 2: options that might or might not be needed."""

from ...core.draft import TOGGLES
from ...core.timecode import clock, parse_time
from ..prompts import Menu, TextInput
from .base import ListPane

# (key, label, explanation)
EXTRAS = [
    ("subtitles", "Subtitles", "Stored in the video. Turn them on in your player."),
    ("cover", "Cover art", "The thumbnail becomes the file's cover picture."),
    ("sponsors", "Remove sponsors", "Cuts paid promotions out of YouTube videos."),
    ("clip", "Only a part", "Only download a part, from one time to another."),
    ("chapters", "Split by chapter", "Also saves each chapter separately, e.g. songs."),
    ("archive", "Only new videos", "Skips what you got before with this on."),
    ("browser", "Browser sign-in", "For videos that require you to be signed in."),
]


class ExtrasPane(ListPane):
    title = "[2] Extra options"
    hints = (("↑↓", "move"), ("Enter", "change"))
    footer = 1  # The explanation.
    wanted_height = len(EXTRAS) + 3

    @property
    def draft(self):
        return self.app.create.draft

    def items(self):
        return EXTRAS

    # --- Input ---------------------------------------------------------------

    def key(self, key):
        if key in ("enter", " "):
            self.change()
        else:
            self.move(key)

    def clicked(self):
        self.change()

    def change(self):
        extra = self.selected()[0]
        reason = self.draft.unavailable(extra)
        if reason:
            self.app.say(f"Not available: {reason}.", "yellow")
        elif extra in TOGGLES:
            self.draft.toggle(extra)
        elif extra == "subtitles":
            self.change_subtitles()
        elif extra == "clip":
            self.change_clip()
        else:
            self.app.choose_browser()

    # --- Subtitles -----------------------------------------------------------

    def change_subtitles(self):
        remember = self.app.settings.remember

        def typed(code):
            if code:
                remember(subtitles=f"{code}.*")

        def chosen(value):
            if value == "other":
                self.app.show(TextInput("Language code", typed,
                                        placeholder="es, fr, de, no ..."))
            else:
                remember(subtitles=value if value == "none" else value[0])

        choices = [("No subtitles", "none"), *self.draft.subtitle_choices()]
        if self.draft.video is None:
            choices.append(("Another language...", "other"))
        self.app.show(Menu(
            "Subtitles", choices, chosen, current=self.draft.subtitles or "none",
            note="This video has no subtitles." if len(choices) == 1 else "",
        ))

    # --- Only a part ---------------------------------------------------------

    def change_clip(self):
        def remove():
            self.draft.clip = None

        if self.draft.clip:
            self.app.show(Menu("Only a part", [
                ("Change the times", self.ask_clip_start),
                ("Download the whole video", remove),
            ], lambda act: act()))
        else:
            self.ask_clip_start()

    def check_time(self, text):
        """What's wrong with a typed time, or None."""
        if not text:
            return None
        seconds, duration = parse_time(text), self.draft.video.get("duration")
        if seconds is None:
            return "Write it like 90, 1:30 or 1:02:03"
        if duration and seconds > duration:
            return f"The video is only {clock(duration)} long"
        return None

    def ask_clip_start(self):
        self.app.show(TextInput(
            "Start at", lambda text: self.ask_clip_end(parse_time(text) or 0),
            placeholder="empty = the beginning", check=self.check_time,
        ))

    def ask_clip_end(self, start):
        def check(text):
            problem = self.check_time(text)
            if not problem and text and parse_time(text) <= start:
                return "The end must be after the start."
            return problem

        def chosen(text):
            end = parse_time(text)
            if start or end:
                self.draft.clip = (start, end)

        self.app.show(TextInput("End at", chosen, placeholder="empty = the end", check=check))

    # --- Drawing -------------------------------------------------------------

    def value(self, extra):
        """(text, style) for the current state of an extra."""
        if extra in TOGGLES:
            return ("● on", "green") if self.draft.is_on(extra) else ("○ off", "dim")
        if extra == "subtitles":
            subtitles = self.draft.subtitles
            text = subtitles[0] if subtitles else "none"
        elif extra == "clip":
            text = self.draft.clip_text()
        else:
            text = self.app.browser.title() if self.app.browser else "off"
        return text, "dim" if text in ("off", "none") else "bold"

    def draw(self):
        lines = []
        for extra, label, _ in EXTRAS:
            reason = self.draft.unavailable(extra)
            if reason:
                lines.append([(f"{label:<17}", "dim"), (reason, "dim")])
            else:
                lines.append([(f"{label:<17}", "cyan"), self.value(extra)])
        self.draw_frame(hint="↑↓ for more" if len(lines) > self.list_height else "optional")
        self.draw_list(lines)
        if self.focused:
            self.put(self.h - 3, self.selected()[2], "dim")
