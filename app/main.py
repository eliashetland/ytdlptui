"""Prepares the terminal and starts the app."""

import curses
import locale
import os
import shutil
import signal
import sys

from .core.system import WINDOWS
from .ui import draw, keys
from .ui.app import App


def main():
    if not shutil.which("yt-dlp"):
        hint = "winget install yt-dlp.yt-dlp" if WINDOWS else "brew install yt-dlp"
        sys.exit(f"yt-dlp is not installed. Install it with: {hint}")
    use_utf8()
    os.environ.setdefault("ESCDELAY", "25")  # React to Esc without a pause.
    for name in ("SIGTERM", "SIGHUP"):  # e.g. the terminal window is closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    curses.wrapper(start, " ".join(sys.argv[1:]).strip())


def start(win, target):
    curses.raw()
    try:
        curses.curs_set(0)
    except curses.error:
        pass  # Some terminals can't hide the cursor.
    win.keypad(True)
    draw.init_styles()
    keys.init_mouse()
    App(win).run(target)


def stop(signum, frame):
    sys.exit(0)  # Lets the queue stop yt-dlp on the way out.


def use_utf8():
    """Without a UTF-8 locale, curses garbles every non-ASCII character."""
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass  # The terminal asks for a locale this system lacks.
    if not hasattr(locale, "nl_langinfo") or locale.nl_langinfo(locale.CODESET) == "UTF-8":
        return
    for name in ("en_US.UTF-8", "C.UTF-8"):
        try:
            locale.setlocale(locale.LC_CTYPE, name)
            return
        except locale.Error:
            pass
