"""Turning seconds into 1:02:03 and back."""

import re


def clock(seconds):
    if not seconds:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def parse_time(text):
    """'90', '1:30' or '1:02:03' as seconds. None if it isn't a time."""
    if not re.fullmatch(r"(\d+:){0,2}\d+", text):
        return None
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds
