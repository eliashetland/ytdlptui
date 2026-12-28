"""Reading the keyboard and mouse."""

import curses

CHARACTERS = {
    "\n": "enter", "\r": "enter", "\x1b": "esc", "\t": "tab",
    "\x7f": "backspace", "\b": "backspace",
    "\x03": "ctrl-c", "\x11": "ctrl-q", "\x15": "ctrl-u",
}
# By name, because curses doesn't define all of them on every system.
SPECIAL_KEYS = {
    "KEY_UP": "up", "KEY_DOWN": "down", "KEY_LEFT": "left", "KEY_RIGHT": "right",
    "KEY_HOME": "home", "KEY_END": "end", "KEY_PPAGE": "pgup", "KEY_NPAGE": "pgdn",
    "KEY_ENTER": "enter", "KEY_BTAB": "btab", "KEY_DC": "delete",
    "KEY_BACKSPACE": "backspace", "KEY_MOUSE": "mouse",
}
PAGE = 10
STEPS = {"up": -1, "k": -1, "down": 1, "j": 1, "pgup": -PAGE, "pgdn": PAGE}


def init_mouse():
    curses.mouseinterval(0)  # Report presses at once.
    curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)


def read_key(win):
    """The next key as a name or a character, or None if none was pressed."""
    try:
        key = win.get_wch()
    except curses.error:
        return None
    if isinstance(key, str):
        return CHARACTERS.get(key, key)
    for constant, name in SPECIAL_KEYS.items():
        if key == getattr(curses, constant, None):
            return name
    return None


def read_mouse():
    """After a "mouse" key: ("click", "up" or "down", y, x), or None."""
    try:
        _, x, y, _, state = curses.getmouse()
    except curses.error:
        return None
    # Older curses, as on macOS, has no name for scrolling down.
    wheel_down = getattr(curses, "BUTTON5_PRESSED", 0) | curses.REPORT_MOUSE_POSITION | 0x200000
    if state & curses.BUTTON4_PRESSED:
        return "up", y, x
    if state & wheel_down:
        return "down", y, x
    if state & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
        return "click", y, x
    return None


def move(cursor, key, count):
    """The new position in a list of count items after a movement key."""
    if key == "home":
        cursor = 0
    elif key == "end":
        cursor = count - 1
    return max(0, min(count - 1, cursor + STEPS.get(key, 0)))
