"""What every app in the suite shares: the window, the page's way to ask for things, settings, and handing files on.

The page and the files it shows come from a tiny server that only this computer can reach, at an address that's different
every time. So a video can play straight from where it is, and the tests can use the app in an ordinary browser.
"""
from __future__ import annotations

import itertools
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import home
import updater
from updater import MAC, NAME, NO_WINDOW, WINDOWS

WEBVIEW2 = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
HIDDEN, AGAIN = "--hidden", "--again"
UPDATES_EVERY = 6 * 3600             # seconds before it starts again by itself once more, and between looks at the parts that go out of date
LOOK_EVERY = 15 * 60                 # seconds between looks for a newer version. That's one tiny file
SOUND = {"mp3", "wav", "m4a", "flac", "aiff", "aif", "ogg", "oga", "opus", "aac", "wma", "mka", "caf", "amr", "ac3"}
VIDEO = {"mp4", "mov", "mkv", "webm", "avi", "m4v", "wmv", "flv", "mpg", "mpeg", "ts", "mts", "m2ts", "3gp", "ogv",
         "3g2", "asf", "avchd", "divx", "dv", "f4v", "m2v", "m4p", "mod", "mpe", "mpv", "mxf", "nut", "ogm", "qt", "rm", "rmvb", "tod", "tp", "trp", "vob", "wtv", "xvid", "264", "265", "hevc", "h264"}
PICTURE = {"png", "jpg", "jpeg", "webp", "gif", "bmp", "avif", "tif", "tiff", "ico", "jfif", "jpe", "heic", "heif", "hif", "tga",
           "jif", "jfi", "pjpeg", "pjp", "dib", "apng", "psd", "jxl", "jp2", "j2k", "jpx", "dds", "exr", "hdr", "pcx", "ppm", "pgm", "pbm", "pnm", "pam", "qoi", "sgi", "rgb", "dpx", "cur", "svg"}
APPS = {"video-editor": "Video Editor", "photo-editor": "Photo Editor", "tag-editor": "Tag Editor",
        "clip-recorder": "Clip Recorder", "recorder": "Recorder", "shrinker": "Shrinker", "library": "Library", "studio": "T-Studio", "media-converter": "Media Converter"}
MINE = updater.ABOUT["id"]
BACK = "#f4f4f6", "#0c0c0e"          # behind everything, light and dark, as look.css has it


class Problem(Exception):
    """An error whose text is fit to show to a person."""


class InUse(Problem, PermissionError):
    """Something has the file open. It may be over in a moment (`patiently`)."""


# ---------------------------------------------------------------- places

def bundled(name: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / name


def shared() -> Path:
    """What the apps know of each other is kept here."""
    if special := os.environ.get("SUITE_FOLDER"):   # the tests
        folder = Path(special)
    else:
        folder = updater.data_folder().with_name("Content Suite")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def known_folder(name: str) -> Path:
    """The computer's own Downloads, Videos, Pictures or Music. On Windows they can have been moved, to another drive say."""
    if special := os.environ.get("SUITE_HOME"):
        return Path(special) / name
    if WINDOWS:
        import winreg
        keys = {"Downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "Videos": "My Video", "Pictures": "My Pictures",
                "Music": "My Music"}
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, keys[name])[0]))
        except OSError:
            pass   # never moved
    return Path.home() / ("Movies" if MAC and name == "Videos" else name)


_looked: dict[str, str] = {}


def every_kind(kinds: tuple[str, ...] = ("video", "picture", "sound")) -> str:
    """For the window that asks which files."""
    endings = {"sound": SOUND, "video": VIDEO, "picture": PICTURE}
    name = "Media" if len(kinds) > 2 else " and ".join({"video": "Videos", "picture": "pictures", "sound": "sound"}[k] for k in kinds).capitalize()
    return f"{name} ({';'.join(f'*.{e}' for k in kinds for e in sorted(endings[k]))})"          # (the window allows no commas in the name)


def look_into(path: Path | str) -> str:
    """The kind of a file with a name that says nothing, or something unusual: what's in it decides."""
    path = str(path)
    if found := kind(path):
        return found
    if path not in _looked and Path(path).is_file():
        import media
        about = media.probe(path)
        _looked[path] = ("picture" if about.duration < 0.05 else "video") if about.video and about.width else "sound" if about.audio else ""
    return _looked.get(path, "")


def kind(path: Path | str) -> str:
    """sound, video, picture, project, or nothing it knows."""
    if found := _looked.get(str(path)):
        return found
    ending = Path(path).suffix.lower().lstrip(".")
    return "sound" if ending in SOUND else "video" if ending in VIDEO else "picture" if ending in PICTURE else "project" if ending == "studio" else ""


MOST = 20_000        # files that are kept track of
SKIP = {"Video Editor pictures", "node_modules", "$RECYCLE.BIN"}


@dataclass(frozen=True)
class File:
    path: str
    name: str
    kind: str
    at: float
    size: int
    folder: str


_seen: dict[str, tuple[float, list[File]]] = {}
_seeing = threading.Lock()


def look_afresh() -> None:
    """Something was just changed, so what was seen a moment ago won't do."""
    _seen.clear()


def look_through(folder: str, deep: int = 5) -> list[File]:
    """The videos, pictures and sounds in a folder and the ones inside it. Asked twice in a moment, it's only looked at once."""
    with _seeing:
        at, found = _seen.get(folder, (0.0, []))
        if time.monotonic() - at > 2 or not at:
            found = _look_through(folder, deep)
            _seen[folder] = (time.monotonic(), found)
        return found


def _look_through(folder: str, deep: int) -> list[File]:
    found: list[File] = []
    todo = [(folder, 0)]
    while todo and len(found) < MOST:
        where, depth = todo.pop()
        try:
            with os.scandir(where) as inside:
                for one in inside:
                    if one.name.startswith((".", "~")) or one.name in SKIP:
                        continue
                    if one.is_dir(follow_symlinks=False):
                        if depth < deep:
                            todo.append((one.path, depth + 1))
                    elif what := kind(one.name):
                        about = one.stat()
                        if about.st_size:
                            found.append(File(one.path, Path(one.name).stem, what, about.st_mtime, about.st_size, Path(where).name))
        except OSError:
            pass     # gone in the meantime, or not allowed
    return found


