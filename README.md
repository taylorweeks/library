# Library

Everything you made or downloaded, newest first.

- Shows what the other apps save, and any folder you drop in. New files appear by themselves.
- Click a video or picture to edit it, or a song to change its tags. The rest is under the three dots.
- **Ctrl+Alt+L** opens it from anywhere (on Windows), and it's ready at once.

## Download it

| Computer | Download |
|---|---|
| Windows | [Library.exe](../../releases/latest/download/Library.exe) |
| Mac (Apple silicon) | [Library.dmg](../../releases/latest/download/Library.dmg) |

One file with everything inside, so there's nothing else to install. It isn't signed by Microsoft or Apple, so the computer asks once:

- **Windows:** choose **More info**, then **Run anyway**. The app then puts itself with your other programs, adds it to the Start menu and
  the desktop, and clears away the download. To remove it, use **Settings > Apps**. Your projects and saved files stay.
- **Mac:** open the .dmg, then open the app in it. When the Mac blocks it, go to **System Settings > Privacy & Security** and click
  **Open Anyway**. The app then puts itself in **Applications**.

It keeps itself up to date: a new version is fetched while it's open, and put in place when you close it.

## The rest of the suite

- [Shrinker](https://github.com/taylorweeks/shrinker): makes a video small enough to send.
- [Tag Editor](https://github.com/taylorweeks/tag-editor): the names, artists, albums and covers inside your songs.
- [Photo Editor](https://github.com/taylorweeks/photo-editor): pictures in layers: cut out, draw, write, adjust.
- [Video Editor](https://github.com/taylorweeks/video-editor): cuts videos and sound, on a timeline that stays out of your way.
- [Clip Recorder](https://github.com/taylorweeks/clip-recorder): press a key, and the last half minute of your screen is a video.
- [Media Converter](https://github.com/taylorweeks/media-converter): turns links and files into sound or video.

The icon at the top left opens any of them, and a file goes from one to the next with a click.

## What's in here

| File | What it is |
|---|---|
| `app.py`, `screen.html` | The app and its screen |
| `background.py` | The key, the icon by the clock, and opening with the computer |
| `shell.py`, `media.py`, `look.css`, `look.js`, `suite.json` | Shared by the whole suite: the window, ffmpeg, the look. Change them in every repository alike |
| `updater.py`, `home.py` | Keeping the app up to date, and putting it where apps belong |
| `App.spec`, `build_windows.bat`, `build_mac.command` | Packaging it. Double-click the build script to build it yourself |
| `tests` | Tests, which the builds run too |

To run it without building: `pip install -r requirements.txt`, then `python app.py`.
