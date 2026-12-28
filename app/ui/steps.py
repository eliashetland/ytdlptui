"""The questions of "Create download", in the order they are asked.

Each function gets the CreatePane and returns the prompt to show. Answering
calls pane.answer(what to show, next step).
"""

from pathlib import Path
from typing import Callable, NamedTuple

from ..core import media, space, system
from ..core.command import shown_command
from ..core.config import (
    ARCHIVE_FILE, AUDIO_FORMATS, DOWNLOADS_DIR, LOSSLESS, RESOLUTIONS, VIDEO_FORMATS,
)
from ..core.job import Job
from ..core.timecode import clock
from .prompts import Checklist, Menu, TextInput, VideoLabel, Viewer


def video_label(entry, number=None):
    return VideoLabel(clock(entry.get("duration")), media.title_of(entry),
                      media.channel_of(entry), number)


# --- What to download --------------------------------------------------------


def ask_link(pane):
    link = system.clipboard_link()
    if link in pane.seen_links:
        link = ""
    return TextInput(
        "Paste a link, or type words to search", pane.open_target, value=link,
        placeholder="link or search words",
        note="Found this link on your clipboard. Enter uses it." if link else "",
    )


def ask_scope(pane):
    def chosen(one_video):
        pane.answers["scope"] = "just this video" if one_video else "the playlist"
        pane.look_up(pane.pending_url, one_video)

    return Menu("This video is in a playlist. Download",
                [("Just this video", True), ("The whole playlist", False)], chosen)


def ask_result(pane):
    def chosen(url):
        entry = next(e for e in pane.results if e["url"] == url)
        pane.answers["results"] = media.describe(entry)
        pane.look_up(url, one_video=True)

    return Menu("Which one?", [(video_label(e), e["url"]) for e in pane.results], chosen)


def ask_items(pane):
    draft = pane.draft
    choices = [(video_label(e, n), n) for n, e in enumerate(draft.info["entries"], 1) if e]

    def chosen(ticked):
        draft.items = () if len(ticked) == len(choices) else tuple(sorted(ticked))
        pane.answer(f"{len(ticked)} of {len(choices)}", "type")

    ticked = draft.items or [number for _, number in choices]
    return Checklist("Which items? (all are ticked)", choices, chosen, ticked)


# --- How to download it ------------------------------------------------------


def usual_choices(draft):
    options = draft.options()
    parts = [options.kind, options.format]
    if options.kind == "video":
        parts.append("best" if options.quality == "best" else f"{options.quality}p")
    elif options.quality not in (None, "0"):
        parts.append(f"{options.quality} kbps")
    return ", ".join([*parts, options.folder.name or str(options.folder)])


def ask_type(pane):
    def chosen(kind):
        pane.app.settings.remember(kind=kind)
        pane.answer("video" if kind == "video" else "audio only", "format")

    return Menu("Type", [("Video", "video"), ("Audio only (music, podcasts)", "audio")],
                chosen, current=pane.draft.kind,
                note=f"Press d for your usual: {usual_choices(pane.draft)}")


def ask_format(pane):
    kind = pane.draft.kind
    formats = VIDEO_FORMATS if kind == "video" else AUDIO_FORMATS

    def chosen(name):
        pane.app.settings.remember(**{f"{kind}_format": name})
        pane.answer(name, "folder" if name in LOSSLESS else "quality")

    return Menu("File format", [(f"{name:<6}{use}", name) for name, use in formats.items()],
                chosen, current=pane.draft.format)


def ask_quality(pane):
    return _ask_resolution(pane) if pane.draft.kind == "video" else _ask_bitrate(pane)


def _ask_resolution(pane):
    draft, settings = pane.draft, pane.app.settings
    choices = [("Best available", "best")]
    for height in draft.offered_heights():
        size = media.download_size(draft.video, height) if draft.video else 0
        label = f"{height}p  {RESOLUTIONS[height]}"
        choices.append((f"{label}, about {space.human(size)}" if size else label, str(height)))
    default = draft.default_resolution()

    def chosen(resolution):
        # Accepting a default lowered to fit this video isn't a new preference.
        wanted = settings.get("resolution")
        if not (wanted and default != wanted and resolution == default):
            settings.remember(resolution=resolution)
        draft.resolution = resolution
        pane.answer("best" if resolution == "best" else f"up to {resolution}p", "folder")

    return Menu("Max resolution", choices, chosen, current=default)


