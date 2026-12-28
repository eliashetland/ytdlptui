"""Drawing with curses: colours, text, boxes, lists and progress bars."""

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
    many_colors = curses.COLORS >= 256
    faint = 0 if many_colors else curses.A_DIM
    pairs = {
        "green": (curses.COLOR_GREEN, background),
        "cyan": (curses.COLOR_CYAN, background),
        "yellow": (curses.COLOR_YELLOW, background),
        "red": (curses.COLOR_RED, background),
        "select": (curses.COLOR_WHITE, curses.COLOR_BLUE),
        "badge": (curses.COLOR_BLACK, curses.COLOR_GREEN),
        # Dark grey: the unfilled part of a progress bar.
        "track": (238 if many_colors else curses.COLOR_WHITE, background),
        # Unfocused frames fade back, so the focused pane stands out.
        "frame": (244 if many_colors else curses.COLOR_WHITE, background),
    }
    for number, (name, colors) in enumerate(pairs.items(), 1):
        curses.init_pair(number, *colors)
        STYLES[name] = curses.color_pair(number)
    STYLES["select"] |= curses.A_BOLD
    STYLES["badge"] |= curses.A_BOLD
    STYLES["track"] |= faint
    STYLES["frame"] |= faint
    STYLES.update(
        normal=curses.A_NORMAL,
        bold=curses.A_BOLD,
        dim=curses.A_DIM,
        key=STYLES["cyan"] | curses.A_BOLD,
        fill=STYLES["green"] | curses.A_BOLD,
        failed=STYLES["red"] | curses.A_BOLD,
    )


# --- Text --------------------------------------------------------------------


def _char_width(char):
    if unicodedata.combining(char) or unicodedata.category(char) == "Cf":
        return 0
    return 2 if unicodedata.east_asian_width(char) in "WF" else 1


def width_of(text):
    """How many columns the text takes up."""
    return sum(map(_char_width, text))


def fit(text, width):
    """The text on one line, cut off with … if wider than width columns."""
    text = "".join(c if c.isprintable() else " " for c in str(text))
    if width_of(text) <= width:
        return text
    used, out = 0, []
    for char in text:
        used += _char_width(char)
        if used > width - 1:
            break
        out.append(char)
    return "".join(out) + "…" if width > 0 else ""


def pad(text, width):
    """The text cut off or filled up to exactly width columns."""
    shown = fit(text, width)
    return shown + " " * (width - width_of(shown))


def wrap(text, width):
    lines = []
    for line in str(text).split("\n"):
        lines += textwrap.wrap(line, max(width, 1), replace_whitespace=False) or [""]
    return lines


# --- Drawing -----------------------------------------------------------------


def put(win, y, x, text, width, style="normal"):
    """Write one line of at most width columns."""
    try:
        win.addstr(y, x, fit(text, width), STYLES.get(style, curses.A_NORMAL))
    except curses.error:
        pass  # Off screen, or the very last cell.


def segments(win, y, x, parts, width):
    """Write (text, style) pieces after each other."""
    for text, style in parts:
        if width <= 0:
            break
        shown = fit(text, width)
        put(win, y, x, shown, width, style)
        x, width = x + width_of(shown), width - width_of(shown)


def center(win, y, x, w, text, style="dim"):
    shown = fit(text, w)
    put(win, y, x + (w - width_of(shown)) // 2, shown, w, style)


def box(win, y, x, h, w, title="", focused=False, hint=""):
    """A frame with an empty inside."""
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
        put(win, y + h - 1, x + w - 2 - width_of(shown), shown, w - 4, edge)


def rows(win, y, x, h, w, items, cursor=None, focused=False):
    """A scrolling list. Each item is a list of (text, style) pieces.

    Returns the index of the first item shown.
    """
    if h <= 0:
        return 0
    top = 0
    if cursor is not None:
        top = max(0, min(cursor - h // 2, len(items) - h))
    for line, index in enumerate(range(top, min(top + h, len(items)))):
        if focused and index == cursor:
            text = "".join(text for text, _ in items[index])
            put(win, y + line, x, pad(text, w), w, "select")
        else:
            segments(win, y + line, x, items[index], w)
    return top


def progress_bar(win, y, x, w, percent, done=False, frame=0):
    """Says "done" only when it is, and never 100% before that."""
    size = max(10, w - 8)
    before, filled, label = 0, 0, ""
    if done:
        filled, label = size, " done"
    elif percent is None:
        # Unknown progress: a block that moves back and forth.
        before = abs(frame % (2 * (size - 4)) - (size - 4))
        filled = 4
    else:
        shown = min(int(percent), 99)  # Cut off, not rounded up.
        filled = shown * size // 100
        label = f" {shown:3d}%"
    segments(win, y, x, [
        ("█" * before, "track"),
        ("█" * filled, "fill"),
        ("█" * (size - before - filled), "track"),
        (label, "bold"),
    ], w)
