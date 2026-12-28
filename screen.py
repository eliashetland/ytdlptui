"""Drawing with curses: boxes, lists and the little input widgets."""

import curses
import textwrap
import unicodedata

STYLES = {}


def init_styles():
    curses.start_color()
    try:
        curses.use_default_colors()  # Keep the terminal's own background.
        background = -1
    except curses.error:
        background = curses.COLOR_BLACK
    colors = {
        "green": curses.COLOR_GREEN,
        "cyan": curses.COLOR_CYAN,
        "yellow": curses.COLOR_YELLOW,
        "red": curses.COLOR_RED,
        "magenta": curses.COLOR_MAGENTA,
    }
    for number, (name, color) in enumerate(colors.items(), 1):
        curses.init_pair(number, color, background)
        STYLES[name] = curses.color_pair(number)
    curses.init_pair(10, curses.COLOR_WHITE, curses.COLOR_BLUE)
    # The unfilled part of a progress bar: a dark grey that stands apart from green.
    grey = 238 if curses.COLORS >= 256 else curses.COLOR_WHITE
    curses.init_pair(11, grey, background)
    # Unfocused frames fade back, so the focused pane stands out.
    curses.init_pair(12, 244 if curses.COLORS >= 256 else curses.COLOR_WHITE, background)
    curses.init_pair(13, curses.COLOR_BLACK, curses.COLOR_GREEN)
    curses.init_pair(14, curses.COLOR_BLACK, curses.COLOR_CYAN)
    STYLES.update(
        frame=curses.color_pair(12) | (0 if curses.COLORS >= 256 else curses.A_DIM),
        badge=curses.color_pair(13) | curses.A_BOLD,
        brand=curses.color_pair(14) | curses.A_BOLD,
        key=STYLES["cyan"] | curses.A_BOLD,
        track=curses.color_pair(11) | (0 if curses.COLORS >= 256 else curses.A_DIM),
        fill=STYLES["green"] | curses.A_BOLD,
        failed=STYLES["red"] | curses.A_BOLD,
        normal=curses.A_NORMAL,
        bold=curses.A_BOLD,
        dim=curses.A_DIM,
        select=curses.color_pair(10) | curses.A_BOLD,
    )


def style(name):
    return STYLES.get(name, curses.A_NORMAL)


# --- Text --------------------------------------------------------------------


def char_width(char):
    if unicodedata.combining(char) or unicodedata.category(char) == "Cf":
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def fit(text, width):
    """The text on one line, cut off with … if wider than width columns."""
    text = "".join(c if c.isprintable() else " " for c in str(text))
    if sum(map(char_width, text)) <= width:
        return text
    used, out = 0, []
    for char in text:
        used += char_width(char)
        if used > width - 1:
            break
        out.append(char)
    return "".join(out) + "…" if width > 0 else ""


def wrap(text, width):
    lines = []
    for line in str(text).split("\n"):
        lines += textwrap.wrap(line, max(width, 1), replace_whitespace=False) or [""]
    return lines


# --- Drawing -----------------------------------------------------------------


def put(win, y, x, text, width, name="normal"):
    """Write one line of at most width columns."""
    try:
        win.addstr(y, x, fit(text, width), style(name))
    except curses.error:
        pass  # Off screen, or the very last cell.


def segments(win, y, x, parts, width):
    """Write (text, style) pieces after each other."""
    for text, name in parts:
        if width <= 0:
            break
        shown = fit(text, width)
        put(win, y, x, shown, width, name)
        used = sum(map(char_width, shown))
        x, width = x + used, width - used


def box(win, y, x, h, w, title="", focused=False, hint=""):
    edge = "green" if focused else "frame"
    put(win, y, x, "╭" + "─" * (w - 2) + "╮", w, edge)
    for row in range(y + 1, y + h - 1):
        put(win, row, x, "│", 1, edge)
        put(win, row, x + 1, " " * (w - 2), w - 2)
        put(win, row, x + w - 1, "│", 1, edge)
    put(win, y + h - 1, x, "╰" + "─" * (w - 2) + "╯", w, edge)
    if title:
        put(win, y, x + 2, f" {title} ", w - 4, "badge" if focused else "bold")
    if hint:
        shown = fit(f" {hint} ", w - 4)
        put(win, y + h - 1, x + w - 2 - sum(map(char_width, shown)), shown, w - 4, edge)


