"""The ways to ask or show something, in a pane or in a popup."""

from . import draw, keys


class VideoLabel:
    """A video in a list: length, title and channel, lined up."""

    def __init__(self, length, title, channel="", number=None):
        self.length, self.title, self.channel = length, title, channel
        self.number = "" if number is None else f"{number:>3}. "

    def parts(self, width):
        channel_width = min(22, width // 4)
        title_width = max(1, width - len(self.number) - 9 - channel_width - 2)
        return [
            (self.number, "cyan"),
            (f"{self.length:>7}  ", "cyan"),
            (draw.pad(self.title, title_width), "normal"),
            ("  " + draw.fit(self.channel, channel_width), "dim"),
        ]


class Prompt:
    """A title, an optional note, and something below it.

    on_done is called with the answer.
    """

    hint = ""
    typing = False  # Whether letters go into a text box.
    scrolls = True  # Whether the mouse wheel does something.

    def __init__(self, title, on_done=None, note=""):
        self.title = title
        self.on_done = on_done
        self.note = note
        self.note_style = "dim"

    def key(self, key):
        pass

    def click(self, y, x):
        pass

    def height(self, width):
        """Rows needed to show everything."""
        note = len(draw.wrap(self.note, width)) if self.note else 0
        return 1 + note + self.body_height(width)

    def body_height(self, width):
        return 1

    def draw(self, win, y, x, h, w, focused, frame=0):
        bottom = y + h
        draw.put(win, y, x, self.title, w, "bold")
        y += 1
        if self.note:
            for line in draw.wrap(self.note, w)[: max(0, bottom - y - 2)]:
                draw.put(win, y, x, line, w, self.note_style)
                y += 1
        self.draw_body(win, y, x, bottom - y, w, focused, frame)

    def draw_body(self, win, y, x, h, w, focused, frame):
        raise NotImplementedError


class Menu(Prompt):
    """Pick one of (label, value) choices."""

    hint = "↑↓ move · Enter choose"

    def __init__(self, title, choices, on_done, current=None, note=""):
        super().__init__(title, on_done, note)
        self.choices = list(choices)
        values = [value for _, value in self.choices]
        self.cursor = values.index(current) if current in values else 0
        self.list_area = None  # Where the choices were drawn, for mouse clicks.

    @property
    def highlighted(self):
        return self.choices[self.cursor][1]

    def key(self, key):
        if key == "enter":
            self.on_done(self.highlighted)
        else:
            self.cursor = keys.move(self.cursor, key, len(self.choices))

    def click(self, y, x):
        if not self.list_area:
            return
        top_y, left, h, w, first = self.list_area
        index = first + y - top_y
        if top_y <= y < top_y + h and left <= x < left + w and index < len(self.choices):
            self.cursor = index
            self.clicked()

    def clicked(self):
        self.key("enter")

    def body_height(self, width):
        return len(self.choices)

    def marker(self, index):
        return ("› ", "green") if index == self.cursor else ("  ", "green")

    def draw_body(self, win, y, x, h, w, focused, frame):
        items = [
            [self.marker(index),
             *(label.parts(w - 2) if isinstance(label, VideoLabel) else [(label, "normal")])]
            for index, (label, _) in enumerate(self.choices)
        ]
        first = draw.rows(win, y, x, h, w, items, self.cursor, focused)
        self.list_area = (y, x, h, w, first)


class Checklist(Menu):
    """Tick any of (label, value) choices. Answers with a set of values."""

    hint = "Space tick · a all · Enter confirm"

    def __init__(self, title, choices, on_done, ticked=()):
        super().__init__(title, choices, on_done)
        self.ticked = set(ticked)
        self.error = ""

    def key(self, key):
        if key == " ":
            self.ticked ^= {self.highlighted}
            self.error = ""
        elif key == "a":
            values = {value for _, value in self.choices}
            self.ticked = set() if self.ticked == values else values
        elif key != "enter":
            super().key(key)
        elif self.ticked:
            self.on_done(self.ticked)
        else:
            self.error = "Tick at least one."

    def clicked(self):
        self.key(" ")

    def body_height(self, width):
        return len(self.choices) + 1

    def marker(self, index):
        ticked = self.choices[index][1] in self.ticked
        return ("● ", "green") if ticked else ("○ ", "dim")

    def draw_body(self, win, y, x, h, w, focused, frame):
        super().draw_body(win, y, x, h - 1, w, focused, frame)
        draw.put(win, y + h - 1, x, self.error or f"{len(self.ticked)} ticked", w,
                 "red" if self.error else "dim")


class TextInput(Prompt):
    """Type something. check(text) returns an error message or None."""

    hint = "Enter confirm · Ctrl-U clear"
    typing = True
    scrolls = False

    def __init__(self, title, on_done, value="", placeholder="", check=None, note=""):
        super().__init__(title, on_done, note)
        self.value = value
        self.placeholder = placeholder
        self.check = check
        self.caret = len(value)
        self.untouched = bool(value)  # Typing replaces a prefilled value.
        self.error = ""

    def key(self, key):
        if key == "enter":
            text = self.value.strip()
            self.error = (self.check(text) if self.check else None) or ""
            if not self.error:
                self.on_done(text)
            return
        if self.untouched and len(key) == 1:
            self.value, self.caret = "", 0
        self.untouched = False
        before, after = self.value[: self.caret], self.value[self.caret :]
        if len(key) == 1 and key.isprintable():
            self.value, self.caret = before + key + after, self.caret + 1
        elif key == "backspace" and before:
            self.value, self.caret = before[:-1] + after, self.caret - 1
        elif key == "delete":
            self.value = before + after[1:]
        elif key == "ctrl-u":
            self.value, self.caret = "", 0
        elif key == "left":
            self.caret = max(0, self.caret - 1)
        elif key == "right":
            self.caret = min(len(self.value), self.caret + 1)
        elif key == "home":
            self.caret = 0
        elif key == "end":
            self.caret = len(self.value)

    def body_height(self, width):
        return 2  # The text and an error.

    def draw_body(self, win, y, x, h, w, focused, frame):
        start = max(0, self.caret - (w - 3))  # Scroll sideways to show the caret.
        draw.put(win, y, x, "> ", 2, "green")
        if self.value:
            draw.put(win, y, x + 2, self.value[start:], w - 2)
        else:
            draw.put(win, y, x + 2, self.placeholder, w - 2, "dim")
        if focused:
            column = draw.width_of(self.value[start : self.caret])
            under = self.value[self.caret : self.caret + 1] or " "
            draw.put(win, y, x + 2 + column, under, 2, "select")
        if self.error:
            draw.put(win, y + 1, x, self.error, w, "red")


class Loading(Prompt):
    hint = "please wait"
    scrolls = False

    def draw_body(self, win, y, x, h, w, focused, frame):
        spinner = "|/-\\"[frame % 4]
        draw.put(win, y, x, f"{spinner} Working...  (Esc to stop waiting)", w, "yellow")


class Viewer(Prompt):
    """Text to read and scroll through."""

    hint = "↑↓ scroll"

    def __init__(self, title, text):
        super().__init__(title)
        self.text = text
        self.top = 0

    def key(self, key):
        self.top = max(0, self.top + keys.STEPS.get(key, 0))

    def body_height(self, width):
        return len(draw.wrap(self.text, width))

    def draw_body(self, win, y, x, h, w, focused, frame):
        lines = draw.wrap(self.text, w)
        self.top = min(self.top, max(0, len(lines) - h))
        for offset, line in enumerate(lines[self.top : self.top + h]):
            draw.put(win, y + offset, x, line, w)
