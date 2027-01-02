# T-Studio

Everything for making videos, pictures and sound, in one window.

- **Library:** everything you made or downloaded, in its folders. Click something, and it opens in the right place. Add your own files and folders with the **+**, or drop them in. Drag a file out to a folder or a chat to put a copy there.
- **Video:** cut, layer, title, speed up, color and add transitions, on a timeline. Writes captions by itself, takes out shaking, and records your voice. Fast movement can get motion blur, smooth or with ghosting, one clip or the whole video at once. It's a sound editor, too.
- **Photo:** layers, looks, cutouts, drawing and text. Removes backgrounds, and things you don't want in the picture. Opens nearly any picture, iPhone and Photoshop ones too, and saves as PNG, JPG, WEBP, AVIF, GIF, BMP, TIFF, ICO or PDF.
- **Tags:** the names, artists and covers inside your songs.
- **Clips:** press a key, and the last half minute of your game is a video. Choose how good it is, with about how big it gets, and how many pictures a second. Click a clip to trim it: its picture isn't touched, and your voice and the game can each be turned down.
- **Record:** any of your monitors, your camera, or both, just as the live picture shows it. Drag the camera and pictures of your own to where you want them.
- **Shrink:** makes a video small enough to send.
- **Convert:** turns links and files into sound or video.

It stays ready by the clock when you close the window, so clips can be saved at any time. Turn that off under **Library > Options**.
Settings and projects from the separate apps come along by themselves.

Everything is kept in **Videos > Studio**, or wherever you choose under **Library > Options**:

| Folder | What's in it |
|---|---|
| Clips | A folder for each game |
| Recordings | What you recorded, with a folder for each game |
| Downloaded | Video and Audio, from links |
| WIP Projects | Videos and Pictures you're still working on |
| Finished Projects | Videos and Pictures you exported |

| Key | What it does |
|---|---|
| Ctrl+1 to Ctrl+8 | Go to a screen |
| Ctrl+, | Settings |
| Ctrl+Alt+L | Open T-Studio from anywhere (on Windows) |
| Alt+F10 | Save a clip (Ctrl+Option+C on a Mac) |
| Ctrl+Alt+R | Start or stop recording |

In **Video**:

| Key | What it does |
|---|---|
| Ctrl+B, Ctrl+K or S | Split at the line |
| Q, W | Trim what comes before the line, or after it |
| Space, or J, K and L | Play and stop, or back 5 seconds, stop and play |
| Left and right, with Shift | One picture, one second |
| Up and down, Home and End | From cut to cut, the beginning and the end |
| Ctrl+C, X, V and D | Copy, cut, paste, duplicate |
| Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y | Undo, redo |
| I and O | Mark a part, from here or up to here |
| T, V, M | Text, voice, marker |
| Ctrl+L | Split off the sound |
| Ctrl and + or -, Shift+Z | Zoom in or out, show everything |
| Ctrl+I, Ctrl+S, Ctrl+E or M | Add media, save the project, export |
| Ctrl+N, Ctrl+O | New project, projects |

In **Photo**:

| Key | What it does |
|---|---|
| V, C, L, W, B, E, H, T, U, R, I | The tools, from the top |
| [ and ] | A smaller or bigger brush |
| Ctrl+J or D | Duplicate the layer |
| Ctrl+[ and Ctrl+] | Move the layer down or up |
| 1 to 9, and 0 | How see-through the layer is, from 10% to solid |
| Ctrl and + or -, Ctrl+0 | Zoom, fit |
| Ctrl+Z, Ctrl+Shift+Z or Ctrl+Y | Undo, redo |
| Ctrl+C | Copy the picture |
| Ctrl+I, Ctrl+S, Ctrl+E | Add pictures, save the project, export |

On a Mac, it's Cmd instead of Ctrl in both. All but the ones for the screens can be changed under **Settings > Shortcuts** (the gear at the bottom left).

## Download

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

## Development

| File | What it is |
|---|---|
| `app.py`, `studio.html` | The app and its screen |
| `library.py`, `video_editor.py`, `photo_editor.py`, `tagapp.py`, `clip_recorder.py`, `recorder.py`, `shrinker.py`, `converter.py` | The screens, each with a page of the same name |
| `engine.py` | Getting things from links, and turning files into other types |
| `ffmpeg.py` | Running ffmpeg, and stopping it |
| `capture.py`, `mac.py`, `helper.swift` | Filming the screen and its sound |
| `parts.py` | Captions and removing backgrounds: the two parts that are downloaded the first time they're used |
| `places.py` | The folders |
| `blur.js` | Motion blur, on the graphics card |
| `render.py`, `pool.py`, `tagging.py` | Making the finished video, the media pool, and reading tags |
| `background.py` | The keys, the icon by the clock, and opening with the computer |
| `shell.py`, `media.py`, `look.css`, `look.js`, `suite.json`, `inter.woff2` | Shared by all the screens: the window, ffmpeg, the look and its typeface (Inter, `inter-license.txt`) |
| `updater.py`, `home.py` | Keeping the app up to date, and putting it where apps belong |
| `App.spec`, `build_windows.bat`, `build_mac.command` | Packaging it. Double-click the build script to build it yourself |
| `tests` | Tests, which the builds run too |

To run it without building: `pip install -r requirements.txt`, then `python app.py`.
