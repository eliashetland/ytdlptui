"""Things that work differently on macOS, Windows and Linux."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"


def launch(command):
    """Start a program and leave it running. False if it couldn't be started."""
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,  # Or it would draw over the screen.
            start_new_session=True,
        )
    except OSError:
        return False
    return True


# --- Clipboard ---------------------------------------------------------------


def clipboard_link():
    """The link on the clipboard, or an empty string."""
    if MAC:
        command = ["pbpaste"]
    elif WINDOWS:
        command = ["powershell", "-NoProfile", "-Command", "Get-Clipboard"]
    elif shutil.which("wl-paste"):
        command = ["wl-paste", "--no-newline"]
    else:
        command = ["xclip", "-selection", "clipboard", "-o"]
    try:
        result = subprocess.run(
            command, capture_output=True, encoding="utf-8", errors="replace", timeout=3
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    text = result.stdout.strip()
    return text if re.fullmatch(r"https?://\S+", text) else ""


def copy_text(text):
    """Put text on the clipboard. False if that isn't possible."""
    if MAC:
        command = ["pbcopy"]
    elif WINDOWS:
        command = ["clip"]
    elif shutil.which("wl-copy"):
        command = ["wl-copy"]
    else:
        command = ["xclip", "-selection", "clipboard"]
    try:
        subprocess.run(command, input=text, encoding="utf-8", check=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


# --- Choosing a folder -------------------------------------------------------

MAC_FOLDER_PICKER = """on run argv
    activate
    set startDir to POSIX file (item 1 of argv)
    POSIX path of (choose folder with prompt "Save downloads to" default location startDir)
end run"""

# The hidden always-on-top form keeps the dialog from opening behind the terminal.
WINDOWS_FOLDER_PICKER = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = 'Save downloads to'
if ($dialog.ShowDialog($owner) -eq 'OK') { $dialog.SelectedPath }
"""


def pick_folder(start):
    """Open the system folder dialog. None if cancelled or there is no dialog."""
    if MAC:
        command = ["osascript", "-e", MAC_FOLDER_PICKER, str(start)]
    elif WINDOWS:
        command = ["powershell", "-NoProfile", "-STA", "-Command", WINDOWS_FOLDER_PICKER]
    elif shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", f"--filename={start}/"]
    elif shutil.which("kdialog"):
        command = ["kdialog", "--getexistingdirectory", str(start)]
    else:
        return None
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8")
    except OSError:
        return None
    chosen = result.stdout.strip()
    return Path(chosen) if result.returncode == 0 and chosen else None


# --- Opening files -----------------------------------------------------------

MAC_APP_PICKER = """on run argv
    activate
    POSIX path of (choose application with title "Open with" with prompt (item 1 of argv) as alias)
end run"""

HAS_APP_PICKER = MAC or WINDOWS


def open_path(path):
    """Open a file or folder with its default app. False if that didn't work."""
    try:
        if WINDOWS:
            os.startfile(path)
        else:
            subprocess.run(["open" if MAC else "xdg-open", str(path)],
                           check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def open_with_picker(path):
    """Let the user choose an app for a file. Only if HAS_APP_PICKER.

    False if that didn't work. Cancelling the dialog counts as working.
    """
    if WINDOWS:
        return launch(["rundll32", "shell32.dll,OpenAs_RunDLL", str(path)])
    try:
        chosen = subprocess.run(
            ["osascript", "-e", MAC_APP_PICKER, f"Open {Path(path).name} with:"],
            capture_output=True,
            encoding="utf-8",
        )
        app = chosen.stdout.strip()
        if chosen.returncode or not app:
            return "-128" in chosen.stderr  # AppleScript's "user cancelled".
        subprocess.run(["open", "-a", app, str(path)], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return True


def show_picture(path):
    """Show a picture: in Quick Look on macOS, else in the default viewer."""
    return launch(["qlmanage", "-p", str(path)]) if MAC else open_path(path)


# --- Notifications -----------------------------------------------------------

MAC_NOTIFICATION = """on run argv
    display notification (item 2 of argv) with title (item 1 of argv)
end run"""


def notify(title, text, path=None):
    """Show a desktop notification, where the system makes that easy.

    Clicking it opens path. That needs terminal-notifier: macOS itself has no
    way to say what a click on a script's notification does.
    """
    if MAC and shutil.which("terminal-notifier"):
        # It misreads values starting with symbols, unless a backslash is in front.
        title, text = (v if v[:1].isalnum() else f"\\{v}" for v in (title, text))
        command = ["terminal-notifier", "-title", title, "-message", text]
        if path:
            command += ["-open", Path(path).resolve().as_uri()]
        launch(command)
    elif MAC:
        launch(["osascript", "-e", MAC_NOTIFICATION, title, text])
    elif shutil.which("notify-send"):
        launch(["notify-send", "--", title, text])