def safe_name(title: str) -> str:
    name = re.sub(r"\s+", " ", re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", title)).strip(" .")
    while len(name.encode("utf-8")) > 180:
        name = name[:-1]
    name = name.rstrip(" .") or "Untitled"
    return f"_{name}" if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name) else name


def sweep() -> None:
    """What was left behind when the computer was turned off in the middle of something: up to gigabytes of film, each time."""
    for prefix in ("clip-recorder-", "t-studio-", "recorder-masks-", "media-converter-"):
        for folder in Path(tempfile.gettempdir()).glob(f"{prefix}*"):
            try:
                newest = max(f.stat().st_mtime for f in (folder, *folder.iterdir()))
            except OSError:
                continue
            if newest < time.time() - 86400:         # (one that's in use is written to all the time)
                shutil.rmtree(folder, ignore_errors=True)
    for made in (shared() / "cache").glob("*"):      # little pictures and light copies that nobody has asked for in a month
        try:
            if made.stat().st_mtime < time.time() - 30 * 86400:
                made.unlink()
        except OSError:
            pass


_claiming = threading.Lock()


def unfinished(target: Path) -> Path:
    """What a file is called while it's being made. Lists leave these out."""
    fresh = target.with_name(f".new {target.name}")
    fresh.unlink(missing_ok=True)
    return fresh


def patiently(do: Any, *what: Any) -> None:
    """Moves or deletes a file, for up to five seconds: Windows refuses while anything has it open, a virus scanner above all."""
    for left in range(49, -1, -1):
        try:
            return do(*what)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def free_name(folder: Path, title: str, ending: str) -> Path:
    """A name in the folder that nothing has yet, claimed at once with an empty file."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        base = safe_name(title)
        with _claiming:
            for number in itertools.count(1):
                target = folder / (f"{base}.{ending}" if number == 1 else f"{base} ({number}).{ending}")
                if not target.exists():
                    target.touch()
                    return target
    except OSError as error:
        raise Problem(f"Couldn't save to {folder}. {error.strerror or error}") from error


def write_json(path: Path, data: Any) -> None:
    """All of it or none of it, so nothing is lost if the computer stops half-way."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.new")
    fresh.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    try:
        patiently(os.replace, fresh, path)
    except OSError:
        fresh.unlink(missing_ok=True)
        raise


def read_json(path: Path, otherwise: Any) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return otherwise


def links_in(text: str) -> list[str]:
    found = []
    for word in text.split():
        word = word.strip("<>,;\"'").rstrip(".")
        if re.match(r"https?://[^/\s]+", word, re.I):
            found.append(word)
        elif re.match(r"(?i)^(?:[\w-]+\.)+[a-z]{2,}/\S+$", word):
            found.append("https://" + word)
    return list(dict.fromkeys(found))


def size_text(size: float) -> str:
    """Counted the way this computer's own folders count it."""
    step = 1024 if WINDOWS else 1000
    if size < step:
        return f"{size:.0f} bytes"
    for unit in ("KB", "MB", "GB"):
        size /= step
        if round(size, 1) < step or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "KB" or size >= 100 else f"{size:.1f} {unit}"
    return ""


def clock(seconds: float | None) -> str:
    minutes, rest = divmod(round(seconds or 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


# ---------------------------------------------------------------- things the computer does with a file

def show_in_folder(path: Path) -> None:
    if MAC:
        subprocess.Popen(["open", "-R", str(path)] if path.exists() else ["open", str(path.parent)])
    elif WINDOWS:
        subprocess.Popen(f'explorer /select,"{path}"' if path.exists() else f'explorer "{path.parent}"')
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])


def play(path: Path) -> None:
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(path)])


def copy_file(path: Path) -> None:
    """Puts the file on the clipboard, ready to paste into a chat. A picture goes on as a picture too."""
    if not path.is_file():
        raise Problem("That file isn't there any more. It may have been moved or deleted.")
    environment = os.environ | {"SUITE_FILE": str(path)}   # not in the command itself, where a name could be taken for code
    if WINDOWS:
        script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$f=$env:SUITE_FILE;"
                  "$d=New-Object Windows.Forms.DataObject;$l=New-Object Collections.Specialized.StringCollection;"
                  "[void]$l.Add($f);$d.SetFileDropList($l);"
                  "if($f -match '\\.(png|jpe?g|bmp)$'){$d.SetImage([Drawing.Image]::FromFile($f))};"
                  "[Windows.Forms.Clipboard]::SetDataObject($d,$true,10,100)")
        command = ["powershell", "-NoProfile", "-STA", "-Command", script]
    elif MAC:
        command = ["osascript", "-e", 'set the clipboard to (POSIX file (system attribute "SUITE_FILE"))']
    else:
        return
    if subprocess.run(command, env=environment, capture_output=True, timeout=30, **NO_WINDOW).returncode:
        raise Problem("Couldn't copy it. Another app may be using the clipboard: try again.")


def drag_out(window: Any, path: Path) -> bool:
    """The computer's own dragging of a file, from the mouse to wherever it's let go. Says whether something there took it."""
    if MAC:
        import mac
        return mac.drag_out(window, path)
    if not WINDOWS:
        return False
    import ctypes

    from System import Action
    from System.Collections.Specialized import StringCollection
    from System.Windows.Forms import DataObject, DragDropEffects
    form, pressed = window.native, ctypes.windll.user32.GetAsyncKeyState
    files, data = StringCollection(), DataObject()
    files.Add(str(path))
    data.SetFileDropList(files)
    taken = False

    def drag() -> None:
        nonlocal taken
        if (pressed(1) | pressed(2)) & 0x8000:           # either button, as they can be swapped. It may have been let go by now
            taken = form.DoDragDrop(data, DragDropEffects.Copy) == DragDropEffects.Copy
    form.Invoke(Action(drag))
    return taken