def _ask_bitrate(pane):
    def chosen(bitrate):
        pane.app.settings.remember(audio_quality=bitrate)
        pane.answer("best" if bitrate == "0" else f"{bitrate} kbps", "folder")

    choices = [("Best (recommended)", "0")]
    choices += [(f"{bitrate} kbps", bitrate) for bitrate in ("320", "192", "128")]
    return Menu("Audio quality", choices, chosen,
                current=pane.app.settings.get("audio_quality", "0"))


def ask_folder(pane):
    app, last = pane.app, pane.draft.folder

    def use(folder):
        app.settings.remember(folder=str(folder))
        pane.answer(str(folder).replace(str(Path.home()), "~", 1), "confirm")

    def pick():
        folder = system.pick_folder(DOWNLOADS_DIR if DOWNLOADS_DIR.is_dir() else Path.home())
        app.repaint()
        if folder:
            use(folder)
        else:
            app.say("No folder picked.", "yellow")

    def type_path():
        app.show(TextInput("Save to", lambda text: text and use(Path(text).expanduser()),
                           value=str(last)))

    choices = [
        (f"Downloads ({DOWNLOADS_DIR})", lambda: use(DOWNLOADS_DIR)),
        ("Pick in file explorer...", pick),
        ("Type a path...", type_path),
    ]
    if last != DOWNLOADS_DIR:
        choices.insert(0, (f"Same as last time ({last})", lambda: use(last)))
    return Menu("Save to", choices, lambda act: act())


# --- Done --------------------------------------------------------------------


def space_note(pane):
    """(text, style) about the size and the free space, for the last step."""
    sizes = pane.draft.expected_sizes()
    known = [size for size in sizes if size]
    problem = pane.room.problem(known)
    if problem:
        return problem, "red"
    parts = []
    if known:
        about = "About" if len(known) == len(sizes) else "At least"
        parts.append(f"{about} {space.human(sum(known))}")
    if pane.room.target.free is not None:
        parts.append(f"{space.human(pane.room.target.free)} free")
    return " · ".join(parts), "dim"


def ask_confirm(pane):
    app, draft = pane.app, pane.draft
    pane.room = space.Room(draft.folder)

    def add_if_it_fits():
        note, style = space_note(pane)
        if style == "red":
            app.confirm("Add it anyway?", "Yes, add it", add, note)
        else:
            add()

    def add():
        if "archive" in draft.options().extras:
            ARCHIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
        job = Job.from_draft(draft, app.browser)
        app.queue.add(job)
        app.say(f"Added: {job.title}", "green")
        pane.restart()

    def show_command():
        text = shown_command(draft.url, draft.options(), app.browser)
        copied = " (copied to the clipboard)" if system.copy_text(text) else ""
        app.show(Viewer(f"Terminal command{copied}", text))

    return Menu("Ready? Check the extra options below.", [
        ("Add to download queue", add_if_it_fits),
        ("Show the yt-dlp command", show_command),
        ("Start over", pane.restart),
    ], lambda act: act())


class Step(NamedTuple):
    label: str  # Shown in front of the answer.
    ask: Callable


STEPS = {
    "link": Step("Source", ask_link),
    "scope": Step("Download", ask_scope),
    "results": Step("Video", ask_result),
    "items": Step("Items", ask_items),
    "type": Step("Type", ask_type),
    "format": Step("Format", ask_format),
    "quality": Step("Quality", ask_quality),
    "folder": Step("Save to", ask_folder),
    "confirm": Step("Ready", ask_confirm),
}
# Where "d" can fill in the usual choices.
USUAL_STEPS = ("items", "type", "format", "quality", "folder")
