# T-Studio

One desktop app (Windows and Mac) for making videos, pictures and sound. Repo: `github.com/taylorweeks/t-studio`, branch `main`.

It began as seven separate apps (video-editor, photo-editor, tag-editor, clip-recorder, recorder, shrinker, media-converter) and a "Library". Those repos are deleted. **This repo is now the only source.** Edit the files here directly. (They used to be generated from a shared folder. That's over: ignore any old mention of `sync.py`, `pack.py`, `base/` or `apps/`.)

## What it should be

- Super minimalist and super easy. Remove every small step between having an idea and editing. No "new project" questions. There is one Settings page (the gear, asked for on January 1, 2027): general switches and shortcuts. What belongs to one job, such as quality or length, stays on its own screen.
- Everything normal and generic, in wording and in features.
- Layout like Sony Vegas or iMovie (media top left, settings middle, preview top right, timeline below) without the complexity.
- High compatibility with every picture and video type, high quality output, and light on the processor. Games come first.
- Lean, direct code: no dead code, no repetition, no needless layers.
- Real folders in the Library, not tabs or filters.
- Finished exports only play. They never open in an editor and have no Edit button. Only projects, clips and downloads open in the editors.
- Import by clicking a box with a **+** in it, or dropping files or folders. No worded links.
- The link box adds with Enter alone, no button.
- Downloads are always listed Windows first, then Mac.

## How it's built

Python 3.13 + pywebview (WebView2 on Windows, WebKit on Mac), plain HTML/CSS/JS pages without a framework, and ffmpeg (from `imageio-ffmpeg`). PyInstaller packs it as one file. A tiny local server (`shell.py`) serves the pages and files. Pages call Python with `api.name(...)`, or `quietly.name(...)` when the page handles the error itself. Only names listed in a class's `functions()` can be called.

| File | What it is |
|---|---|
| `app.py`, `studio.html` | The window, the strip on the left, the Settings page, the tray icon, moving in from the old apps. Each screen is an iframe with its own `App` ("room") |
| `library.py/.html` | Library: folders, search, adding files, the player for finished files |
| `video_editor.py/.html`, `render.py`, `pool.py` | Video: timeline and preview (html), export (`render.py`), media and links (`pool.py`) |
| `blur.js` | Motion blur: WebGL in the page. `video_editor.py` reads and writes the video around it (`Blurring`) |
| `photo_editor.py/.html` | Photo: layers. Most of the work is in the page |
| `tagapp.py`, `tagging.py`, `tags.html` | Tags |
| `clip_recorder.py/.html` | Clips: keeps the last seconds, a key saves them |
| `recorder.py/.html` | Record: screen, camera or both, with a live picture to arrange |
| `capture.py`, `mac.py`, `helper.swift` | Filming screen and sound: Windows, Mac, and the Mac's helper |
| `shrinker.py/.html` | Shrink |
| `converter.py/.html`, `engine.py` | Convert: links (yt-dlp) and files |
| `ffmpeg.py` | Where ffmpeg is, running it (`run`, which Stop ends at once) and trying out a video chip. Nothing else may start it on its own for work that can be stopped |
| `shell.py` | Shared: server, `App` class, projects, drag and drop, single instance, `main()` |
| `media.py` | Shared: probing, thumbnails, encoders, picture types, `run()` for ffmpeg |
| `look.css`, `look.js` | Shared look and page helpers. Icons (`shapes`) are in `look.js`, the screens' icons in `suite.json` |
| `keys.json` | What the editors can do and the usual keys for it. The editors (`shortcutOf`), their tooltips (`data-does`) and Settings all go by it. Chosen keys are in each editor's `shortcuts` option |
| `places.py` | Where files go |
| `parts.py` | Parts downloaded at first use: captions (148 MB) and background removal (179 MB) |
| `updater.py`, `home.py` | Updating itself, and installing, shortcuts and uninstalling on Windows |
| `background.py` | Hotkey, tray icon, opening with the computer |

### Where things go (`places.py`)

```
Videos/Studio
  Clips/<game>            Recordings, Recordings/<game>
  Downloaded/Video, Audio
  WIP Projects/Videos, Pictures        (*.studio project files)
  Finished Projects/Videos, Pictures   (exports)
  Shrunk
```

## Names: read this before changing any

- People see **T-Studio** (`about.json` `name`). Inside, files and folders keep the first name, **Studio** (`kept`, `updater.KEPT`): `%LOCALAPPDATA%\Programs\Studio\Studio.exe`, `%LOCALAPPDATA%\Studio`, `Studio.app`. Copies already out there look for these when they update, so don't change them.
- `id` stays `studio`. `was: Library` lets old Library installs turn into this app.
- The folder is still `Videos/Studio`. Renaming it would mean moving files and fixing the paths in projects.
- The repo was called `library`. Older copies update through GitHub's forwarding from that address, so **never create a new repo called `library`**.

## Working on it

```
pip install -r requirements.txt
python app.py                        # the app
python app.py --serve SOME_FOLDER    # only the page, to open in a browser
python tests/test_app.py             # the parts (must end with "All good")
python tests/test_updater.py         # updating (must end with "all passed")
```

Set `SUITE_HOME` and `SUITE_FOLDER` to temporary folders when testing, so real files aren't touched. `SUITE_TEST_MONITORS=2` pretends there are two monitors (not on Windows).

If the `dev` folder is here, it has hands-on tests that drive the real app with a mouse and keyboard in Chromium (also needs `pip install playwright` and `playwright install chromium`): `python dev/t_fold.py` and so on. Most run in under a minute and end with "All good" or "page errors: none". `t_transitions.py` and `t_feat.py video` need small fixes. Pictures land in `dev/shots`. They were written on Linux.

## Releasing

- **Every push to `main` that changes more than `.md` files builds, tests and publishes to everyone**, and cancels a build that's still running. Put `[skip ci]` in the commit message to push without a build.
- GitHub Actions builds on real Windows and Mac computers and publishes only when both pass, in about 10 to 20 minutes. Release files: `T-Studio.exe`, `T-Studio.dmg`, `update.json`.
- Don't push a change to `.github/workflows` while a build runs: publishing the older commit is then refused.
- "Failed during stream due to application connection being interrupted" on a Mac was ours, not GitHub's: a helper that had filmed and stopped, but stayed open, broke off whatever filmed next. `mac.Helper.renew` starts a new one each time filming stops. If it shows up again, look there before running it again.
- Apps look for updates every 15 minutes and show an **Update** button at the bottom left. Hidden ones update themselves, but not while recording, saving or during a fullscreen game.

## Things that went wrong before

- File windows on Windows refuse a comma in the name of a file type (`shell.every_kind`). A test covers this.
- Windows won't delete or replace a file that something has open, such as a virus scanner: use `shell.patiently`.
- Export progress counts pictures (`frames=`), not time, which ran ahead of the real work.
- Exports are written as `.new NAME` and renamed when whole. Lists skip names that start with a dot.
- While dragging along the timeline, the preview uses a small copy (`light`) and keeps the last picture until the next has arrived. Asking for a new moment first blanks the player.
- While playing, the preview only draws when there's a new video picture (`fresh` in `video-editor.html`), not at the monitor's refresh rate.
- Files are dragged out by the computer itself (`shell.drag_out`, `mac.drag_out`), as a page can't hand over real files. `dragsOut` in `look.js` marks what can be dragged. On GitHub's Mac a second drag is often taken by the desktop without the file showing up (Finder's icon bounces; why isn't known), so the check only asks there that it was taken.
- Filming (`capture.py`) went to a heavier way each time it failed and never came back, so a locked screen left it on the processor until a restart. Now what worked is what's tried again. The way in use is under **Clips > Options**.
- The ffmpeg that's packed needs Nvidia driver 610 or newer for `h264_nvenc`. When it says so, `Recorder.fetch_older` downloads ffmpeg 7.1 once (`parts.older_ffmpeg`, 31 MB), which takes drivers from 551.76 on and films straight from the card too. Only when that fails as well does Clips ask for a newer driver.
- Filming by way of the memory (`Way.weight` 1) used to count as light, so it stayed that way once it began like that: after a locked screen, or right after the computer started. Now `look_for_lighter` tries the lighter ways beside it (after 20 s, 2 and 10 minutes, then each hour) and changes over. One that works there but not for real is remembered (`fooled`).
- The screens can't run by themselves any more (that code was removed on January 1, 2027, 830 lines). Each is a `shell.App` whose `home` is `Studio`, which has the window, the tray icon and the updates. `dev/solo.py` shows one of them with all of T-Studio behind it.
- Each screen's `check` runs in the finished app on GitHub. Convert's was only reachable from code that nobody ran, so what it checks (every format, the helper that YouTube needs) went untested for months: look that a check is in the list in `app.check`.
- The finished app writes what goes wrong to `log.txt` in its folder (`shell.Log`, at most 400 KB). **Settings > Version > Show the log**. Say things with `print`, and errors to `sys.stderr`.
- **Settings > How it films** says the way in use, and **Copy details** adds what didn't work and why: ask for that when filming is heavy. Measured on GitHub's Windows: writing the film takes 1 to 2% of one core, and the virus scanner 0.1%.
- With the microphone on, the computer's sound and the microphone began at once, which brings PortAudio down and the whole app with it, without a word: build 54 didn't open at all for someone who had it on. Everything with `pyaudio` goes under `capture._sounds` now, and Clips' check on Windows has the microphone on.
- `log.txt` has the Python lines of a crash in a library (`faulthandler`), and where everything is when there's no window after 20 seconds. What fails while starting is said in a message, and filming or a key that fails doesn't keep the window from opening. The log stays open while the app runs, so nothing may try to remove it then (uninstalling doesn't open it).
- Clips and recordings with a microphone have three sounds: both together (what plays everywhere), the game, the voice (`capture.mixed`, `media.apart`).
- Trimming a clip copies the picture and begins at the exact frame by the file's edit list, so the frames since the last keyframe are still in the file, unseen.
- `scale=in_color_matrix=` gets some colors wrong between bt601 and bt709. Say it with `setparams=colorspace=` before it instead. The Nvidia chip saves clips as bt601, also HD ones.
- ffmpeg's `minterpolate` takes seconds for each picture, and the Windows ffmpeg has no OpenCL or Vulkan filters: that's why motion blur is in the page. Ghosting (a strength below zero, `c.melted`) is the pictures before, each fainter than the next, which ffmpeg does by itself (`tmix`).
- Motion blur goes by the moments the pictures were taken (`Blurring.times`) and leaves out repeated ones: games don't draw evenly. Judge changes to `blur.js` with `dev/blur/bench.py`, which knows what a real camera would have filmed: on flat drawn test pictures everything looked fine while games came out torn. What went wrong there: searching around the middle between two pictures finds "sky on both sides" and not the building, and places outside of the picture that counted as a good fit.
- A game's folder is named after the title of its window the first time it's seen fullscreen, and stays that (`capture.name_of`, `games.json` in `shell.shared()`): titles change, and many games call themselves "Unreal Engine". Recordings go by what was in front most of the time (`RecorderApp.watch`).
- Film is cut into pieces of a second by the clock (`capture.SECONDS`), not by counting pictures: the "captured" way only gives a picture when there's a new one, so at 240 fps a game that drew 60 made pieces of 4 seconds and a clip of 30 seconds 38 long. A clip is now up to a second longer than asked, and ends when the key was pressed.
- A screen can't be filmed more often than the monitor shows a new picture. Higher rates only repeat pictures.
- The sizes next to the quality in Clips and Record (`capture.sizes`) begin as a guess and go by the finished films from then on (`learn`, per quality in `sizes.json`, shared by both). A film in which hardly anything moved doesn't count: one clip of a still screen made Clips say 10 MB for 30 seconds at 240 fps while Record said 810 MB a minute.
- While Clips films the same screen in the same quality, Record gets those pieces (`guests`, `borrow`) and doesn't film itself.
- ffmpeg's list of pieces says that the first one begins at 0, which is before there's a picture: `film` measures it. ffmpeg's own evening out of the pictures (`-fps_mode` left alone) did better in tests than anything cleverer.
- GitHub's Windows computer can't open a Direct3D device with video, so it always films the oldest way (`gdigrab`, `libx264`): the ways that use a video chip are never tested there.
- What's made through `media.cached` runs at low priority on purpose. Exports don't.
- Closing the window only hides the app when Clips is on or "Stay ready" is on. Really quitting is **⋯ > Quit** or the tray icon.
- On Windows, ffmpeg and deno are packed into the app's file as resources (`bring` in `App.spec`) and unpacked once, to `%LOCALAPPDATA%\Studio\tools` (`updater.kept_tool`). `tidy` removes what older versions used, never `kept_tool`: a new version is tried out while the old one still runs.
- What's only needed for captions, removing a background and iPhones' pictures (numpy, onnxruntime, libheif) is packed the same way: call `updater.seldom()` before importing any of it.
- A project with more than 8 videos is exported in parts (`render.parts`), two at a time, which are joined without encoding again. A part only ends at a cut where nothing else goes on. `montage` in `tests/test_app.py` checks that it's the same picture for picture.
- `xfade` works in yuv444p, so only the pictures in a transition may go through it (`halves` in `render.py`). `colorchannelmixer=aa` goes through rgb: opacity is done with `lut`.
- Playwright copies all that a page sends, so sending much (motion blur) looks 50 times slower in `dev` tests than it is.
- When the computer went off while filming, the film stayed in the temporary folder for good. `shell.sweep` clears that at the start, and little pictures nobody asked for in a month. It goes by the start of the folders' names, so name new ones `t-studio-...`.
- The editor's media is the Library (`Pool.library`): the same object gives the folders and files for both (`Library.shown`), and both draw folders with `folderTile` and `wayBar` from `look.js`. It had a list of its own until build 50, which `Studio.one_list` moves over once. `dev/t_same.py` compares the two.
- `.cards`, `.card` and such in `look.css` belong to the editors: pages that reuse those names get their looks. Settings has its own (`.prefs`, `.pref`, `.pick`).
- A window only has six requests at once. What takes long to make (`SLOW` in `look.js`) waits its turn, or a click has to wait for it.
- `panelAgain` in `video-editor.html` looks unused but `look.js` calls it.

## Not tested on real hardware

GitHub's computers have no graphics card or sound, so these are only known to work without them: Nvidia, AMD and Intel recording, game sound on Windows, a real camera and microphone, several real monitors.

## Open

1. **CPU use** and picture quality with recording on a real graphics card haven't been measured since filming was rewritten (December 31, 2026). **Clips > Options** shows how it records and what that takes.
2. **Start-up time:** about 1.7 seconds on GitHub's PC, where it was 3. The app still unpacks 55 MB each time (PIL 13, libcrypto 7). Less than that means installing as a folder, which touches `home.py`, `updater.py` and the release.
3. Not wanted: automatic montages.