def to_bin(path: Path) -> None:
    """To the Recycle Bin or Trash, so it can be brought back."""
    if WINDOWS:
        import ctypes
        from ctypes import wintypes

        class Operation(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16), ("aborted", wintypes.BOOL),
                        ("mappings", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
        asked = Operation(None, 3, str(path) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)
        failed = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(asked))
    elif MAC:
        failed = subprocess.run(["osascript", "-e", 'tell application "Finder" to delete (POSIX file (system attribute "SUITE_FILE"))'],
                                env=os.environ | {"SUITE_FILE": str(path)}, capture_output=True).returncode
    else:
        failed = subprocess.run(["gio", "trash", str(path)], capture_output=True).returncode
    if failed:
        raise InUse("Couldn't move it to the Recycle Bin. It may be open somewhere.")


# ---------------------------------------------------------------- the server behind the page

class Links:
    """The files the page may see. Only what the app has made a link for can be fetched."""

    def __init__(self):
        self.lock, self.by_path, self.paths = threading.Lock(), {}, {}
        self.base = ""

    def __call__(self, path: Path | str) -> str:
        path = Path(path)
        with self.lock:
            if not (key := self.by_path.get(str(path))):
                key = secrets.token_urlsafe(9)
                self.by_path[str(path)], self.paths[key] = key, path
        try:
            changed = path.stat().st_mtime_ns // 1_000_000
        except OSError:
            changed = 0
        return f"{self.base}/{key}/{changed}/{urllib.parse.quote(path.name)}"


