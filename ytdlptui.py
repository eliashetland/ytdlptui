#!/usr/bin/env python3
"""A step-by-step terminal UI for yt-dlp with a download queue."""

import curses
import locale
import os
import queue as events
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

import engine
import jobs
import screen
from screen import Prompt

CREATE, EXTRAS, CURRENT, UPNEXT, FINISHED = range(5)

HELP = """\
HOW IT WORKS
1. In "Create download", paste a link or type words to search YouTube.
2. Answer the questions. Your answers from last time are highlighted.
3. Choose "Add to download queue". It starts at once, or waits its turn.
4. Make the next one while it downloads.

"Extra options" holds things you may or may not need. Set them before you add
the download to the queue.

KEYS
Tab, Shift-Tab   next / previous pane      1-5    jump to a pane
↑↓ or j k        move                      Enter  choose
Space            tick                      a      tick all / none
Esc              back one step, or close a popup
x                cancel the current download (in "Downloading")
x or Delete      remove from the queue (in "Up next")
J / K            move later / earlier (in "Up next")
Enter            open the file or folder, retry, log (in "Finished")
e                see why a download failed (in "Finished")
c                clear the finished list (in "Finished")
n  new download      p  preview the picture (in "Create download")
Mouse            click to pick, scroll to move
u  update yt-dlp     r  forget my defaults     ?  help     q  quit
Ctrl-Q or Ctrl-C quits from anywhere, also while typing.

GOOD TO KNOW
Audio only keeps the sound, for music and podcasts.
Higher resolution is sharper and bigger. 1080p suits most.
Subtitles are stored inside the video; turn them on in your video player.
Sponsor removal cuts paid promotions, using times that viewers submit.
Nothing is overwritten: a taken name gets (2), (3) and so on.
Quitting stops the current download and forgets the queue. It also deletes
half-finished files. "Try again" can continue them only before you quit.
"""

TOGGLES = ("cover", "chapters", "sponsors", "archive")
EXPLANATIONS = {
    "chapters": "Also saves each chapter separately, e.g. songs.",
    "archive": "Skips what you got before with this on.",
    "subtitles": "Stored in the video. Turn them on in your player.",
    "cover": "The thumbnail becomes the file's cover picture.",
    "sponsors": "Cuts paid promotions out of YouTube videos.",
    "clip": "Only download a part, from one time to another.",
    "browser": "For videos that require you to be signed in.",
}


