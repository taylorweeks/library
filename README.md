# T-Studio

Everything for making videos, pictures and sound, in one window.

- **Library:** everything you made or downloaded, in its folders. Click something, and it opens in the right place. Add your own files and folders with the **+**, or drop them in.
- **Video:** cut, layer, title, speed up, color and add transitions, on a timeline. Writes captions by itself, takes out shaking, and records your voice. It's a sound editor, too.
- **Photo:** layers, looks, cutouts, drawing and text. Removes backgrounds, and things you don't want in the picture. Opens nearly any picture, iPhone and Photoshop ones too, and saves as PNG, JPG, WEBP, AVIF, GIF, BMP, TIFF, ICO or PDF.
- **Tags:** the names, artists and covers inside your songs.
- **Clips:** press a key, and the last half minute of your game is a video.
- **Record:** any of your monitors, your camera, or both, just as the live picture shows it. Drag the camera and pictures of your own to where you want them.
- **Shrink:** makes a video small enough to send.
- **Convert:** turns links and files into sound or video.

It stays ready by the clock when you close the window, so clips can be saved at any time. Turn that off under **Library > Options**.
Settings and projects from the separate apps come along by themselves.

Everything is kept in **Videos > Studio**, or wherever you choose under **Library > Options**:

| Folder | What's in it |
|---|---|
| Clips | A folder for each game |
| Recordings | What you recorded |
| Downloaded | Video and Audio, from links |
| WIP Projects | Videos and Pictures you're still working on |
| Finished Projects | Videos and Pictures you exported |

| Key | What it does |
|---|---|
| Ctrl+1 to Ctrl+8 | Go to a screen |
| Ctrl+Alt+L | Open T-Studio from anywhere (on Windows) |
| Alt+F10 | Save a clip (Ctrl+Option+C on a Mac) |
| Ctrl+Alt+R | Start or stop recording |

## Download it

| Computer | Download |
|---|---|
| Windows | [T-Studio.exe](../../releases/latest/download/T-Studio.exe) |
| Mac (Apple silicon) | [T-Studio.dmg](../../releases/latest/download/T-Studio.dmg) |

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
- [Recorder](https://github.com/taylorweeks/recorder): records your screen, your camera, or both.
- [Media Converter](https://github.com/taylorweeks/media-converter): turns links and files into sound or video.

T-Studio has all of these inside. They are also there one by one, for anyone who only wants one.

## What's in here

| File | What it is |
|---|---|
| `app.py`, `studio.html` | The app and its screen |
| `library.py`, `video_editor.py`, `photo_editor.py`, `tagapp.py`, `clip_recorder.py`, `recorder.py`, `shrinker.py`, `convert.py` | The screens, each with a page of the same name |
| `engine.py`, `converter.py`, `converter.html` | [Media Converter](https://github.com/taylorweeks/media-converter)'s own parts |
| `capture.py`, `mac.py`, `helper.swift` | Filming the screen and its sound |
| `parts.py` | Captions and removing backgrounds: the two parts that are downloaded the first time they're used |
| `places.py` | The folders |
| `render.py`, `pool.py`, `tagging.py` | Making the finished video, the media pool, and reading tags |
| `background.py` | The keys, the icon by the clock, and opening with the computer |
| `shell.py`, `media.py`, `look.css`, `look.js`, `suite.json` | Shared by the whole suite: the window, ffmpeg, the look. Change them in every repository alike |
| `updater.py`, `home.py` | Keeping the app up to date, and putting it where apps belong |
| `App.spec`, `build_windows.bat`, `build_mac.command` | Packaging it. Double-click the build script to build it yourself |
| `tests` | Tests, which the builds run too |

To run it without building: `pip install -r requirements.txt`, then `python app.py`.