link = Links()
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8", ".webp": "image/webp", ".m4a": "audio/mp4",
         ".mkv": "video/x-matroska", ".webm": "video/webm", ".mp4": "video/mp4", ".mov": "video/mp4", ".m4v": "video/mp4",
         ".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".svg": "image/svg+xml", ".jfif": "image/jpeg", ".jpe": "image/jpeg", ".woff2": "font/woff2"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        pass   # the page went away in the middle of something


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    token, mounts = "", {}

    def log_message(self, *_):
        pass

    def allowed(self) -> list[str] | None:
        """The parts of the address, if the one asking knows the secret part and came for this server by its number."""
        parts = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path).split("/")[1:]
        if not re.fullmatch(r"127\.0\.0\.1:\d+", self.headers.get("Host") or "") or not parts \
                or not secrets.compare_digest(parts[0].encode(), self.token.encode()):
            self.reply(404, b"", "text/plain")
            return None
        return parts[1:]

    def reply(self, status: int, body: bytes, kind_of: str, **headers: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind_of)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        parts = self.allowed()
        if parts is None:
            return
        if parts[0] == "file" and len(parts) >= 2:
            path = link.paths.get(parts[1])
            return self.file(path) if path and path.is_file() else self.reply(404, b"", "text/plain")
        name, rest = (parts[0], parts[1:]) if parts[0] in self.mounts else ("", parts)
        app = self.mounts[name]
        if rest in ([""], []):
            return self.reply(200, page(app, name).encode(), TYPES[".html"])
        if len(rest) == 1 and rest[0] in {"inter.woff2", *app.PAGE_FILES}:
            return self.file(bundled(rest[0]))
        self.reply(404, b"", "text/plain")

    do_HEAD = do_GET

    def file(self, path: Path) -> None:
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        if m := re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or ""):
            if m[1]:
                start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
            elif m[2]:
                start = max(0, size - int(m[2]))
            status = 206
            if start > end:
                return self.reply(416, b"", "text/plain", Content_Range=f"bytes */{size}")
        with open(path, "rb") as file:
            self.send_response(status)
            self.send_header("Content-Type", TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Access-Control-Allow-Origin", "*")   # files come from another port than the page; see serve()
            self.send_header("Cache-Control", "private, max-age=3600")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            file.seek(start)
            left = end - start + 1
            while left > 0 and (block := file.read(min(1 << 18, left))):
                self.wfile.write(block)
                left -= len(block)

    def do_POST(self):
        parts = self.allowed()
        if parts is None:
            return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        origin = self.headers.get("Origin")
        name, rest = (parts[0], parts[1:]) if parts[0] in self.mounts else ("", parts)
        app = self.mounts[name]
        if len(rest) != 2 or rest[0] not in {"do", "upload"} or (origin and origin != f"http://{self.headers['Host']}"):
            return self.reply(404, b"", "text/plain")
        try:
            if rest[0] == "upload":
                folder = Path(tempfile.mkdtemp(prefix="suite-"))
                ending = Path(rest[1]).suffix.lstrip(".") or "bin"
                kept = folder / f"{safe_name(Path(rest[1]).stem)}.{ending}"
                kept.write_bytes(body)
                link(kept)
                answer = str(kept)
            else:
                able = {f.__name__: f for f in app.functions()}
                if rest[1] not in able:
                    return self.reply(404, b"", "text/plain")
                answer = able[rest[1]](*json.loads(body or b"[]"))
            result = {"value": answer}
        except Problem as problem:
            result = {"problem": str(problem)}
        except Exception as error:
            if type(error).__name__ in {"ConvertError", "SiteError"}:
                result = {"problem": str(error)}
            else:
                traceback.print_exc()
                result = {"problem": f"Something unexpected went wrong. {type(error).__name__}: {error}"}
        self.reply(200, json.dumps(result).encode(), "application/json")


def page(app: Any, name: str) -> str:
    """The app's screen, with the look and the helpers that all the apps share put in."""
    html = bundled(app.SCREEN).read_text("utf-8")
    html = html.replace("<!-- look -->", f"<style>\n{bundled('look.css').read_text('utf-8')}</style>")
    html = app.dress(html)
    script = bundled("look.js").read_text("utf-8")
    return html.replace("<!-- helpers -->", f"<script>\nconst BASE = './', ME = {json.dumps(MINE)}, SUITE = {bundled('suite.json').read_text('utf-8')}, KEYS = {bundled('keys.json').read_text('utf-8')};\n{script}</script>")


def serve(mounts: dict[str, Any]) -> str:
    """Starts it. Returns the page's address. Files come from a second port: a browser only opens six connections to one,
    and videos would otherwise keep the page itself waiting."""
    token = secrets.token_urlsafe(24)
    handler = type("Handler", (Handler,), {"token": token, "mounts": mounts})
    pages, files = Server(("127.0.0.1", 0), handler), Server(("127.0.0.1", 0), handler)
    for server in (pages, files):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    link.base = f"http://127.0.0.1:{files.server_port}/{token}/file"
    return f"http://127.0.0.1:{pages.server_port}/{token}/"


# ---------------------------------------------------------------- what every app can do

class App:
    """The base of each app: settings that are remembered, and a page that hears of every change at once."""

    SCREEN = "screen.html"
    PAGE_FILES: set[str] = set()
    SIZE, SMALLEST = (640, 560), (520, 400)
    OPENS: set[str] = set()          # which kinds of file: sound, video, picture
    DEFAULTS: dict[str, Any] = {}
    id = ""                          # its place in Studio
    PLAIN_WINDOW = False             # no bar with File and Help
    home: Any = None                 # Studio, when this is a screen of that and not an app of its own

    def __init__(self, folder: Path | None):
        self.lock = threading.Condition()
        self.version = 0             # goes up with each change, which is when the page redraws
        self.notice, self.finished = "", False
        self.refused = {"n": 0, "text": ""}  # files it can't open
        self.window: Any = None
        self.leaving = False
        self.hidden, self.returning = HIDDEN in sys.argv, False     # out of sight; closing only to open again as a newer version
        self.come_up = False              # in front of everything, because someone asked for it
        self.begun = time.monotonic()
        self.folder = folder
        self.options: dict[str, Any] = dict(self.DEFAULTS)
        if folder:
            kept = read_json(folder / "settings.json", {})
            if isinstance(kept, dict):
                self.options |= {k: v for k, v in kept.items() if k in self.options and isinstance(v, type(self.options[k]))}
        self.theme = self.read_theme()

    # ---- the page

    def functions(self) -> list[Any]:
        """The only things the page can ask of the app."""
        return [self.poll, self.set_theme, self.adopt_theme, self.open_app, self.set_option, self.arrive, self.choose_files, self.choose_folder, self.copy,
                self.drag_out, self.show, self.play, self.send, self.get_app, self.front, self.leave, self.make_way]

    def view(self) -> dict[str, Any]:
        return {}

    def dress(self, html: str) -> str:
        """A last chance to change the page before it's shown."""
        return html

    def poll(self, seen: int) -> dict[str, Any] | None:
        """What to show, answered as soon as it differs from what was last seen: nothing runs while nothing happens."""
        with self.lock:
            self.lock.wait_for(lambda: self.version != seen or self.finished, timeout=25)
            if seen == self.version:
                return None
            return {"version": self.version,
                    "view": {"theme": self.theme, "notice": self.notice, "refused": self.refused, "options": self.options, "apps": self.home.apps() if self.home else installed(), **self.view()}}

    def change(self) -> None:
        with self.lock:
            self.version += 1
            self.lock.notify_all()
        if self.home:
            self.home.room_changed()

    def keep(self) -> None:
        self.change()
        if self.folder:
            try:
                write_json(self.folder / "settings.json", self.options)
            except OSError:
                pass   # not remembered next time; nothing else depends on it

    def set_option(self, name: str, value: Any) -> None:
        if name in self.DEFAULTS and isinstance(value, type(self.DEFAULTS[name])):
            self.options[name] = value
            self.keep()

    @staticmethod
    def read_theme() -> str:
        theme = read_json(shared() / "suite.json", {}).get("theme", "")
        return theme if theme in {"light", "dark"} else ""

    def set_theme(self, theme: str) -> None:
        """Light or dark, for all the apps at once."""
        if self.home:
            return self.home.set_theme(theme)
        if theme in {"light", "dark"}:
            self.theme = theme
            write_json(shared() / "suite.json", {"theme": theme})
            tint(self.window, theme)
            self.change()
            for app in installed():
                if app != MINE and (address := read_json(_cards() / f"{app}.json", {}).get("address")):
                    threading.Thread(target=_ask, args=(address, "adopt_theme"), daemon=True).start()

    def adopt_theme(self) -> None:
        """Another app of the suite was switched to light or dark."""
        self.theme = self.read_theme()
        self.change()

    def open_app(self, which: str) -> None:
        """Another app of the suite, or where to get it."""
        if self.home:
            self.home.bring(which, [], {})
        elif not send_to(which, [], {}):
            self.get_app(which)

    def refuse(self, names: list[str]) -> None:
        """Says which files it can't open."""
        if names:
            some = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            self.refused = {"n": self.refused["n"] + 1, "text": f"File type not supported: {some}"}
            self.change()

    def say(self, notice: str) -> None:
        self.notice = notice
        self.change()

    # ---- files

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        """Files that were chosen, dropped, or sent by another app."""

    def choose_files(self) -> None:
        import webview
        endings = {"sound": SOUND, "video": VIDEO, "picture": PICTURE}
        kinds = ";".join(f"*.{e}" for k in sorted(self.OPENS) for e in sorted(endings[k]))
        found = self.window and self.window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True, file_types=(f"Files it can open ({kinds})", "All files (*.*)"))
        if found:
            self.arrive([str(f) for f in found])

    def choose_folder(self, option: str = "folder") -> None:
        import webview
        if option not in self.options:
            return
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=self.options[option])
        if found:
            self.options[option] = str(found if isinstance(found, str) else found[0])
            self.keep()

    def file_of(self, path: str) -> Path:
        """A file the page names. Only ones the app has shown it can be asked for."""
        if path not in link.by_path or not Path(path).is_file():
            raise Problem("That file isn't there any more. It may have been moved or deleted.")
        return Path(path)

    def copy(self, path: str) -> None:
        copy_file(self.file_of(path))

    def drag_out(self, path: str) -> None:
        drag_out(self.window, self.file_of(path))

    def show(self, path: str) -> None:
        show_in_folder(self.file_of(path))

    def play(self, path: str) -> None:
        play(self.file_of(path))

    def send(self, to: str, paths: list[str], extra: dict | None = None) -> bool:
        """Opens files in another app of the suite. False when that app isn't on this computer."""
        files = [str(self.file_of(p)) for p in paths]
        return self.home.bring(to, files, extra or {}) if self.home else send_to(to, files, extra or {})

    def told(self, app: str) -> dict[str, Any]:
        """How another app is set up: where it saves, say."""
        if self.home:
            return self.home.options_of(app)
        kept = read_json(updater.data_folder().with_name("Studio" if app == "studio" else APPS[app]) / "settings.json", {}) if self.folder else {}
        return kept if isinstance(kept, dict) else {}

    def get_app(self, which: str) -> None:
        if which in APPS:
            webbrowser.open("https://github.com/taylorweeks/t-studio/releases/latest")     # it has them all

    def front(self) -> None:
        """Brings the window up, from wherever it is."""
        if self.home:
            return self.home.front_room(self.id)
        if self.window:
            self.hidden = False
            self.window.show()
            above(self.window)

    # ---- the window

    def dropped(self, event: dict[str, Any]) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        if paths := [f["pywebviewFullPath"] for f in files if f.get("pywebviewFullPath")]:
            self.arrive(paths, {"how": "dropped"})

    def showing(self) -> bool:
        """Whether anyone is looking. There's little to do while nobody is."""
        app = self.home or self
        return not getattr(app, "hidden", False)

    def leave(self) -> None:
        """It's being uninstalled."""
        threading.Timer(0.3, self.quit).start()

    def make_way(self) -> None:
        """A newer version was downloaded and opened: it takes this one's place."""
        if self.window and self.window.confirm_close:
            raise Problem("It's busy.")
        self.leave()

    def quit(self) -> None:
        """Closes for good, also when closing the window only hides it."""
        if self.home:
            return self.home.quit()
        self.leaving = True
        if self.window:
            self.window.destroy()

    def menu(self) -> list[Any]:
        """What the File menu has, as (name, what it does)."""
        return [("Choose files", self.choose_files)]

    def busy(self, is_busy: bool, what: str = "") -> None:
        if self.home:
            return self.home.room_busy(self.id, is_busy)
        if self.window:
            self.window.confirm_close = is_busy

    def started(self) -> None:
        """When the window is there."""

    def closing(self) -> bool:
        """Whether the window may close now."""
        return True

    # Apps that stay on when their window closes would never get to the moment an update goes in. They make one themselves.

    def tuck_away(self) -> bool:
        """What closing the window does then: it hides, or the app closes just long enough to come back as a newer version."""
        if self.may_renew():
            self.returning = True
            return True
        self.hidden = True
        self.window.hide()
        return False

    def may_renew(self) -> bool:
        if AGAIN in sys.argv and time.monotonic() - self.begun < UPDATES_EVERY:
            return False                         # it only just did
        return bool(self.folder and updater.waiting())

    def quiet(self) -> bool:
        """Whether nobody would miss it for a few seconds."""
        return True

    def renew(self) -> None:
        """Out of sight, with a newer version ready."""
        if self.hidden and not self.leaving and self.may_renew() and self.quiet():
            self.returning = True
            self.quit()

    def close(self) -> None:
        self.finished = True
        self.change()

    # ---- staying current

    def keep_current(self) -> None:
        updater.tidy()
        sweep()
        while True:
            self.check_for_updates(quietly=True)
            for i in range(1, UPDATES_EVERY // 30):
                time.sleep(30)
                self.renew()
                if i % (LOOK_EVERY // 30) == 0:
                    self.look_for_newer()

    def look_for_newer(self) -> None:
        if updater.waiting():
            return
        try:
            if found := updater.prepare():
                self.say(found)
        except Exception as error:       # no internet, say: it looks again later
            print(f"updates: {error}", file=sys.stderr)

    def update_now(self) -> None:
        """Closes, and opens again as the newer version that's ready."""
        if not updater.waiting():
            raise Problem("It isn't ready yet. Try again in a minute.")
        self.come_up = self.returning = True
        self.leaving = True
        threading.Timer(0.2, self.quit).start()

    def refresh_parts(self) -> None:
        """Anything besides the app itself that goes out of date."""

    def check_for_updates(self, quietly: bool = False) -> None:
        before, problem, found = self.notice, None, ""
        if not quietly:
            self.say("Checking for updates")
        for step in (self.refresh_parts, updater.prepare):
            try:
                found = step() or found
            except Exception as error:
                problem = error
        if found:
            self.say(found)
        elif not quietly:
            self.say(f"Couldn't check for updates. {problem}" if problem else "Everything is up to date.")
        elif self.notice != before:
            self.change()


class Projects(App):
    """An app whose work is kept as you go, and picked up again where it was. What's saved as a project gets a file of its own, in the folder
    for that, and is kept there from then on."""

    MAKES = "video"

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.projects = (folder or Path(tempfile.mkdtemp(prefix="suite-"))) / "projects"
        self.wip: Path = self.projects.parent / "WIP"    # where project files go
        self.files: dict[str, str] = {}              # a project, and its file
        self.arrivals: list[dict[str, Any]] = []     # files on their way into the page
        self.count = 0

    def functions(self) -> list[Any]:
        return [*super().functions(), self.links, self.taken, self.choose_elsewhere, self.save_project, self.open_project, self.list_projects, self.keep_project]

    def choose_elsewhere(self) -> str:
        """Another folder, for this one export."""
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=self.options["folder"])
        self.elsewhere = str(found if isinstance(found, str) else found[0]) if found else ""
        return self.elsewhere

    def folder_for(self, how: dict[str, Any]) -> Path:
        """Where an export goes: the usual folder, or the one that was chosen for it."""
        return Path(self.elsewhere if how.get("elsewhere") and getattr(self, "elsewhere", "") else self.options["folder"])

    def view(self) -> dict[str, Any]:
        return {"arrivals": self.arrivals, "kept": {id: Path(p).stem for id, p in self.files.items()}}

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        cannot: list[str] = []
        with self.lock:
            for path in map(Path, paths):
                inside = sorted(path.iterdir()) if path.is_dir() else [path]
                for one in inside:
                    if (look_into(one) if one == path else kind(one)) not in self.OPENS | {"project"} or not one.is_file():
                        if one == path:
                            cannot.append(one.name)
                        continue
                    if "suite-" in one.parent.name and one.parent.parent == Path(tempfile.gettempdir()):   # pasted: keep it for good
                        kept = free_name(self.projects.parent / "pasted", one.stem, one.suffix.lstrip("."))
                        kept.write_bytes(one.read_bytes())
                        one = kept
                    self.count += 1
                    self.arrivals.append({"n": self.count, "path": str(one), "kind": kind(one), "link": link(one), "name": one.name, "extra": extra or {}})
            self.change()
        self.refuse(cannot)

    def taken(self, n: int) -> None:
        with self.lock:
            self.arrivals = [a for a in self.arrivals if a["n"] > n]
            self.change()

    def links(self, paths: list[str]) -> dict[str, str]:
        """Where the page finds each file. Nothing for one that's gone."""
        return {p: link(p) if Path(p).is_file() else "" for p in paths}

    def _project(self, id: str) -> Path:
        if not re.fullmatch(r"[\w-]{1,60}", id):
            raise Problem("There's no such project.")
        return self.projects / f"{id}.json"

    def _file(self, id: str) -> Path | None:
        """The project's own file, as long as that's there."""
        file = self.files.get(id)
        if file and not Path(file).is_file():
            del self.files[id]
            file = None
        return Path(file) if file else None

    def save_project(self, id: str, title: str, data: dict, look: str = "") -> None:
        """Keeps it as it is now, with each change."""
        file = self._file(id)
        write_json(self._project(id), {"title": title, "data": data, "file": str(file or "")})
        if file:
            look = look or read_json(file, {}).get("look", "")
            write_json(file, {"kind": self.MAKES, "id": id, "title": file.stem, "look": look, "data": data})

    def keep_project(self, id: str, title: str, data: dict, look: str = "") -> str:
        """Saves it as a project, or gives it another name. Returns the name it got."""
        title, file = safe_name(title) or "Untitled", self._file(id)
        self._project(id)
        try:
            if not file or file.stem != title:
                there = free_name(self.wip, title, "studio")
                if file:
                    os.replace(file, there)
                file = there
        except OSError as error:
            raise Problem(f"Couldn't save to {self.wip}. {error.strerror or error}") from error
        self.files[id] = str(file)
        link(file)
        self.save_project(id, file.stem, data | {"title": file.stem}, look)
        self.change()
        return file.stem

    def open_project(self, id: str = "") -> dict | None:
        """One by its id or its file, or the last one that was worked on."""
        if kind(id) == "project":
            found = read_json(Path(id), None)
            if not isinstance(found, dict) or not isinstance(found.get("data"), dict) or found.get("kind") != self.MAKES:
                raise Problem("This project can't be read.")
            own = str(found.get("id", ""))
            before = self._file(own) or next((Path(p) for p in [read_json(self._project(own), {}).get("file", "")] if p and Path(p).is_file()), None) if re.fullmatch(r"[\w-]{1,60}", own) else None
            if not re.fullmatch(r"[\w-]{1,60}", own) or (before and before != Path(id)):       # a copy of another one
                own = secrets.token_hex(5)
            self.files[own], title = id, Path(id).stem
            data = found["data"] | {"title": title}
            self.save_project(own, title, data)
            self.change()
            return {"id": own, "title": title, "data": data}
        if not id:
            id = next((p.stem for p in sorted(self.projects.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)), "")
        found = read_json(self._project(id), None) if id else None
        if found and found.get("file") and Path(found["file"]).is_file():
            return self.open_project(found["file"])
        return found and {"id": id, "title": found.get("title"), "data": found.get("data")}

    def list_projects(self) -> list[dict[str, Any]]:
        """The saved ones, then what was only kept because you worked on it."""
        def newest(where: Path, ending: str) -> list[Path]:
            return sorted(where.glob(f"*.{ending}"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
        saved = [{"id": str(p), "title": p.stem, "at": p.stat().st_mtime, "kept": True, "own": next((i for i, f in self.files.items() if f == str(p)), "")} for p in newest(self.wip, "studio")]
        return saved + [{"id": p.stem, "title": found.get("title") or "Untitled", "at": p.stat().st_mtime, "kept": False, "own": p.stem} for p in newest(self.projects, "json")
                        if (found := read_json(p, None)) and not (found.get("file") and Path(found["file"]).is_file())]

    def project_moved(self, old: str, new: str) -> None:
        """A project's file got another name in the Library, or went to the bin."""
        for id in [i for i, f in self.files.items() if f == old]:
            self.files.pop(id)
            if new:
                self.files[id] = new
            kept = read_json(self._project(id), {})
            if kept:
                write_json(self._project(id), kept | {"file": new})
        self.change()


# ---------------------------------------------------------------- the other apps

def _cards() -> Path:
    folder = shared() / "apps"
    folder.mkdir(exist_ok=True)
    return folder


def itself() -> list[str]:
    """What starts this app."""
    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(sys.argv[0]).resolve())]
    if MAC and getattr(sys, "frozen", False):
        command = [str(updater.place() or sys.executable)]
    return command


def register(address: str) -> None:
    """Leaves word of where this app is, for the others to find it."""
    write_json(_cards() / f"{MINE}.json", {"command": itself(), "address": address})


def installed() -> list[str]:
    return [a for a in APPS if (card := read_json(_cards() / f"{a}.json", None)) and Path(card["command"][-1]).exists()]


def _ask(address: str, name: str, *arguments: Any) -> bool:
    try:
        request = urllib.request.Request(f"{address}do/{name}", json.dumps(arguments).encode())
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy: it's this computer
        with opener.open(request, timeout=3) as reply:
            return "value" in json.loads(reply.read())
    except (OSError, ValueError):
        return False


def send_to(app: str, paths: list[str], extra: dict) -> bool:
    if app not in APPS or not (card := read_json(_cards() / f"{app}.json", None)) or not Path(card["command"][-1]).exists():
        return False
    if _ask(card["address"], "arrive", paths, extra):
        _ask(card["address"], "front")
        return True
    write_json(shared() / "inbox" / f"{app}.json", {"paths": paths, "extra": extra, "at": time.time()})
    command = card["command"]
    clean = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")} | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(["open", command[0]] if command[0].endswith(".app") else command, env=clean, close_fds=True)
    return True


def _inbox() -> dict | None:
    path = shared() / "inbox" / f"{MINE}.json"
    found = read_json(path, None)
    path.unlink(missing_ok=True)
    return found if found and time.time() - found.get("at", 0) < 120 else None


# ---------------------------------------------------------------- starting

def tell(text: str) -> None:
    """Something to say when there's no window to say it in."""
    print(text, file=sys.stderr)
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x10)