class App:
    def __init__(self, win):
        self.win = win
        self.prefs = engine.load_settings()
        self.queue = jobs.Queue()
        self.events = events.Queue()  # Results from background threads.
        self.focus = CREATE
        self.cursors = {EXTRAS: 0, UPNEXT: 0, FINISHED: 0}
        self.popup = None
        self.message, self.message_style, self.message_until = "", "normal", 0
        self.browser = None
        self.lookups = 0
        self.seen_links = set()
        self.quitting = False
        self.frame = 0
        self.size = None
        self.boxes, self.lists, self.popup_box = {}, {}, (0, 0, 0, 0)
        self.restart()

    def say(self, text, style="normal", seconds=8):
        self.message, self.message_style = text, style
        self.message_until = time.time() + seconds

    def background(self, work, then):
        """Run work() in a thread, then then(result) on the screen's thread."""

        def run():
            result = work()
            self.events.put(lambda: then(result))

        threading.Thread(target=run, daemon=True).start()

    # --- The current draft ---------------------------------------------------

    def restart(self):
        """Begin a new download."""
        self.lookups += 1
        self.url, self.info, self.results, self.pending_url = None, None, [], None
        self.items, self.clip = "", None
        self.stack, self.answers = [], {}
        self.goto("link")

    @property
    def is_playlist(self):
        return bool(self.info) and self.info.get("_type") == "playlist"

    @property
    def video(self):
        return None if self.is_playlist else self.info

    def offered_heights(self):
        heights = engine.available_heights(self.video) if self.video else []
        return heights, [h for h in engine.RESOLUTIONS if not heights or h <= heights[0]]

    def subtitle_options(self):
        choices = engine.subtitle_choices(self.video)
        wanted = self.prefs.get("subtitles")
        if self.video is None and wanted not in (None, "none", "en.*", "all"):
            choices.append((wanted, (wanted, True)))
        return choices

    def kind_and_format(self):
        kind = self.prefs.get("kind", "video")
        return kind, self.prefs.get(f"{kind}_format", "mp4" if kind == "video" else "mp3")

    def default_resolution(self):
        heights, offered = self.offered_heights()
        wanted = self.prefs.get("resolution", "1080")
        if heights and heights[0] < 480:
            return "best"
        if wanted != "best" and offered and int(wanted) > offered[0]:
            return str(offered[0])
        return wanted

    def unavailable(self, key):
        """Why an extra can't be used right now, or an empty string."""
        kind, fmt = self.kind_and_format()
        if key == "subtitles" and kind == "audio":
            return "video only"
        if key == "chapters":
            if self.clip:
                return "not with a part"
            if self.video and not self.video.get("chapters"):
                return "this video has none"
        if key == "cover" and fmt in engine.NO_COVER_ART:
            return f"not possible in {fmt}"
        if key == "sponsors":
            if self.clip:
                return "not with a part"
            if self.info and "youtu" not in (self.info.get("extractor") or "").lower():
                return "YouTube only"
        if key == "clip":
            if not self.video:
                return "pick one video first"
            if self.video.get("is_live"):
                return "not for live streams"
        return ""

    def chosen_subtitles(self):
        wanted = self.prefs.get("subtitles")
        return next((v for _, v in self.subtitle_options() if v[0] == wanted), None)

    def is_on(self, key):
        return key in self.prefs.get("extras", [])

    def options(self):
        """What would be downloaded now."""
        kind, fmt = self.kind_and_format()
        quality, subtitles = None, None
        if kind == "video":
            quality = self.default_resolution()
            subtitles = self.chosen_subtitles()
        elif fmt not in engine.LOSSLESS:
            quality = self.prefs.get("audio_quality", "0")
        extras = {
            key for key in TOGGLES
            if self.is_on(key) and not self.unavailable(key)
        }
        return {
            "playlist": self.is_playlist,
            "items": self.items,
            "kind": kind,
            "format": fmt,
            "quality": quality,
            "subtitles": subtitles,
            "extras": extras,
            "clip": self.clip,
            "folder": Path(self.prefs.get("folder") or engine.DEFAULT_DIR),
        }

    def set_default(self, **values):
        """Remember something the user explicitly picked."""
        self.prefs.update(values)
        engine.save_settings(self.prefs)

    # --- Steps ---------------------------------------------------------------

    def goto(self, name):
        self.stack.append(name)
        self.prompt = getattr(self, f"step_{name}")()

    def back(self):
        if self.prompt.kind == "loading":
            self.lookups += 1  # Ignore the answer when it arrives.
        elif len(self.stack) > 1:
            self.stack.pop()
        self.answers.pop(self.stack[-1], None)
        self.prompt = getattr(self, f"step_{self.stack[-1]}")()

    def answer(self, label, next_step):
        self.answers[self.stack[-1]] = label
        self.goto(next_step)

    def step_link(self):
        link = engine.clipboard_link()
        if link in self.seen_links:
            link = ""
        note = "Found this link on your clipboard. Enter uses it." if link else ""
        return Prompt("text", "Paste a link, or type words to search", self.got_link,
                      value=link, note=note, placeholder="link or search words")

    def got_link(self, text):
        if not text:
            return
        if text == "?":
            self.show_help()
            return
        self.seen_links.add(text)
        url = engine.as_url(text)
        if not url:
            self.look_up(f"ytsearch15:{text}", False, search=text)
        elif engine.is_video_in_playlist(url):
            self.pending_url = url
            self.answer(url, "scope")
        else:
            self.answers["link"] = url
            self.look_up(url, False)

    def columns(self, entry, number=None):
        title = entry.get("title")
        if not title and entry.get("ie_key") == "Youtube":
            title = "(private or unavailable video)"
        return screen.Columns(
            engine.clock(entry.get("duration")), title or entry.get("url") or "Untitled",
            entry.get("channel") or entry.get("uploader") or "", number,
        )

    # --- Preview -------------------------------------------------------------

    def highlighted_video(self):
        """The video a preview would show, or None."""
        prompt, step = self.prompt, self.stack[-1]
        if prompt.kind == "loading" or step == "link":
            return None
        if step == "results":
            url = prompt.options[prompt.cursor][1]
            return next((e for e in self.results if e["url"] == url), None)
        if step == "items":
            return self.info["entries"][prompt.options[prompt.cursor][1] - 1]
        return self.info

    def preview(self):
        video = self.highlighted_video()
        address = video and engine.thumbnail_url(video)
        if not address:
            self.say("There is no picture for this one.", "yellow")
            return

        def shown(path):
            if not path or not engine.preview(path):
                self.say("Could not show the picture.", "yellow")

        self.say("Fetching the picture...", "cyan", 3)
        self.background(lambda: engine.fetch_thumbnail(address), shown)

    # --- Starting over -------------------------------------------------------

    def new_download(self):
        def start():
            self.focus = CREATE
            self.restart()

        if len(self.stack) > 1:
            self.confirm("Drop the download you're setting up and start a new one?",
                         "Yes, start a new one", start)
        else:
            start()

    # --- Mouse ---------------------------------------------------------------

    def mouse(self):
        try:
            _, mx, my, _, state = curses.getmouse()
        except curses.error:
            return
        down = getattr(curses, "BUTTON5_PRESSED", 0) | curses.REPORT_MOUSE_POSITION | 0x200000
        if state & curses.BUTTON4_PRESSED:
            self.scroll("up", my, mx)
        elif state & down:
            self.scroll("down", my, mx)
        elif state & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
            self.click(my, mx)

    def pane_at(self, my, mx):
        for pane, (y, x, h, w) in self.boxes.items():
            if y <= my < y + h and x <= mx < x + w:
                return pane
        return None

    def scroll(self, key, my, mx):
        if self.popup:
            if not self.popup.typing:
                self.popup.key(key)
            return
        pane = self.pane_at(my, mx)
        if pane == CREATE:
            if self.prompt.kind in ("menu", "checks"):
                self.prompt.key(key)
        elif pane == EXTRAS:
            self.cursors[EXTRAS] = screen.move(self.cursors[EXTRAS], key, len(self.extra_rows()))
        elif pane == UPNEXT:
            self.queue_key(key)
        elif pane == FINISHED:
            self.finished_key(key)

    def click(self, my, mx):
        if self.popup:
            y, x, h, w = self.popup_box
            if y <= my < y + h and x <= mx < x + w:
                self.popup.click(my, mx)
            else:
                self.popup = None
            return
        pane = self.pane_at(my, mx)
        if pane is None:
            return
        self.focus = pane
        if pane == CREATE:
            self.prompt.click(my, mx)
        elif pane in self.lists:
            y, height, top, count = self.lists[pane]
            index = top + my - y
            if y <= my < y + height and 0 <= index < count:
                self.cursors[pane] = index
                if pane == EXTRAS:
                    self.edit_extra(self.extra_rows()[index][0])
                elif pane == FINISHED:
                    self.finished_key("enter")

    def step_scope(self):
        def chosen(one):
            self.answers["scope"] = "just this video" if one else "the playlist"
            self.look_up(self.pending_url, one)

        return Prompt("menu", "This video is in a playlist. Download", chosen,
                      [("Just this video", True), ("The whole playlist", False)])

    def step_results(self):
        def chosen(url):
            self.answers["results"] = next(
                engine.describe(e).strip() for e in self.results if e["url"] == url
            )
            self.look_up(url, True)

        return Prompt("menu", "Which one?", chosen,
                      [(self.columns(e), e["url"]) for e in self.results])

    def look_up(self, url, one_video, search=None):
        self.lookups += 1
        number = self.lookups
        title = f"Searching for {search}" if search else "Looking it up"
        self.prompt = Prompt("loading", title)
        browser = self.browser

        def done(result):
            if number == self.lookups:
                self.looked_up(url, one_video, search, *result)

        self.background(lambda: engine.fetch_info(url, one_video, browser), done)

    def looked_up(self, url, one_video, search, info, errors):
        # Put the previous question back in case we stay on it.
        self.prompt = getattr(self, f"step_{self.stack[-1]}")()
        if not info:
            self.lookup_failed(url, one_video, search, errors)
        elif search:
            self.results = [e for e in info.get("entries") or [] if e.get("url")]
            if not self.results:
                self.say("Nothing found. Try other words.", "yellow")
                return
            self.answers["link"] = f"search: {search}"
            self.goto("results")
        else:
            entries = info.get("entries")
            if info.get("_type") == "playlist" and not entries:
                self.say("That playlist is empty.", "yellow")
                return
            self.url, self.info, self.items, self.clip = url, info, "", None
            several = self.is_playlist and len(entries) > 1
            self.goto("items" if several else "type")

    def lookup_failed(self, url, one_video, search, errors):
        explanation, fix = engine.diagnose(errors)
        choices = [("Try again", "retry"), ("Close", "close")]
        if fix == "cookies":
            choices.insert(0, ("Use my browser's sign-in and try again", "cookies"))
        if fix == "update":
            choices.insert(1, ("Update yt-dlp", "update"))

        def chosen(how):
            self.popup = None
            if how == "retry":
                self.look_up(url, one_video, search)
            elif how == "update":
                self.update_ytdlp()
            elif how == "cookies":
                self.choose_browser(lambda: self.look_up(url, one_video, search))

        note = "\n".join([explanation, *errors[-2:]])
        self.popup = Prompt("menu", "Something went wrong", chosen, choices, note=note[:400])

    def step_items(self):
        entries = self.info["entries"]
        choices = [(self.columns(e, n), n) for n, e in enumerate(entries, 1) if e]

        def chosen(ticked):
            every = len(ticked) == len(choices)
            self.items = "" if every else ",".join(map(str, sorted(ticked)))
            self.answer(f"{len(ticked)} of {len(choices)}", "type")

        ticked = (
            {int(n) for n in self.items.split(",")} if self.items
            else {value for _, value in choices}
        )
        return Prompt("checks", "Which items? (all are ticked)", chosen, choices, ticked=ticked)

    def step_type(self):
        def chosen(kind):
            self.set_default(kind=kind)
            self.answer("video" if kind == "video" else "audio only", "format")

        return Prompt("menu", "Type", chosen,
                      [("Video", "video"), ("Audio only (music, podcasts)", "audio")],
                      current=self.prefs.get("kind", "video"))

    def step_format(self):
        kind, fmt = self.kind_and_format()
        formats = engine.VIDEO_FORMATS if kind == "video" else engine.AUDIO_FORMATS

        def chosen(name):
            self.set_default(**{f"{kind}_format": name})
            lossless = kind == "audio" and name in engine.LOSSLESS
            self.answer(name, "folder" if lossless else "quality")

        return Prompt("menu", "File format", chosen,
                      [(f"{name:<6}{text}", name) for name, text in formats.items()],
                      current=fmt)

    def step_quality(self):
        if self.kind_and_format()[0] == "audio":
            choices = [("Best (recommended)", "0")]
            choices += [(f"{k} kbps", k) for k in ("320", "192", "128")]

            def chosen_audio(value):
                self.set_default(audio_quality=value)
                self.answer("best" if value == "0" else f"{value} kbps", "folder")

            return Prompt("menu", "Audio quality", chosen_audio, choices,
                          current=self.prefs.get("audio_quality", "0"))

        heights, offered = self.offered_heights()
        choices = [("Best available", "best")]
        for h in offered:
            size = engine.rough_size(self.video, h) if h in heights else ""
            label = f"{h}p  {engine.RESOLUTIONS[h]}" + (f", {size}" if size else "")
            choices.append((label, str(h)))
        default = self.default_resolution()

        def chosen(value):
            # Accepting a default lowered to fit this video isn't a new preference.
            wanted = self.prefs.get("resolution")
            if not (wanted and default != wanted and value == default):
                self.set_default(resolution=value)
            self.picked_quality = value
            self.answer("best" if value == "best" else f"up to {value}p", "folder")

        return Prompt("menu", "Max resolution", chosen, choices, current=default)

    def step_folder(self):
        current = Path(self.prefs.get("folder") or engine.DEFAULT_DIR)
        choices = [(f"Downloads ({engine.DEFAULT_DIR})", "default")]
        if current != engine.DEFAULT_DIR:
            choices.insert(0, (f"Same as last time ({current})", "keep"))
        choices += [("Pick in file explorer...", "pick"), ("Type a path...", "type")]

        def use(folder):
            self.set_default(folder=str(folder))
            self.answer(str(folder).replace(str(Path.home()), "~", 1), "confirm")

        def typed(text):
            if text:
                self.popup = None
                use(Path(text).expanduser())

        def chosen(how):
            if how == "keep":
                use(current)
            elif how == "default":
                use(engine.DEFAULT_DIR)
            elif how == "type":
                self.popup = Prompt("text", "Save to", typed, value=str(current))
            else:
                start = engine.DEFAULT_DIR if engine.DEFAULT_DIR.is_dir() else Path.home()
                folder = engine.pick_folder(start)
                self.win.clear()
                if folder:
                    use(folder)
                else:
                    self.say("No folder picked.", "yellow")

        return Prompt("menu", "Save to", chosen, choices)

    def step_confirm(self):
        def chosen(how):
            if how == "add":
                self.add_job()
            elif how == "command":
                args = engine.build_args(self.draft_options(), self.browser)
                command = engine.command_line(self.url, args)
                copied = " (copied to the clipboard)" if engine.copy_text(command) else ""
                self.popup = Prompt("view", f"Terminal command{copied}",
                                    options=[(command, None)])
            else:
                self.restart()

        return Prompt("menu", "Ready? Check the extra options below.", chosen,
                      [("Add to download queue", "add"),
                       ("Show the yt-dlp command", "command"),
                       ("Start over", "over")])

    def draft_options(self):
        opts = self.options()
        if opts["kind"] == "video":
            opts["quality"] = self.picked_quality
        return opts

    def add_job(self):
        opts = self.draft_options()
        title = self.info.get("title") or self.url
        items = []
        if opts["playlist"]:
            entries = self.info["entries"]
            numbers = (
                [int(n) for n in opts["items"].split(",")] if opts["items"]
                else range(1, len(entries) + 1)
            )
            items = [
                (entries[n - 1] or {}).get("title") or f"Video {n}" for n in numbers
            ]
            title = f"{title} ({len(items)} items)"
        if "archive" in opts["extras"]:
            engine.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        length = None
        if self.clip:
            start, end = self.clip
            end = end or self.info.get("duration")
            length = end - start if end else None
        staging = engine.staging_folder(self.url, opts)
        self.queue.add(jobs.Job(
            title, engine.download_command(self.url, opts, self.browser, staging),
            staging=staging,
            folder=opts["folder"], url=self.url, opts=opts,
            browser=self.browser, clip_length=length, items=items,
        ))
        self.say(f"Added: {title}", "green")
        self.restart()

    # --- Extra options -------------------------------------------------------

    def extra_rows(self):
        subtitles = self.options()["subtitles"]
        clip = "off"
        if self.clip:
            start, end = self.clip
            clip = f"{engine.clock(start) or '0:00'} to {engine.clock(end) or 'the end'}"
        def box(key):
            return "● on" if self.is_on(key) else "○ off"

        values = [
            ("subtitles", "Subtitles", subtitles[0] if subtitles else "none"),
            ("cover", "Cover art", box("cover")),
            ("sponsors", "Remove sponsors", box("sponsors")),
            ("clip", "Only a part", clip),
            ("chapters", "Split by chapter", box("chapters")),
            ("archive", "Only new videos", box("archive")),
            ("browser", "Browser sign-in", self.browser.title() if self.browser else "off"),
        ]
        result = []
        for key, label, value in values:
            reason = self.unavailable(key)
            if reason:
                result.append((key, [(f"{label:<17}", "dim"), (reason, "dim")]))
            else:
                shade = ("green" if value.startswith("●")
                         else "dim" if value in ("○ off", "off", "none") else "bold")
                result.append((key, [(f"{label:<17}", "cyan"), (value, shade)]))
        return result

    def edit_extra(self, key):
        reason = self.unavailable(key)
        if reason:
            self.say(f"Not available: {reason}.", "yellow")
        elif key in TOGGLES:
            self.set_default(extras=sorted(set(self.prefs.get("extras", [])) ^ {key}))
        elif key == "subtitles":
            self.edit_subtitles()
        elif key == "clip":
            self.edit_clip()
        else:
            self.choose_browser()

    def edit_subtitles(self):
        choices = [("No subtitles", "none"), *self.subtitle_options()]
        if self.video is None:
            choices.append(("Another language...", "other"))

        def typed(code):
            self.popup = None
            if code:
                self.set_default(subtitles=f"{code}.*")

        def chosen(value):
            self.popup = None
            if value == "other":
                self.popup = Prompt("text", "Language code", typed,
                                    placeholder="es, fr, de, no ...")
            else:
                self.set_default(subtitles=value if value == "none" else value[0])

        note = "This video has no subtitles." if self.video and len(choices) == 1 else ""
        current = self.options()["subtitles"] or "none"
        self.popup = Prompt("menu", "Subtitles", chosen, choices, current=current, note=note)

    def edit_clip(self):
        duration = self.video.get("duration")

        def check(text):
            if not text:
                return None
            seconds = engine.parse_time(text)
            if seconds is None:
                return "Write it like 90, 1:30 or 1:02:03"
            if duration and seconds > duration:
                return f"The video is only {engine.clock(duration)} long"
            return None

        def got_start(text):
            start = engine.parse_time(text) or 0

            def check_end(end_text):
                problem = check(end_text)
                if not problem and end_text and engine.parse_time(end_text) <= start:
                    return "The end must be after the start."
                return problem

            def got_end(end_text):
                self.popup = None
                end = engine.parse_time(end_text) if end_text else None
                if start or end:
                    self.clip = (start, end)

            self.popup = Prompt("text", "End at", got_end, check=check_end,
                                placeholder="empty = the end")

        def ask_start():
            self.popup = Prompt("text", "Start at", got_start, check=check,
                                placeholder="empty = the beginning")

        def chosen(how):
            self.popup = None
            if how == "remove":
                self.clip = None
            else:
                ask_start()

        if self.clip:
            self.popup = Prompt("menu", "Only a part", chosen,
                                [("Change the times", "change"),
                                 ("Download the whole video", "remove")])
        else:
            ask_start()

    def choose_browser(self, then=None):
        def chosen(browser):
            self.popup = None
            self.browser = browser or None
            if then and browser:
                then()

        choices = [("Don't use it", "")] + [(b.title(), b) for b in engine.browsers()]
        self.popup = Prompt(
            "menu", "Which browser are you signed in with?", chosen, choices,
            current=self.browser or "",
            note="yt-dlp reads that browser's cookies on this computer and sends the "
                 "site's own cookies back to that site.",
        )

    # --- Queue actions -------------------------------------------------------

    def confirm(self, title, yes, then, note=""):
        def chosen(sure):
            self.popup = None
            if sure:
                then()

        self.popup = Prompt("menu", title, chosen, [("No", False), (yes, True)], note=note)

    def update_ytdlp(self):
        def add():
            self.queue.add(jobs.Job("Update yt-dlp", engine.update_command()))
            self.say("The update is in the queue.", "green")

        self.confirm("Update yt-dlp?", "Yes, update", add,
                     "It runs in the queue, after the downloads ahead of it.")

    def error_report(self, job):
        """What went wrong, plain words first and yt-dlp's own message after."""

        def clean(line):
            # Drop the prefix and yt-dlp's long "how to report a bug" tail.
            return line.removeprefix("ERROR: ").split("; please report")[0].strip()

        def part(errors):
            messages = "\n".join(f"  {clean(e)}" for e in dict.fromkeys(errors))
            return f"{engine.diagnose(errors)[0]}\n\nyt-dlp said:\n{messages}"

        sections = [job.title]
        for index, errors in sorted(job.item_errors.items()):
            sections.append(f"✗ {index + 1}. {job.items[index]}\n{part(errors)}")
        # Errors that don't belong to any one video in a playlist.
        by_item = {e for errors in job.item_errors.values() for e in errors}
        other = [e for e in job.errors if e not in by_item]
        if other:
            sections.append(part(other))
        if not job.errors:
            last = "\n".join(f"  {line}" for line in list(job.log)[-8:])
            sections.append(f"yt-dlp gave no error message. Its last lines were:\n{last}")
        return "\n\n".join(sections)

    def show_error(self, job):
        self.popup = Prompt("view", "What went wrong",
                            options=[(self.error_report(job), None)])

    def finished_menu(self, job):
        choices = [("Show the log", "log")] if job.log else []
        if job.opts:
            choices.insert(0, ("Open the folder", "open"))
        if job.files:
            several = len(job.files) > 1
            choices.insert(0, ("Open a file..." if several else "Open the file", "file"))
            choices.insert(1, ("Open with...", "with"))
        note = ""
        if job.status != "done":
            choices.append(("Try again", "retry"))
            if job.url:
                choices.append(("Try again with my browser's sign-in", "cookies"))
                choices.append(("Update yt-dlp", "update"))
            if job.status == "failed":
                note = engine.diagnose(job.errors)[0]
        choices.append(("Remove from the list", "remove"))
        if job.status == "failed":
            choices.insert(0, ("See the error", "error"))

        def retry_signed_in():
            job.browser = self.browser
            job.command = engine.download_command(job.url, job.opts, self.browser, job.staging)
            self.queue.retry(job)

        def chosen(how):
            self.popup = None
            if how == "error":
                self.show_error(job)
            elif how in ("file", "with"):
                action = self.open_file if how == "file" else self.open_file_with
                if len(job.files) > 1:
                    self.pick_file(job, action)
                else:
                    action(job.files[0])
            elif how == "open":
                folder = Path(job.files[-1]).parent if job.files else job.folder
                if not engine.open_path(folder):
                    self.say(f"The files are in {folder}", "yellow")
            elif how == "log":
                lines = [*job.log, *(f"Saved: {name}" for name in job.files)]
                self.popup = Prompt("view", "Log", options=[(l, None) for l in lines])
            elif how == "retry":
                self.queue.retry(job)
            elif how == "cookies":
                self.choose_browser(retry_signed_in)
            elif how == "update":
                self.update_ytdlp()
            elif how == "remove":
                self.queue.remove(job)

        self.popup = Prompt("menu", job.title, chosen, choices, note=note)

    def open_file(self, name):
        """Open a downloaded file in the system's default app."""
        if not Path(name).exists():
            self.say("That file has been moved or deleted.", "yellow")
        elif not engine.open_path(name):
            self.say(f"Could not open {name}", "yellow")

    def open_file_with(self, name):
        """Open a downloaded file in an app the user chooses."""
        if not Path(name).exists():
            self.say("That file has been moved or deleted.", "yellow")
        elif sys.platform in ("darwin", "win32"):
            if not engine.open_with(name):
                self.say(f"Could not open {name}", "yellow")
            self.size = None  # Repaint after the system dialog.
        else:
            def typed(program):
                self.popup = None
                if program and not engine.run_with(program, name):
                    self.say(f"Could not start {program}", "yellow")

            self.popup = Prompt("text", "Open with which program?", typed,
                                placeholder="vlc, mpv ...")

    def pick_file(self, job, action):
        def chosen(name):
            self.popup = None
            action(name)

        self.popup = Prompt("menu", "Which file?", chosen,
                            [(Path(name).name, name) for name in job.files])

    def show_help(self):
        self.popup = Prompt("view", "Help", options=[(HELP, None)])

    def forget(self):
        def do():
            self.prefs.clear()
            engine.SETTINGS_FILE.unlink(missing_ok=True)
            self.say("Forgot your defaults.", "cyan")

        self.confirm("Forget your remembered choices?", "Yes, forget them", do)

    def quit(self):
        busy = self.queue.running() or self.queue.waiting()
        if not busy:
            self.quitting = True
            return

        def do():
            self.quitting = True

        self.confirm("Downloads are not finished. Quit anyway?", "Yes, stop them and quit", do,
                     "Half-finished files are deleted.")

    # --- Keys ----------------------------------------------------------------

    def handle(self, key):
        if key == "mouse":
            self.mouse()
            return
        if key in ("ctrl-c", "ctrl-q"):
            if self.popup and self.popup.title.startswith("Downloads are not"):
                self.quitting = True  # Pressed twice.
            else:
                self.quit()
            return
        if self.popup:
            if key == "esc" or (key == "q" and not self.popup.typing):
                self.popup = None
            else:
                self.popup.key(key)
            return
        if key in ("tab", "btab"):
            self.focus = (self.focus + (1 if key == "tab" else -1)) % 5
            return

        typing = self.focus == CREATE and self.prompt.typing
        if not typing:
            if key in "12345" and len(key) == 1:
                self.focus = int(key) - 1
                return
            if key == "p" and self.focus == CREATE:
                self.preview()
                return
            actions = {"q": self.quit, "?": self.show_help, "n": self.new_download,
                       "u": self.update_ytdlp, "r": self.forget}
            if key in actions:
                actions[key]()
                return

        if self.focus == CREATE:
            if key == "esc":
                self.back()
            else:
                self.prompt.key(key)
        elif key == "esc":
            self.focus = CREATE
        elif self.focus == EXTRAS:
            rows = self.extra_rows()
            if key in ("enter", " "):
                self.edit_extra(rows[self.cursors[EXTRAS]][0])
            else:
                self.cursors[EXTRAS] = screen.move(self.cursors[EXTRAS], key, len(rows))
        elif self.focus == CURRENT:
            job = self.queue.running()
            if key == "x" and job:
                self.confirm("Cancel this download?", "Yes, cancel it", self.queue.cancel,
                             job.title)
        elif self.focus == UPNEXT:
            self.queue_key(key)
        else:
            self.finished_key(key)

    def queue_key(self, key):
        waiting = self.queue.waiting()
        if not waiting:
            return
        cursor = min(self.cursors[UPNEXT], len(waiting) - 1)
        if key in ("x", "delete"):
            self.queue.remove(waiting[cursor])
        elif key in ("J", "K"):
            step = 1 if key == "J" else -1
            self.queue.move(waiting[cursor], step)
            cursor = max(0, min(len(waiting) - 1, cursor + step))
        else:
            cursor = screen.move(cursor, key, len(waiting))
        self.cursors[UPNEXT] = cursor

    def finished_key(self, key):
        finished = self.queue.finished()
        if key == "c":
            self.queue.clear_finished()
        elif finished:
            cursor = min(self.cursors[FINISHED], len(finished) - 1)
            if key == "e" and finished[cursor].status == "failed":
                self.show_error(finished[cursor])
            elif key == "enter":
                self.finished_menu(finished[cursor])
            self.cursors[FINISHED] = screen.move(cursor, key, len(finished))

    # --- Drawing -------------------------------------------------------------

    def draw(self):
        win = self.win
        height, width = win.getmaxyx()
        if (height, width) != self.size:
            self.size = (height, width)
            win.clear()  # Repaint every cell, not just what curses thinks changed.
        else:
            win.erase()
        if height < 24 or width < 72:
            screen.put(win, 0, 0, "Make the window bigger (at least 72 x 24).", width - 1)
            screen.put(win, 1, 0, "Ctrl-Q quits.", width - 1)
            win.refresh()
            return
        self.draw_header(width)
        body = height - 5  # Header, a blank line, messages and keys.
        left, right = width // 2, width - width // 2
        extras_h = max(8, min(len(self.extra_rows()) + 3, body - 16))
        create_h = body - extras_h
        self.lists = {}
        self.boxes = {CREATE: (3, 0, create_h, left), EXTRAS: (3 + create_h, 0, extras_h, left)}
        self.draw_create(3, 0, create_h, left)
        self.draw_extras(3 + create_h, 0, extras_h, left)
        job = self.queue.running()
        current_h = 6
        if job and job.items:  # Room for a line per video.
            current_h = max(8, min(len(job.items) + 6, body * 2 // 3))
        queue_h = (body - current_h) // 2
        self.boxes.update({
            CURRENT: (3, left, current_h, right),
            UPNEXT: (3 + current_h, left, queue_h, right),
            FINISHED: (3 + current_h + queue_h, left, body - current_h - queue_h, right),
        })
        self.draw_current(3, left, current_h, right)
        self.draw_upnext(3 + current_h, left, queue_h, right)
        self.draw_finished(3 + current_h + queue_h, left, body - current_h - queue_h, right)

        if time.time() < self.message_until:
            screen.put(win, height - 2, 1, self.message, width - 2, self.message_style)
        parts = []
        for key, label in self.hints():
            parts += [(f" {key} ", "key"), (f"{label}   ", "dim")]
        screen.segments(win, height - 1, 0, parts, width - 1)
        if self.popup:
            self.draw_popup(height, width)
        win.refresh()

    def hints(self):
        extra = {
            CREATE: [("↑↓", "move"), ("Enter", "choose"), ("Esc", "back"), ("p", "preview")],
            EXTRAS: [("↑↓", "move"), ("Enter", "change")],
            CURRENT: [("x", "cancel")],
            UPNEXT: [("x", "remove"), ("J/K", "reorder")],
            FINISHED: [("Enter", "options"), ("e", "error"), ("c", "clear")],
        }[self.focus]
        typing = self.focus == CREATE and self.prompt.typing and not self.popup
        quit_hint = [("Ctrl-Q", "quit")] if typing else [("?", "help"), ("q", "quit")]
        new = [] if typing else [("n", "new")]
        return [*extra, *new, ("Tab", "next"), *quit_hint]

    def draw_header(self, width):
        """A small two-row logo on the left, status on the right."""
        screen.segments(self.win, 0, 1, [("█▄█ ▀█▀ ", "failed"), ("█▀▄ █   █▀█", "bold")], width - 2)
        screen.segments(self.win, 1, 1, [(" █   █  ", "failed"), ("█▄▀ █▄▄ █▀▀", "bold")], width - 2)

        running, waiting = self.queue.running(), len(self.queue.waiting())
        finished = self.queue.finished()
        failed = sum(job.status == "failed" for job in finished)
        parts = [(" ● downloading ", "green")] if running else []
        if waiting:
            parts.append((f"· {waiting} queued ", "cyan"))
        if len(finished) > failed:
            parts.append((f"· {len(finished) - failed} done ", "normal"))
        if failed:
            parts.append((f"· {failed} failed ", "red"))
        size = sum(screen.width_of(text) for text, _ in parts)
        screen.segments(self.win, 1, width - size - 1, parts, size)

    def draw_create(self, y, x, h, w):
        focused = self.focus == CREATE
        screen.box(self.win, y, x, h, w, "[1] Create download", focused, self.prompt.hint())
        row, inner = y + 1, w - 4
        names = {"link": "Source", "scope": "Download", "results": "Video", "items": "Items",
                 "type": "Type", "format": "Format", "quality": "Quality", "folder": "Save to"}
        for name in self.stack[:-1]:
            if name in self.answers:
                screen.segments(self.win, row, x + 2, [
                    ("✓ ", "green"), (f"{names[name]:<10}", "cyan"),
                    (self.answers[name], "normal")], inner)
                row += 1
        if self.info and self.stack[-1] not in ("link", "results"):
            row += 1
            screen.put(self.win, row, x + 2, self.info.get("title") or self.url, inner, "bold")
            details = [self.info.get("channel") or self.info.get("uploader"),
                       engine.clock(self.info.get("duration"))]
            screen.put(self.win, row + 1, x + 2, " · ".join(d for d in details if d),
                       inner, "dim")
            row += 2
        if y + 1 < row < y + h - 7:
            screen.put(self.win, row, x + 2, "─" * inner, inner, "frame")
            row += 1
        row = min(row, y + h - 7)  # Always leave room for the question.
        for line in range(row, y + h - 1):
            screen.put(self.win, line, x + 1, " " * (w - 2), w - 2)
        self.prompt.draw(self.win, row, x + 2, y + h - 1 - row, inner,
                         focused and not self.popup, self.frame)

    def draw_extras(self, y, x, h, w):
        focused = self.focus == EXTRAS
        rows = self.extra_rows()
        hint = "↑↓ for more" if len(rows) > h - 3 else "optional"
        screen.box(self.win, y, x, h, w, "[2] Extra options", focused, hint)
        cursor = self.cursors[EXTRAS]
        top = screen.rows(self.win, y + 1, x + 2, h - 3, w - 4, [r for _, r in rows],
                          cursor, focused)
        self.lists[EXTRAS] = (y + 1, h - 3, top, len(rows))
        if focused:
            screen.put(self.win, y + h - 2, x + 2, EXPLANATIONS[rows[cursor][0]], w - 4, "dim")

    def draw_current(self, y, x, h, w):
        screen.box(self.win, y, x, h, w, "[3] Downloading", self.focus == CURRENT)
        job, inner = self.queue.running(), w - 4
        if not job:
            screen.center(self.win, y + h // 2, x + 2, inner, "Nothing is downloading")
            return
        screen.put(self.win, y + 1, x + 2, job.title, inner, "bold")
        if job.items:
            self.draw_playlist(job, y, x, h, inner)
            return
        self.draw_bar(y + 2, x + 2, job.percent, inner, done=bool(job.files))
        screen.put(self.win, y + 3, x + 2, job.detail, inner, "yellow")

    def draw_bar(self, y, x, percent, width, done=False):
        """Says "done" only when the file is ready, never 100% before that."""
        size = max(10, width - 8)
        before, filled, label = 0, 0, ""
        if done:
            filled, label = size, " done"
        elif percent is None:
            # Unknown progress: a block that moves back and forth.
            before = abs(self.frame % (2 * (size - 4)) - (size - 4))
            filled = 4
        else:
            shown = min(int(percent), 99)  # Cut off, not rounded up.
            filled = shown * size // 100
            label = f" {shown:3d}%"
        screen.segments(self.win, y, x, [
            ("█" * before, "track"),
            ("█" * filled, "fill"),
            ("█" * (size - before - filled), "track"),
            (label, "bold"),
        ], width)

    def draw_playlist(self, job, y, x, h, inner):
        """A big bar for the whole playlist, then a small one for each video."""
        self.draw_bar(y + 2, x + 2, job.overall, inner,
                      done=all(state == "done" for state in job.states))
        summary = f"{job.states.count('done')} of {len(job.items)} done"
        if "failed" in job.states:
            summary += f", {job.states.count('failed')} failed"
        screen.put(self.win, y + 3, x + 2, f"{summary} · {job.detail}", inner, "yellow")

        size = max(8, inner // 4)
        name_width = inner - size - 8
        lines = []
        for number, (title, state, percent) in enumerate(
            zip(job.items, job.states, job.percents), 1
        ):
            name = screen.fit(f"{number:>3}. {title}", name_width)
            name += " " * (name_width - sum(map(screen.char_width, name)))
            done = int(percent / 100 * size)
            color = {"failed": "red", "waiting": "dim"}.get(state, "green")
            label = {"done": "done", "failed": "fail", "waiting": ""}.get(
                state, f"{min(int(percent), 99):3d}%")
            lines.append([
                (name + " ", "bold" if state == "active" else "normal"),
                ("▆" * done, "failed" if state == "failed" else "fill"),
                ("▆" * (size - done), "failed" if state == "failed" else "track"),
                (f" {label}", color),
            ])
        # Scrolls by itself to keep the current video in view.
        screen.rows(self.win, y + 4, x + 2, h - 5, inner, lines, job.current or 0)

    def draw_upnext(self, y, x, h, w):
        focused = self.focus == UPNEXT
        waiting = self.queue.waiting()
        screen.box(self.win, y, x, h, w, f"[4] Up next ({len(waiting)})", focused)
        if not waiting:
            screen.center(self.win, y + h // 2, x + 2, w - 4, "Queue is empty")
            return
        cursor = self.cursors[UPNEXT] = min(self.cursors[UPNEXT], len(waiting) - 1)
        items = []
        for number, job in enumerate(waiting, 1):
            what = f"  [{job.opts['format']}]" if job.opts else ""
            items.append([(f"{number:>2}. ", "cyan"), (job.title, "normal"), (what, "dim")])
        top = screen.rows(self.win, y + 1, x + 2, h - 2, w - 4, items, cursor, focused)
        self.lists[UPNEXT] = (y + 1, h - 2, top, len(items))

    def draw_finished(self, y, x, h, w):
        focused = self.focus == FINISHED
        finished = self.queue.finished()
        screen.box(self.win, y, x, h, w, f"[5] Finished ({len(finished)})", focused)
        if not finished:
            screen.center(self.win, y + h // 2, x + 2, w - 4, "Finished downloads show up here")
            return
        cursor = self.cursors[FINISHED] = min(self.cursors[FINISHED], len(finished) - 1)
        marks = {"done": ("✓ ", "green"), "failed": ("✗ ", "red"),
                 "cancelled": ("- ", "yellow")}
        items = []
        for job in finished:
            why = f"  {engine.diagnose(job.errors)[0]}" if job.status == "failed" else ""
            done = "done  " if job.status == "done" else ""
            items.append([marks[job.status], (done, "green"), (job.title, "normal"), (why, "red")])
        top = screen.rows(self.win, y + 1, x + 2, h - 2, w - 4, items, cursor, focused)
        self.lists[FINISHED] = (y + 1, h - 2, top, len(items))

    def draw_popup(self, height, width):
        prompt = self.popup
        w = min(76, width - 4)
        note = len(screen.wrap(prompt.note, w - 4)) if prompt.note else 0
        if prompt.kind == "view":
            wanted = sum(len(screen.wrap(t, w - 4)) for t, _ in prompt.options) + 3
        elif prompt.kind == "text":
            wanted = note + 5
        else:
            wanted = len(prompt.options) + note + 3
        h = min(wanted, height - 2)
        y, x = (height - h) // 2, (width - w) // 2
        self.popup_box = (y, x, h, w)
        screen.box(self.win, y, x, h, w, "", True, f"{prompt.hint()} · Esc close")
        prompt.draw(self.win, y + 1, x + 2, h - 2, w - 4, True, self.frame)

    # --- Main loop -----------------------------------------------------------

    def announce(self):
        """Say when a download has ended."""
        for job in self.queue.finished():
            if not job.reported:
                job.reported = True
                if job.command and job.status in ("done", "failed"):
                    title = "Download finished" if job.status == "done" else "Download failed"
                    engine.notify(title, job.title)
                if job.status == "done":
                    self.say(f"Finished: {job.title}", "green")
                elif job.status == "failed":
                    self.say(f"Failed: {job.title}. Press 5, then e to see why.", "red", 30)

    def run(self, start):
        engine.remove_old_partials()
        if start:
            self.got_link(start)
        missing = [name for name in ("ffmpeg", "ffprobe", "deno") if not shutil.which(name)]
        if missing:
            self.say(f"Missing: {', '.join(missing)}. See the README.", "red", 30)

        def warned(warning):
            if warning:
                self.say(warning, "yellow", 30)

        self.background(engine.outdated_warning, warned)
        self.win.timeout(100)
        try:
            while not self.quitting:
                while not self.events.empty():
                    self.events.get()()
                self.announce()
                self.draw()
                key = screen.read_key(self.win)
                if key:
                    self.handle(key)
                self.frame += 1
        finally:
            self.queue.shutdown()
            shutil.rmtree(engine.TEMP_DIR / "preview", ignore_errors=True)


def stop(signum, frame):
    sys.exit(0)  # Lets the queue stop yt-dlp on the way out.


def main():
    if not shutil.which("yt-dlp"):
        hint = "winget install yt-dlp.yt-dlp" if sys.platform == "win32" else "brew install yt-dlp"
        sys.exit(f"yt-dlp is not installed. Install it with: {hint}")
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass  # The terminal asks for a locale this system lacks. Handled below.
    # Without a UTF-8 locale, curses garbles every non-ASCII character.
    if hasattr(locale, "nl_langinfo") and locale.nl_langinfo(locale.CODESET) != "UTF-8":
        for name in ("en_US.UTF-8", "C.UTF-8"):
            try:
                locale.setlocale(locale.LC_CTYPE, name)
                break
            except locale.Error:
                pass
    os.environ.setdefault("ESCDELAY", "25")
    for name in ("SIGTERM", "SIGHUP"):  # e.g. the terminal window is closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)

    def start(win):
        curses.raw()
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        win.keypad(True)
        screen.init_styles()
        curses.mouseinterval(0)  # Report presses at once.
        curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
        App(win).run(" ".join(sys.argv[1:]).strip())

    curses.wrapper(start)


if __name__ == "__main__":
    main()