def width_of(text):
    return sum(map(char_width, text))


def center(win, y, x, w, text, name="dim"):
    shown = fit(text, w)
    put(win, y, x + (w - width_of(shown)) // 2, shown, w, name)


class Columns:
    """A video in a list: length, title and channel, lined up."""

    def __init__(self, length, title, channel="", number=None):
        self.length, self.title, self.channel = length, title, channel
        self.number = number

    def parts(self, width):
        number = "" if self.number is None else f"{self.number:>3}. "
        channel_width = min(22, width // 4)
        title_width = max(1, width - len(number) - 9 - channel_width - 2)
        title = fit(self.title, title_width)
        title += " " * (title_width - width_of(title))
        return [(number, "cyan"), (f"{self.length:>7}  ", "cyan"), (title, "normal"),
                ("  " + fit(self.channel, channel_width), "dim")]


def label_parts(label, width):
    return label.parts(width) if isinstance(label, Columns) else [(label, "normal")]


def rows(win, y, x, h, w, items, cursor=None, focused=False):
    """A scrolling list. Each item is a list of (text, style) pieces."""
    if h <= 0:
        return 0
    top = 0
    if cursor is not None:
        top = max(0, min(cursor - h // 2, len(items) - h))
    for line, index in enumerate(range(top, min(top + h, len(items)))):
        parts = items[index]
        if focused and index == cursor:
            text = "".join(t for t, _ in parts)
            shown = fit(text, w)
            padding = " " * (w - sum(map(char_width, shown)))
            put(win, y + line, x, shown + padding, w, "select")
        else:
            segments(win, y + line, x, parts, w)
    return top


# --- Keys --------------------------------------------------------------------


def read_key(win):
    """The next key as a name or a character, or None if none was pressed."""
    try:
        key = win.get_wch()
    except curses.error:
        return None
    if isinstance(key, str):
        named = {
            "\n": "enter", "\r": "enter", "\x1b": "esc", "\t": "tab",
            "\x7f": "backspace", "\b": "backspace",
            "\x03": "ctrl-c", "\x11": "ctrl-q", "\x15": "ctrl-u",
        }
        return named.get(key, key)
    codes = {
        "KEY_UP": "up", "KEY_DOWN": "down", "KEY_LEFT": "left", "KEY_RIGHT": "right",
        "KEY_HOME": "home", "KEY_END": "end", "KEY_PPAGE": "pgup", "KEY_NPAGE": "pgdn",
        "KEY_ENTER": "enter", "KEY_BTAB": "btab", "KEY_DC": "delete",
        "KEY_BACKSPACE": "backspace", "KEY_MOUSE": "mouse",
    }
    for attribute, name in codes.items():
        if key == getattr(curses, attribute, None):
            return name
    return None


def move(cursor, key, count, page=10):
    """The new cursor position after a movement key."""
    steps = {"up": -1, "k": -1, "down": 1, "j": 1, "pgup": -page, "pgdn": page,
             "home": -count, "end": count}
    return max(0, min(count - 1, cursor + steps.get(key, 0)))


class Prompt:
    """One question: a menu, a tick list, a text box, a spinner or a text viewer.

    options are (label, value) pairs. on_done gets the chosen value, the set of
    ticked values, or the typed text.
    """

    def __init__(self, kind, title, on_done=None, options=(), current=None,
                 ticked=(), value="", note="", check=None, placeholder=""):
        self.kind = kind
        self.title = title
        self.on_done = on_done
        self.options = list(options)
        values = [v for _, v in self.options]
        self.cursor = values.index(current) if current in values else 0
        self.ticked = set(ticked)
        self.value = value
        self.caret = len(value)
        self.fresh = bool(value)  # Typing replaces a prefilled value.
        self.note = note
        self.check = check
        self.placeholder = placeholder
        self.error = ""
        self.hit = None  # Where the choices were drawn, for mouse clicks.

    def click(self, my, mx):
        if not self.hit:
            return
        y, x, h, w, top = self.hit
        index = top + my - y
        if y <= my < y + h and x <= mx < x + w and 0 <= index < len(self.options):
            self.cursor = index
            self.key(" " if self.kind == "checks" else "enter")

    @property
    def typing(self):
        return self.kind == "text"

    def hint(self):
        return {
            "menu": "↑↓ move · Enter choose",
            "checks": "Space tick · a all · Enter confirm",
            "text": "Enter confirm · Ctrl-U clear",
            "loading": "please wait",
            "view": "↑↓ scroll",
        }[self.kind]

    def key(self, key):
        if self.kind == "text":
            self._type(key)
        elif self.kind == "view":
            self.cursor = max(0, self.cursor + {"up": -1, "k": -1, "down": 1, "j": 1,
                                                "pgup": -10, "pgdn": 10}.get(key, 0))
        elif self.kind == "menu":
            if key == "enter" and self.options:
                self.on_done(self.options[self.cursor][1])
            else:
                self.cursor = move(self.cursor, key, len(self.options))
        elif self.kind == "checks":
            values = [v for _, v in self.options]
            if key == " ":
                self.ticked ^= {values[self.cursor]}
                self.error = ""
            elif key == "a":
                self.ticked = set() if len(self.ticked) == len(values) else set(values)
            elif key == "enter":
                if self.ticked:
                    self.on_done(self.ticked)
                else:
                    self.error = "Tick at least one."
            else:
                self.cursor = move(self.cursor, key, len(values))

    def _type(self, key):
        if key == "enter":
            text = self.value.strip()
            self.error = (self.check(text) if self.check else None) or ""
            if not self.error:
                self.on_done(text)
            return
        if self.fresh and len(key) == 1:
            self.value, self.caret = "", 0
        self.fresh = False
        before, after = self.value[: self.caret], self.value[self.caret :]
        if len(key) == 1 and key.isprintable():
            self.value, self.caret = before + key + after, self.caret + 1
        elif key == "backspace" and before:
            self.value, self.caret = before[:-1] + after, self.caret - 1
        elif key == "delete":
            self.value = before + after[1:]
        elif key == "ctrl-u":
            self.value, self.caret = "", 0
        elif key in ("left", "right"):
            self.caret = max(0, min(len(self.value), self.caret + (1 if key == "right" else -1)))
        elif key in ("home", "end"):
            self.caret = 0 if key == "home" else len(self.value)

    def draw(self, win, y, x, h, w, focused, frame=0):
        bottom = y + h
        put(win, y, x, self.title, w, "bold")
        y += 1
        if self.note:
            for line in wrap(self.note, w)[: max(0, bottom - y - 2)]:
                put(win, y, x, line, w, "dim")
                y += 1
        if self.kind == "menu":
            items = [
                [("› " if i == self.cursor else "  ", "green"), *label_parts(label, w - 2)]
                for i, (label, _) in enumerate(self.options)
            ]
            top = rows(win, y, x, bottom - y, w, items, self.cursor, focused)
            self.hit = (y, x, bottom - y, w, top)
        elif self.kind == "checks":
            items = [
                [("● " if value in self.ticked else "○ ", "green" if value in self.ticked else "dim"),
                 *label_parts(label, w - 2)]
                for label, value in self.options
            ]
            top = rows(win, y, x, bottom - y - 1, w, items, self.cursor, focused)
            self.hit = (y, x, bottom - y - 1, w, top)
            put(win, bottom - 1, x, self.error or f"{len(self.ticked)} ticked", w,
                "red" if self.error else "dim")
        elif self.kind == "text":
            # Scroll sideways so the caret stays visible.
            start = max(0, self.caret - (w - 3))
            put(win, y, x, "> ", 2, "green")
            if self.value:
                put(win, y, x + 2, self.value[start:], w - 2)
            else:
                put(win, y, x + 2, self.placeholder, w - 2, "dim")
            if focused:
                column = sum(map(char_width, self.value[start : self.caret]))
                under = self.value[self.caret : self.caret + 1] or " "
                put(win, y, x + 2 + column, under, 2, "select")
            if self.error:
                put(win, y + 1, x, self.error, w, "red")
        elif self.kind == "loading":
            spinner = "|/-\\"[frame % 4]
            put(win, y, x, f"{spinner} Working...  (Esc to stop waiting)", w, "yellow")
        elif self.kind == "view":
            lines = [line for text, _ in self.options for line in wrap(text, w)]
            self.cursor = min(self.cursor, max(0, len(lines) - (bottom - y)))
            for offset, line in enumerate(lines[self.cursor : self.cursor + bottom - y]):
                put(win, y + offset, x, line, w)