def above(window: Any) -> None:
    """Puts it above the other windows. On Windows that's left to the window's own thread: done from here, each of the two could end up
    waiting for the other, and the app would hang."""
    if not WINDOWS:
        window.restore()
        window.on_top = True
        window.on_top = False
        return
    try:
        import ctypes

        from System import Action
        form = window.native

        def raise_it() -> None:
            handle = form.Handle.ToInt64()
            if ctypes.windll.user32.IsIconic(ctypes.c_void_p(handle)):
                ctypes.windll.user32.ShowWindow(ctypes.c_void_p(handle), 9)      # as large as it was before it was minimized
            form.TopMost = True
            form.TopMost = False
            form.Activate()
        form.BeginInvoke(Action(raise_it))
    except Exception as error:
        print(f"above: {error}", file=sys.stderr)


def allow_camera(window: Any) -> None:
    """On Windows: the app's own page may use the camera and the microphone. (Otherwise it would ask each time it opens.) A Mac asks by itself, once."""
    if not WINDOWS or not window:
        return
    try:
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind as Kind
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as State
        from System import Action
        form = window.native

        def asked(_: Any, about: Any) -> None:
            if str(about.Uri).startswith("http://127.0.0.1:") and about.PermissionKind in (Kind.Camera, Kind.Microphone):
                about.State = State.Allow

        def set_up() -> None:
            form.browser.webview.CoreWebView2.PermissionRequested += asked
        form.Invoke(Action(set_up))
    except Exception as error:
        print(f"camera: {error}", file=sys.stderr)       # then Windows asks


