"""What all panes have in common."""

from .. import draw, keys


class Pane:
    title = ""
    hints = ()  # (key, what it does) for the bottom line.
    typing = False  # Whether letters go into a text box right now.

    def __init__(self, app):
        self.app = app
        self.place(0, 0, 0, 0)

    def place(self, y, x, h, w):
        self.y, self.x, self.h, self.w = y, x, h, w

    def contains(self, y, x):
        return self.y <= y < self.y + self.h and self.x <= x < self.x + self.w

    @property
    def focused(self):
        return self.app.focused is self

    # --- Input ---------------------------------------------------------------

    def key(self, key):
        pass

    def click(self, y, x):
        pass

    def scroll(self, direction):
        """The mouse wheel: direction is "up" or "down"."""

    # --- Drawing -------------------------------------------------------------

    @property
    def inner_width(self):
        return self.w - 4

    def draw(self):
        raise NotImplementedError

    def draw_frame(self, title=None, hint=""):
        draw.box(self.app.win, self.y, self.x, self.h, self.w,
                 title or self.title, self.focused, hint)

    def put(self, row, text, style="normal"):
        """Write a line inside the frame; row 0 is the first."""
        draw.put(self.app.win, self.y + 1 + row, self.x + 2, text, self.inner_width, style)

    def segments(self, row, parts):
        draw.segments(self.app.win, self.y + 1 + row, self.x + 2, parts, self.inner_width)

    def draw_empty(self, text):
        draw.center(self.app.win, self.y + self.h // 2, self.x + 2, self.inner_width, text)


class ListPane(Pane):
    """A pane with a list to move through."""

    footer = 0  # Rows to leave free below the list.

    def __init__(self, app):
        super().__init__(app)
        self.cursor = 0
        self.first_shown = 0

    def items(self):
        raise NotImplementedError

    def selected(self):
        """The item under the cursor, or None if the list is empty."""
        items = self.items()
        if not items:
            return None
        self.cursor = min(self.cursor, len(items) - 1)
        return items[self.cursor]

    def move(self, key):
        items = self.items()
        if items:
            self.cursor = keys.move(self.cursor, key, len(items))

    def scroll(self, direction):
        self.move(direction)

    def click(self, y, x):
        row = y - self.y - 1
        index = self.first_shown + row
        if 0 <= row < self.list_height and index < len(self.items()):
            self.cursor = index
            self.clicked()

    def clicked(self):
        """After a click has moved the cursor."""

    @property
    def list_height(self):
        return self.h - 2 - self.footer

    def draw_list(self, lines):
        """lines are lists of (text, style) pieces, one for each item."""
        self.first_shown = draw.rows(
            self.app.win, self.y + 1, self.x + 2, self.list_height, self.inner_width,
            lines, self.cursor, self.focused,
        )
