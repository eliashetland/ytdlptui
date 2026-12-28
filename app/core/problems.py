"""Explaining yt-dlp's errors in plain words."""

import re

# (pattern, explanation, what might fix it)
PROBLEMS = [
    (r"confirm your age|age.restricted", "This video is age-restricted. You need to be signed in.", "cookies"),
    (r"not a bot|HTTP Error 429|Too Many Requests", "The site is limiting you. Wait a while, or use your browser's sign-in.", "cookies"),
    (r"Private video|members.only|Join this channel|login required|sign in|log in", "This needs an account that has access to it.", "cookies"),
    (r"could not (find|copy).*cookies|cookies database|failed to decrypt", "Could not read the browser's cookies. Close that browser, or pick another.", "cookies"),
    (r"Unsupported URL", "This link isn't one yt-dlp can download from. Is it the page with the video?", None),
    (r"Video unavailable|has been removed|does not exist|HTTP Error 404", "The video is gone, or the link is wrong.", None),
    (r"not available in your country|geo.restrict", "This is blocked in your country.", None),
    (r"DRM", "This is copy-protected (DRM) and can't be downloaded.", None),
    (r"is not a valid URL|Incomplete YouTube ID", "The link looks incomplete. Copy it again.", None),
    (r"Temporary failure|getaddrinfo|resolve host|nodename nor servname|timed out|Connection (refused|reset)", "Could not connect. Check your internet connection.", None),
    (r"No space left", "The disk is full.", None),
    (r"Permission denied|Read-only file system", "You can't write to that folder. Choose another.", None),
    (r"HTTP Error 403|Requested format is not available|Unable to extract|nsig|Signature", "The site may have changed. Updating yt-dlp usually fixes this.", "update"),
]


def diagnose(errors):
    """Return (explanation, fix) for the first known problem.

    fix is "cookies", "update" or None.
    """
    text = "\n".join(errors)
    for pattern, explanation, fix in PROBLEMS:
        if re.search(pattern, text, re.I):
            return explanation, fix
    return "Something unexpected went wrong. Updating yt-dlp fixes many problems.", "update"


def error_report(job):
    """What went wrong with a job: plain words first, yt-dlp's message after."""
    sections = [job.title]
    in_playlist = job.playlist.errors if job.playlist else {}
    for index, errors in sorted(in_playlist.items()):
        sections.append(f"✗ {index + 1}. {job.playlist.titles[index]}\n{_explain(errors)}")

    # Errors that don't belong to any one video in a playlist.
    listed = {line for errors in in_playlist.values() for line in errors}
    other = [line for line in job.errors if line not in listed]
    if other:
        sections.append(_explain(other))
    if not job.errors:
        last = "\n".join(f"  {line}" for line in list(job.log)[-8:])
        sections.append(f"yt-dlp gave no error message. Its last lines were:\n{last}")
    return "\n\n".join(sections)


def _explain(errors):
    messages = "\n".join(f"  {_shorten(line)}" for line in dict.fromkeys(errors))
    return f"{diagnose(errors)[0]}\n\nyt-dlp said:\n{messages}"


def _shorten(line):
    # Drop the prefix and yt-dlp's long "how to report a bug" tail.
    return line.removeprefix("ERROR: ").split("; please report")[0].strip()