def tint(window: Any, theme: str) -> None:
    """The bar at the top gets the page's own color, so the window is one piece. Windows 10 only does light or dark."""
    if MAC and window:
        import mac
        return mac.tint(window, theme, BACK)
    if not WINDOWS or not window:
        return
    try:
        import ctypes

        from System import Action
        form = window.native

        def paint() -> None:
            dark = theme == "dark" or not theme and form.is_dark_theme()
            red, green, blue = bytes.fromhex(BACK[dark][1:])
            for what, value in ((20, int(dark)), (35, red | green << 8 | blue << 16)):       # dark mode, and the bar's color
                ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(form.Handle.ToInt64()), what, ctypes.byref(ctypes.c_int(value)), 4)
        form.BeginInvoke(Action(paint))
    except Exception as error:
        print(f"tint: {error}", file=sys.stderr)         # then it's Windows' own


def finish(app: App) -> None:
    app.close()
    if app.folder:   # (not while it's only being tested)
        updater.install()
        if app.returning:
            app.returning = False
            open_again(app.come_up)


def open_again(in_front: bool = False) -> None:
    """The one that's in place now takes over, out of sight. This one's word of where it is goes first, or the new one would leave it to this one."""
    try:
        patiently(os.unlink, _cards() / f"{MINE}.json")
    except OSError:
        pass                                # it opens all the same
    command = itself()
    more = [] if in_front else [HIDDEN, AGAIN]
    subprocess.Popen(["open", *([] if in_front else ["-g"]), "-n", command[0], *(["--args", *more] if more else [])] if command[0].endswith(".app") else [*command, *more],
                     env=home._environment(), close_fds=True)


