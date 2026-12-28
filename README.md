# ytdlptui

A terminal UI for [yt-dlp](https://github.com/yt-dlp/yt-dlp) for people who don't
want to learn its options. It asks one question at a time, and downloads in a
queue while you set up the next one.

```
╭ [1] Create download ──────────╮╭ [3] Downloading ──────────────╮
│ ✓ Source   https://...        ││ Some video                    │
│ ✓ Type     video              ││ ██████████░░░░░░░░  55%       │
│                               ││ video · 4MiB/s · ETA 00:12    │
│ File format                   │╰───────────────────────────────╯
│ › mp4   plays on everything   │╭ [4] Up next (2) ──────────────╮
│   mkv   holds anything        ││  1. Another video  [mp4]      │
│                               ││  2. A podcast  [mp3]          │
╰───────────────────────────────╯╰───────────────────────────────╯
╭ [2] Extra options ────────────╮╭ [5] Finished (1) ─────────────╮
│ Subtitles        none         ││ ✓ An earlier video            │
│ Cover art        [ ] off      ││                               │
╰───────────────────────────────╯╰───────────────────────────────╯
```

## Install on macOS

Everything comes from [Homebrew](https://brew.sh). No pip packages are needed.
In the project folder, run:

    brew bundle

This installs what is listed in the `Brewfile`:

| Package | Why                                                          |
| ------- | ------------------------------------------------------------ |
| python  | runs the app (3.10 or newer)                                 |
| yt-dlp  | does the downloading; includes what it needs for cover art   |
| ffmpeg  | merges, converts and cuts                                    |
| deno    | needed by yt-dlp for YouTube                                 |
| terminal-notifier | makes notifications open the file when clicked     |

## Install on Linux

Install Python 3.10+, yt-dlp, ffmpeg and deno with your package manager (or
Homebrew, as above). Distribution packages of yt-dlp are often old; if downloads
fail, install a newer one.

Optional: `zenity` or `kdialog` for the folder picker, and `wl-clipboard` or
`xclip` for the clipboard.

## Install on Windows

Double-click `install-windows.bat`. If SmartScreen warns, choose More info, Run
anyway. Say yes if Windows asks for permission. It is safe to run again.

Or run the same two steps yourself, in the project folder:

    winget import -i winget.json
    py -m pip install windows-curses

`winget.json` lists the programs, like the `Brewfile` does on macOS: Python, yt-dlp,
ffmpeg and deno. Windows is the one place pip is needed: its Python lacks `curses`,
which draws the screen. Open a new terminal afterwards so the programs are found.

## Start

    python3 ytdlptui.py                 # Windows: py ytdlptui.py
    python3 ytdlptui.py "https://..."   # start with a link
    python3 ytdlptui.py some words      # start with a search

Keep links in double quotes, because shells treat `?` and `&` specially. The
window must be at least 72 x 24 characters.

## Double-click to start

| System  | File                     | First time                                      |
| ------- | ------------------------ | ----------------------------------------------- |
| macOS   | `download-video.command` | nothing to do                                   |
| Windows | `download-video.bat`     | if SmartScreen warns: More info, Run anyway     |
| Linux   | `download-video.desktop` | right-click it and choose Allow Launching       |

For a Desktop icon, keep the files in the project folder and make a link there:
an alias on macOS (right-click, Make Alias), or a shortcut on Windows
(right-click, Send to, Desktop). A copy of the file would not work.

On Linux, file managers differ. If double-clicking does nothing, run
`./download-video.command` in a terminal.

## The screen

| Pane              | What it is for                                        |
| ----------------- | ----------------------------------------------------- |
| 1 Create download | the step-by-step questions                            |
| 2 Extra options   | things you may or may not need                        |
| 3 Downloading     | name and progress of the current download             |
| 4 Up next         | the queue, in the order it will run                   |
| 5 Finished        | done (✓), partly done (!), failed (✗), cancelled (-)  |

The focused pane has a green border. `Tab` moves between panes.

## Creating a download

`Esc` goes back one step.

1. **Source**: paste a link, or type words to search YouTube. A link on your
   clipboard is filled in; press Enter to use it, or just type over it.
2. **Which one**: pick a search result. For a link to a video inside a playlist,
   choose the video or the whole playlist. For a playlist, untick what you don't
   want.
3. **Type**: video or audio only.
4. **File format**

   | Video | Good for           | Audio | Good for                       |
   | ----- | ------------------ | ----- | ------------------------------ |
   | mp4   | almost everything  | mp3   | everything                     |
   | mkv   | anything, VLC      | m4a   | better sound per MB, Apple     |
   | webm  | the web            | opus  | best sound per MB              |
   | mov   | Apple editing apps | flac  | lossless, large files          |
   |       |                    | wav   | uncompressed, very large files |

5. **Quality**: the resolutions the video has, up to 2160p, with rough sizes
   where known. For audio: best, 320, 192 or 128 kbps (skipped for flac and wav).
6. **Save to**: Downloads, last folder, the system folder picker, or a typed path.
7. **Add to download queue**. You can also see the matching `yt-dlp` command,
   which is copied to the clipboard.

The first time, the highlighted answers are video, mp4, 1080p and `~/Downloads`.
After that they are whatever you picked last. No question is skipped because of
what is remembered.

**In a hurry?** Press `d` at any question after the first to answer the rest with
your usual choices. You land on the last step, where you can check everything, and
`Esc` still goes back one step at a time.

**Size and space:** the last step shows roughly how big the download gets and how
much space is free. If it may not fit, it says so in red and asks before adding it.
The size is a guess, rougher for playlists, where it comes from the length of the
videos. Other downloads in the queue are not counted.

## Extra options

Set these before adding the download to the queue.

| Option          | What it does                                  | Notes                       |
| --------------- | --------------------------------------------- | --------------------------- |
| Subtitles       | one language, or all uploaded ones, in the video               | video only                  |
| Cover art       | uses the thumbnail as the file's picture      | not for webm or wav         |
| Remove sponsors | cuts paid promotions (SponsorBlock)           | YouTube only, not with part |
| Only a part     | from one time to another, e.g. `1:30`         | single videos, one-off      |
| Split by chapter| also saves each chapter as its own file       | videos with chapters        |
| Only new videos | skips videos fetched earlier with this on     | list in `downloaded.txt`    |
| Browser sign-in | uses your browser's cookies for locked videos | off unless you choose it    |

These are remembered, except "Only a part", which applies to the current
download only, and Browser sign-in, which lasts until you quit.

With browser sign-in, yt-dlp reads that browser's cookies on your computer and
sends the site's own cookies back to that site.

## The queue

- Downloads run one at a time, in the order shown in **Up next**.
- Keep creating new ones while one is running.
- In **Up next**: `J` and `K` move an item later or earlier, `x` removes it.
- In **Downloading**: `x` cancels the current one, and the next starts.
- In **Finished**: `Enter` lets you open the file (press Enter twice to play
  it straight away), open it with an app you choose, open the folder, read the log, retry, retry
  with browser sign-in, or remove the entry. `c` clears the list.
- Each video of a playlist is also listed in **Finished** as soon as it is ready,
  so you can play it while the rest download. The playlist itself is listed too,
  when it ends.
- When something fails, select it in **Finished** and press `e` (or Enter, then
  "See the error"). It explains the problem in plain words and shows yt-dlp's own
  message, per video for playlists.
- If only some videos of a playlist fail, it shows as `! 9 of 10 done` instead of
  failed. Press Enter on it to try just the missing ones again.
- A playlist is one queue entry. While it runs, **Downloading** shows a big bar
  for the whole playlist and a bar for each video under it.
- A video downloads picture and sound separately, so the bar can fill twice.
- The queue is not saved. Quitting stops the current download and empties it; you
  are asked first.
- Closing the app (also by closing the window) deletes half-finished files.
  Finished videos are never touched. Until then, "Try again" continues a
  cancelled or failed download where it stopped (not with "Remove sponsors", and
  a clip starts over). If the app is killed outright, leftovers are removed the
  next time it starts, once they are a day old.

## Keys

| Key            | Does                        | Key             | Does            |
| -------------- | --------------------------- | --------------- | --------------- |
| Tab, Shift-Tab | next / previous pane        | `u`             | update yt-dlp   |
| `1`-`5`        | jump to a pane              | `r`             | forget defaults |
| arrows, `j k`  | move                        | `?`             | help            |
| Enter          | choose                      | `q`             | quit            |
| Space, `a`     | tick one, tick all          | Ctrl-Q, Ctrl-C  | quit anywhere   |
| Esc            | back, or close a popup      | `n`             | new download    |
| `d`            | your usual choices          | `p`             | preview picture |

**Mouse:** click a pane to focus it, click a choice to pick it, and scroll to move
through a list. A click outside a popup closes it. To select text with the mouse
in macOS Terminal, hold `fn` while dragging.

**Preview:** `p` shows the thumbnail of the highlighted search result or playlist
item, or of the chosen video, in Quick Look. Close it with Space or Esc.

**Notifications:** you get a desktop notification when a queued download finishes
or fails (macOS, and Linux with `notify-send`). On macOS, clicking it opens the
finished file, or the folder for a playlist (also if some of its videos failed). The first time, macOS asks whether
terminal-notifier may send notifications. To keep them on screen until you close
them, set its style to Persistent in System Settings > Notifications.

While you are typing, letters and numbers go into the text box, so use Tab, Esc
and Ctrl-Q there.

## Files

- Playlists are saved to a subfolder named after the playlist.
- File names are `Title.ext`; playlist items start with their number.
- Nothing is overwritten or skipped over a name: a taken name becomes
  `Title (2).ext`. Use "Only new videos" to skip what you already have.
- While downloading, files sit in `temp/` inside the ytdlptui folder (ignored by
  git). Each one is moved to your chosen folder as soon as it is completely
  ready, so playlist episodes appear one by one.
- Remembered choices are in `~/.config/ytdlptui/settings.json`
  (`%APPDATA%\ytdlptui` on Windows). Your own yt-dlp config files are ignored.

## Updating and problems

Press `u` to update yt-dlp, or run:

    brew upgrade yt-dlp                 # macOS
    winget upgrade yt-dlp.yt-dlp        # Windows

When something fails, pane 5 says why in plain words.

| Problem                             | Try                                       |
| ----------------------------------- | ----------------------------------------- |
| YouTube suddenly fails              | update yt-dlp                             |
| age limit, private, "not a bot"     | Browser sign-in                           |
| "Missing: ffmpeg" or deno           | `brew bundle`, then open a new terminal   |
| Boxes look broken                   | use a terminal with UTF-8 and a mono font |
| Folder picker does nothing on Linux | install `zenity` or `kdialog`             |

## Code

`ytdlptui.py` starts the app. The rest is in `app/`, in two parts: `core` does the
work and knows nothing about the screen, `ui` draws the screen and handles the keys.

```
app/
  main.py               starts and stops the screen
  core/
    config.py           formats, resolutions, folders
    settings.py         your remembered choices
    draft.py            the download being put together, and its options
    lookup.py           finds out what a link points to
    media.py            titles, sizes and subtitles from what was found
    command.py          turns the options into a yt-dlp command
    job.py              one download: reads yt-dlp's output
    download_queue.py   runs the jobs one by one
    staging.py          the temp folders, and moving finished files out
    space.py            guesses sizes and checks free space
    problems.py         explains errors in plain words
    system.py           clipboard, opening files, notifications
    timecode.py         times such as 1:23
  ui/
    app.py              puts the panes together, handles keys and mouse
    steps.py            the questions in "Create download"
    panes/              one file for each pane
    prompts.py          menus, checklists, text fields, popups
    draw.py             colours, boxes and progress bars
    keys.py             reads keys and the mouse
    help.py             the help text
```

To change a question, look in `steps.py`. To add an extra option, look in `draft.py`
(the option), `command.py` (what yt-dlp gets) and `panes/extras.py` (the row).