def run_window(app: App, mounts: dict[str, Any], address: str, storage: Path, work: Any = None) -> None:
    import webview
    from webview.dom import DOMEventHandler
    from webview.menu import Menu, MenuAction

    app.window = webview.create_window(
        NAME, url=address, width=app.SIZE[0], height=app.SIZE[1], min_size=app.SMALLEST, text_select=True,
        hidden=HIDDEN in sys.argv,
        background_color=BACK[app.theme == "dark"],
        localization={"global.quitConfirmation": f"Close {NAME}? What it's working on now will stop.", "global.quit": "Close"})
    for other in mounts.values():
        other.window = app.window

    def loaded() -> None:
        app.window.dom.document.events.drop += DOMEventHandler(app.dropped, prevent_default=True)
        app.started()
        tint(app.window, app.theme)
    app.window.events.loaded += loaded
    app.window.events.closing += app.closing
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    if MAC:   # Quit on a Mac ends the program without coming back to main, so what's done last is done as it goes
        from Foundation import NSNotificationCenter
        app.quits = NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            "NSApplicationWillTerminateNotification", None, None, lambda _: finish(app))
    storage.mkdir(parents=True, exist_ok=True)

    def apart(what: Any) -> Any:
        return lambda: threading.Thread(target=what, daemon=True).start()
    menu = [Menu("File", [MenuAction(name, what) for name, what in app.menu()]),
            Menu("Help", [MenuAction("Check for updates", apart(app.check_for_updates))])]
    if WINDOWS and app.PLAIN_WINDOW:
        menu = []                                    # a bar that's always light. What it has is under the page's own button
    webview.start(work, gui="edgechromium" if WINDOWS else None, private_mode=False, storage_path=str(storage), menu=menu,
                  icon=None if WINDOWS else str(bundled("icon.png")))


def self_test(make: Any, check: Any, report: Path | None) -> int:
    """The finished app checked on the computer that built it: its own checks first, then its window."""
    import faulthandler
    out = open(report, "w", encoding="utf-8", buffering=1) if report else sys.stdout  # noqa: SIM115

    class Lines(list):
        def append(self, line: str) -> None:     # as it goes, so that what was reached is known whatever happens
            super().append(line)
            print(line, file=out, flush=True)
    lines = Lines()
    result = {"code": 1}
    try:
        faulthandler.dump_traceback_later(600, exit=True, file=out)      # nothing takes this long: it says where everything is, and ends
    except (OSError, ValueError):
        pass
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        os.environ["SUITE_FOLDER"], os.environ["SUITE_HOME"] = str(folder / "shared"), str(folder / "home")
        mounts = make(None)
        app = mounts[""]

        def wait(script: str, what: str, seconds: float = 60) -> Any:
            end, last = time.time() + seconds, None
            while time.time() < end:
                try:
                    if last := app.window.evaluate_js(script):
                        return last
                except Exception as error:   # not ready yet
                    last = error
                time.sleep(0.2)
            raise RuntimeError(f"the window didn't {what} ({last!r})")

        def work() -> None:
            try:
                wait("document.body && document.body.dataset.ready === 'yes'", "draw")
                lines.append("OK  window")
                check(app, folder, wait, lines)
                result["code"] = 0
            except Exception as error:
                lines.append(f"FAILED  {type(error).__name__}: {error}")
            finally:
                app.window.confirm_close = False
                app.finished = True
                app.window.destroy()

        try:
            run_window(app, mounts, serve(mounts), folder / "window", work)
        except Exception as error:
            lines.append(f"FAILED  {type(error).__name__}: {error}")
            result["code"] = 1
        for one in mounts.values():
            one.close()                  # nothing it started may go on without it
    faulthandler.cancel_dump_traceback_later()
    if report:
        print("\n".join(lines))
        out.close()
    return result["code"]


def after(flag: str) -> str | None:
    rest = sys.argv[sys.argv.index(flag) + 1:]
    return rest[0] if rest else None


def _main(make: Any, check: Any) -> int:
    for name in ("stdout", "stderr"):   # a Windows app has no console, and some libraries expect one
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if "--self-test" in sys.argv:       # the build scripts
        report = after("--self-test")
        return self_test(make, check, Path(report) if report else None)
    if "--check" in sys.argv:           # an older version, asking whether this one runs here
        try:
            make(None)
            return 0 if bundled("look.js").is_file() else 1
        except Exception as error:
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 1
    if "--serve" in sys.argv:           # the page only, for the tests and for working on it in a browser
        mounts = make(Path(after("--serve") or tempfile.mkdtemp()))
        address = serve(mounts)
        register(address)
        print(address, flush=True)
        threading.Event().wait()
    if "--update-from" in sys.argv:     # the update test on GitHub (tests/update_for_real.py)
        try:
            updater.hold()
            updater.prepare(source=after("--update-from") or "")
            return 0 if updater.install() else 1
        except Exception as error:
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 1

    if home.UNINSTALL in sys.argv:      # Windows' own list of apps
        home.uninstall()
        return 0
    came_from = after(home.MOVED) if home.MOVED in sys.argv else None
    files = [str(Path(a).resolve()) for a in sys.argv[1:] if not a.startswith("-") and a != came_from and Path(a).is_file()]
    waiting = _inbox()
    card = read_json(_cards() / f"{MINE}.json", None)
    if card and home.is_newer() and _ask(card["address"], "make_way"):   # an older one is open, and this is a new download
        end = time.time() + 20
        while not updater.alone() and time.time() < end:
            time.sleep(0.2)
    if card and _ask(card["address"], "front"):   # it's open already: that one takes it from here
        if waiting:
            _ask(card["address"], "arrive", waiting["paths"], waiting["extra"])
        if files:
            _ask(card["address"], "arrive", files, {})
        return 0
    updater.hold()
    if updater.move_in() or home.move_in(files):
        return 0
    if WINDOWS:
        threading.Thread(target=home.settled, args=(came_from,), daemon=True).start()
    mounts = make(updater.data_folder())
    app, address = mounts[""], serve(mounts)
    register(address)
    if waiting:
        app.arrive(waiting["paths"], waiting["extra"])
    if files:
        app.arrive(files)
    threading.Thread(target=app.keep_current, daemon=True).start()
    try:
        run_window(app, mounts, address, updater.data_folder() / "window")
    except Exception as error:
        if WINDOWS:
            tell(f"{NAME} couldn't open its window ({error}). Install Microsoft Edge WebView2 from the page that "
                 "opens next, then open the app again.")
            webbrowser.open(WEBVIEW2)
        else:
            tell(f"{NAME} couldn't open its window ({error}).")
        return 1
    finish(app)
    return 0


def main(make: Any, check: Any) -> None:
    """`make` gives the app (and any others inside it) for a folder to keep things in; `check` tests its window."""
    code = _main(make, check)
    sys.stdout.flush()
    os._exit(code)   # at once: an update may just have moved the files that a slower goodbye would still read
