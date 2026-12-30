"""Media Converter: links and files in, sound or video out.

One window showing screen.html in the computer's own web view (Edge's on Windows, Safari's on a Mac), so no browser is
packed into the app. The downloading and converting is in engine.py.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import webview
from webview.dom import DOMEventHandler
from webview.menu import Menu, MenuAction

import engine
import updater
from updater import MAC, NAME, WINDOWS

WEBVIEW2 = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
SOUND_QUALITY = {"Best": None, "320 kbps": 320, "256 kbps": 256, "192 kbps": 192, "128 kbps": 128}
VIDEO_QUALITY = {"Highest available": None, "1080p": 1080, "720p": 720, "480p": 480}
THEMES = ["light", "dark"]           # or "", to go with the computer
READ_LASTS = 3600                    # seconds that what was read at a link is relied on
UPDATES_EVERY = 6 * 3600             # seconds between looks for a newer version
CLOSE_WORDS = {"global.quitConfirmation": "Close Media Converter? What it's converting now will stop.",
               "global.quit": "Close"}


def bundled(name: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / name


def kind(path: Path) -> str:
    return path.suffix.lower().lstrip(".")


def links_in(text: str) -> list[str]:
    found = []
    for word in text.split():
        word = word.strip("<>,;\"'").rstrip(".")
        if re.match(r"https?://[^/\s]+", word, re.I):
            found.append(word)
        elif re.match(r"(?i)^(?:[\w-]+\.)+[a-z]{2,}/\S+$", word):
            found.append("https://" + word)
    return found


def downloads_folder() -> Path:
    """The computer's own Downloads folder. On Windows it can have been moved, to another drive say."""
    if WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                found = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
            return Path(os.path.expandvars(found))
        except OSError:
            pass   # never moved
    return Path.home() / "Downloads"


def show_in_folder(path: Path) -> None:
    if MAC:
        subprocess.Popen(["open", "-R", str(path)] if path.exists() else ["open", str(path.parent)])
    elif WINDOWS:
        subprocess.Popen(f'explorer /select,"{path}"' if path.exists() else f'explorer "{path.parent}"')
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])


def how_many(count: int) -> str:
    return f"{count} item{'s' * (count != 1)}"


def clock(seconds: float | None) -> str:
    if not seconds:
        return ""
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def open_file(path: Path) -> None:
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(path)])


def size_text(size: float) -> str:
    """Counted the way this computer's own folders count it."""
    step = 1024 if WINDOWS else 1000
    if size < step:
        return f"{size:.0f} bytes"
    for unit in ("KB", "MB", "GB"):
        size /= step
        if round(size, 1) < step or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "KB" or size >= 100 else f"{size:.1f} {unit}"


def time_left(seconds: float) -> str:
    seconds = max(1, round(seconds))
    if seconds < 60:
        return f"{seconds} sec left"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} hr {minutes} min left" if hours else f"{minutes} min left"


@dataclass
class Item:
    id: int
    source: str | Path
    title: str
    state: str = "waiting"           # waiting, working, done, failed
    text: str = ""
    size: str = ""                   # how long it is, or how many items it has
    fraction: float | None = None
    detail: str = ""                 # how fast it's going and how long is left
    saved: Path | None = None
    several: bool = False            # it became more than one file
    had: dict = field(default_factory=dict)      # what's saved of a playlist that isn't complete yet
    settings: engine.Settings | None = None      # and how that was made
    known: dict | None = None        # what's at the link, read as soon as it was added
    read_at: float = 0
    reading: threading.Event | None = None
    wants_picture: bool = False      # has no picture of its own, as far as we know


class App:
    """What the window shows, and the work going on behind it."""

    def __init__(self, settings_file: Path | None):
        self.lock = threading.Condition()
        self.version = 0                 # goes up with each change, which is when the page redraws
        self.items: list[Item] = []
        self.next_id = 1
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None
        self.busy = 0                    # how many are being converted
        self.checking, self.notice, self.finished = threading.Lock(), "", False
        self.window: Any = None
        self.quits: Any = None
        self.settings_file = settings_file
        self.options = {"format": "mp3", "sound quality": "Best", "video quality": "1080p",
                        "folder": str(downloads_folder()), "theme": ""}
        self.readers = threading.BoundedSemaphore(4)
        self.picture, self.picture_file = "cover", ""
        if settings_file:
            try:
                kept = json.loads(settings_file.read_text("utf-8"))
                self.options |= {k: v for k, v in kept.items() if k in self.options and isinstance(v, str)}
            except (OSError, ValueError, AttributeError):
                pass
        if self.options["format"] not in engine.AUDIO + engine.VIDEO:
            self.options["format"] = "mp3"
        if self.options["theme"] not in THEMES:
            self.options["theme"] = ""

    # ---- what's shown

    def change(self) -> None:
        with self.lock:
            self.version += 1
            self.lock.notify_all()

    def keep(self) -> None:
        self.change()
        if self.settings_file:
            try:
                self.settings_file.parent.mkdir(parents=True, exist_ok=True)
                self.settings_file.write_text(json.dumps(self.options, indent=1), "utf-8")
            except OSError:
                pass   # not remembered next time; nothing else depends on it

    @property
    def is_video(self) -> bool:
        return self.options["format"] in engine.VIDEO

    def quality(self) -> tuple[dict[str, int | None], str]:
        if self.options["format"] in engine.LOSSLESS:
            return {"Full quality": None}, "Full quality"
        choices = VIDEO_QUALITY if self.is_video else SOUND_QUALITY
        chosen = self.options["video quality" if self.is_video else "sound quality"]
        return choices, chosen if chosen in choices else ("1080p" if self.is_video else "Best")

    def view(self) -> dict[str, Any]:
        choices, chosen = self.quality()
        folder, home = self.options["folder"], str(Path.home())
        running = self.thread is not None

        def text(i: Item) -> str:
            if i.state != "waiting":
                return i.text
            if i.reading and not i.reading.is_set() and not running:
                return "Reading the link"
            return " · ".join(filter(None, ["Waiting" if running else "Ready to convert", i.size]))

        return {
            "items": [{"id": i.id, "title": i.title, "state": i.state, "text": text(i), "fraction": i.fraction,
                       "detail": i.detail, "several": i.several, "incomplete": bool(i.had)}
                      for i in self.items],
            "theme": self.options["theme"],
            "picture_matters": self.is_video and any(i.wants_picture and i.state != "done" for i in self.items),
            "sound": engine.AUDIO, "video": engine.VIDEO, "format": self.options["format"],
            "qualities": list(choices), "quality": chosen, "picture": self.picture,
            "picture_name": Path(self.picture_file).name if self.picture_file else "",
            "folder": "~" + folder[len(home):] if folder == home or folder.startswith(home + os.sep) else folder,
            "folder_name": Path(folder).name or folder,
            "running": running, "stopping": running and self.cancel.is_set(),
            "notice": self.notice,
        }

    def poll(self, seen: int) -> dict[str, Any] | None:
        """What to show, answered as soon as it differs from what was last seen: nothing runs while nothing happens."""
        with self.lock:
            self.lock.wait_for(lambda: self.version != seen or self.finished, timeout=30)
            return None if seen == self.version else {"version": self.version, "view": self.view()}

    # ---- the list

    def find(self, id: int) -> Item | None:
        return next((i for i in self.items if i.id == id), None)

    def add_text(self, text: str) -> bool:
        links = links_in(text)
        self.add(*links)
        return bool(links)

    def show(self, id: int) -> None:
        if (item := self.find(id)) and item.saved:
            show_in_folder(item.saved)

    def open_file(self, id: int) -> bool:
        """Plays what was saved. When that's several files, shows them instead. False if it isn't there any more."""
        item = self.find(id)
        if not item or not item.saved or not item.saved.is_file():
            return False
        (show_in_folder if item.several else open_file)(item.saved)
        return True

    def add(self, *sources: str | Path) -> None:
        """Puts them at the top of the list, in the order given. One that's already waiting there moves up."""
        with self.lock:
            new: list[Item] = []
            for source in dict.fromkeys(sources):
                item = next((i for i in self.items if i.source == source and i.state in {"waiting", "working"}), None)
                if not item:
                    item = Item(self.next_id, source, source.name if isinstance(source, Path) else source)
                    item.wants_picture = isinstance(source, Path) and kind(source) in engine.SOUND_FILES
                    self.next_id += 1
                    new.append(item)
                elif item.state == "waiting":
                    new.append(item)
            self.to_top(new)
            for item in new:
                if not item.reading:
                    self.look(item)

    def to_top(self, items: list[Item]) -> None:
        ids = {i.id for i in items}
        self.items = items + [i for i in self.items if i.id not in ids]
        self.change()

    def look(self, item: Item) -> None:
        """Reads a link the moment it's added, so its name shows and there's less to wait for later."""
        if isinstance(item.source, Path):
            return
        item.known, item.reading = None, threading.Event()

        def read(done: threading.Event = item.reading) -> None:
            try:
                with self.readers:
                    if item not in self.items:
                        return
                    info = engine.read_link(item.source)
                entries = info.get("entries") if info.get("_type") == "playlist" else None
                size = how_many(len(entries)) if entries else clock(info.get("duration"))
                with self.lock:
                    item.known, item.read_at = info, time.time()
                    item.size, item.wants_picture = size, bool(entries) or engine.is_sound_only(info)
                    if item.state == "waiting":
                        item.title = info.get("title") or item.title
            except Exception as error:
                with self.lock:
                    if item.state == "waiting":
                        item.state, item.text = "failed", self.problem(error)
            finally:
                done.set()
                self.change()
        threading.Thread(target=read, daemon=True).start()

    @staticmethod
    def problem(error: Exception) -> str:
        if isinstance(error, engine.ConvertError):
            return str(error)
        return f"Something unexpected went wrong. {type(error).__name__}: {error}"

    def add_paths(self, paths: list[str]) -> None:
        found: list[Path] = []
        for path in map(Path, paths):
            if path.is_dir():
                found += [c for c in sorted(path.iterdir()) if kind(c) in engine.MEDIA_FILES]
            else:
                found.append(path)
        self.add(*found)

    def remove(self, id: int) -> None:
        with self.lock:
            self.items = [i for i in self.items if i.id != id or i.state == "working"]
            self.change()

    def again(self, id: int) -> None:
        with self.lock:
            item = self.find(id)
            if item and item.state in {"done", "failed"}:
                self.reset(item)
                self.to_top([item])
                if item.had:             # some of it didn't work: ask afresh, as addresses run out
                    item.known = None
                if not item.known:
                    self.look(item)

    def clear_finished(self) -> None:
        with self.lock:
            self.items = [i for i in self.items if i.state != "done"]
            self.change()

    def reset(self, item: Item) -> None:
        self.set(item, state="waiting", text="", fraction=None, saved=None, several=False)

    def set(self, item: Item, **changes: Any) -> None:
        with self.lock:
            for name, value in changes.items():
                setattr(item, name, value)
            self.change()

    # ---- converting

    def go(self) -> None:
        with self.lock:
            if self.thread:
                self.cancel.set()
                self.change()
                return
            if not any(i.state == "waiting" for i in self.items):
                return
            choices, chosen = self.quality()
            number = choices[chosen]
            settings = engine.Settings(
                fmt=self.options["format"], folder=Path(self.options["folder"]),
                picture=self.picture_file if self.picture == "choose" else self.picture,
                audio_kbps=None if self.is_video else number, max_height=number if self.is_video else None)
            self.cancel.clear()
            if self.window:
                self.window.confirm_close = True
            self.thread = threading.Thread(target=self.work, args=(settings,), daemon=True)
            self.thread.start()
            self.change()

    def work(self, settings: engine.Settings) -> None:
        """Works through the list, a few at a time, with anything added meanwhile included."""
        with self.lock:
            while True:
                waiting = [] if self.cancel.is_set() else [i for i in self.items if i.state == "waiting"]
                if waiting and self.busy < engine.AT_ONCE:
                    item = min(waiting, key=lambda i: i.id)   # first come, first served
                    self.busy += 1
                    self.set(item, state="working", fraction=None, text="Starting", detail="")
                    threading.Thread(target=self.convert, args=(item, settings), daemon=True).start()
                elif waiting or self.busy:
                    self.lock.wait()   # until something changes
                else:
                    break
            self.thread = None
            if self.window:
                self.window.confirm_close = False
            self.change()

    def convert(self, item: Item, settings: engine.Settings) -> None:
        def progress(fraction: float | None, text: str, speed: float | None = None, left: float | None = None) -> None:
            detail = " · ".join(filter(None, [speed and f"{size_text(speed)}/s", left and time_left(left)]))
            self.set(item, fraction=fraction, text=text, detail=detail)

        try:
            if item.settings != settings:
                item.had, item.settings = {}, settings
            if isinstance(item.source, Path):
                result = engine.process_file(item.source, settings, progress, self.cancel)
            else:
                while item.reading and not item.reading.wait(0.1):   # being read already: no need to ask twice
                    if self.cancel.is_set():
                        raise engine.Cancelled
                known = item.known if time.time() - item.read_at < READ_LASTS else None
                result = engine.process_link(item.source, settings, progress, self.cancel,
                                             lambda title: self.set(item, title=title), known, item.had)
            several = len(result.saved) > 1
            text = f"Saved {how_many(len(result.saved)) if several or result.failed else f'as {result.saved[-1].name}'}"
            text += f" · {size_text(sum(p.stat().st_size for p in result.saved if p.is_file()))}"
            if result.failed:
                text += f". {len(result.failed)} didn't work: " + "; ".join(result.failed[:3])
            else:
                item.had = {}            # complete, so "Convert again" means all of it
            self.set(item, state="done", text=text, saved=result.saved[-1], several=several)
        except engine.Cancelled:
            self.reset(item)
        except Exception as error:
            self.set(item, state="failed", text=self.problem(error))
        finally:
            with self.lock:
                self.busy -= 1
                self.change()

    def close(self) -> None:
        """Stops the work and gives it a moment to tidy up."""
        self.finished = True
        self.cancel.set()
        self.change()
        if thread := self.thread:
            thread.join(timeout=5)

    # ---- choices

    def set_option(self, name: str, value: str) -> None:
        if name == "theme" and value in THEMES:
            self.options[name] = value
        elif self.thread:
            return self.change()   # what's being converted keeps the settings it started with
        elif name == "format" and value in engine.AUDIO + engine.VIDEO:
            self.options["format"] = value
        elif name == "quality" and value in self.quality()[0]:
            if self.options["format"] not in engine.LOSSLESS:
                self.options["video quality" if self.is_video else "sound quality"] = value
        elif name == "picture" and value in {"cover", "wave"}:
            self.picture = value
        elif name == "picture" and value == "choose":
            kinds = "Pictures (*.jpg;*.jpeg;*.png;*.webp;*.bmp)"
            if found := self.window.create_file_dialog(webview.FileDialog.OPEN, file_types=(kinds,)):
                self.picture, self.picture_file = "choose", str(found[0])
        self.keep()

    def choose_files(self) -> None:
        kinds = ";".join(f"*.{e}" for e in sorted(engine.MEDIA_FILES))
        found = self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                               file_types=(f"Sound and video ({kinds})", "All files (*.*)"))
        self.add_paths([str(f) for f in found or []])

    def choose_folder(self) -> None:
        if found := self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=self.options["folder"]):
            self.options["folder"] = str(found if isinstance(found, str) else found[0])
            self.keep()

    # ---- staying current

    def keep_current(self) -> None:
        """Runs for as long as the app is open, out of sight."""
        updater.tidy()
        while True:
            self.check_for_updates(quietly=True)
            time.sleep(UPDATES_EVERY)

    def check_for_updates(self, quietly: bool = False) -> None:
        with self.checking:
            before = self.notice
            if not quietly:
                self.say("Checking for updates")
            sites = problem = app = None
            try:
                sites = updater.update_downloader()
            except Exception as error:
                problem = error
            threading.Thread(target=engine.warm_up, daemon=True).start()   # so the first link doesn't wait for it
            try:
                app = updater.prepare(self.pause)
            except Exception as error:
                problem = error
            if app or quietly:
                self.say(app or before)
            elif problem:
                self.say(f"Couldn't check for updates. {problem}")
            else:
                self.say("Updated. Reopen the app to use it." if sites else "Everything is up to date.")

    def say(self, notice: str) -> None:
        self.notice = notice
        self.change()

    def pause(self) -> None:
        """An update waits while your own downloads need the connection."""
        while self.thread and not self.finished:
            time.sleep(0.5)

    def dropped(self, event: dict[str, Any]) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        self.add_paths([f["pywebviewFullPath"] for f in files if f.get("pywebviewFullPath")])


def page_functions(app: App) -> list[Any]:
    """The only things the page can ask of the app."""
    return [app.poll, app.add_text, app.show, app.open_file, app.remove, app.again, app.go, app.set_option,
            app.choose_files, app.choose_folder]


def tell(text: str) -> None:
    """Something to say when there's no window to say it in."""
    print(text, file=sys.stderr)
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x10)


def finish(app: App) -> None:
    app.close()
    if app.settings_file:   # (not while it's only being tested)
        updater.install()


def close_as_it_quits(app: App) -> None:
    """Quit on a Mac ends the program without coming back to main, so what's done last is done as it goes."""
    from Foundation import NSNotificationCenter
    app.quits = NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        "NSApplicationWillTerminateNotification", None, None, lambda _: finish(app))


def run_window(app: App, storage: Path, work: Any = None) -> None:
    blank = "#0f1218" if app.options["theme"] == "dark" else "#ffffff"   # for the moment before the page is drawn
    app.window = webview.create_window(NAME, html=bundled("screen.html").read_text("utf-8"), width=640, height=560,
                                       min_size=(520, 400), background_color=blank, text_select=True,
                                       localization=CLOSE_WORDS)
    app.window.expose(*page_functions(app))

    def loaded() -> None:
        app.window.dom.document.events.drop += DOMEventHandler(app.dropped, prevent_default=True)
    app.window.events.loaded += loaded
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    if MAC:
        close_as_it_quits(app)
    storage.mkdir(parents=True, exist_ok=True)
    menu = [Menu("File", [MenuAction("Choose files", app.choose_files), MenuAction("Change folder", app.choose_folder),
                          MenuAction("Clear finished", app.clear_finished)]),
            Menu("Help", [MenuAction("Check for updates", lambda: threading.Thread(target=app.check_for_updates, daemon=True).start())])]
    webview.start(work, gui="edgechromium" if WINDOWS else None, private_mode=False,
                  storage_path=str(storage), menu=menu,
                  icon=None if WINDOWS else str(bundled("icon.png")))


def self_test(report: Path | None) -> int:
    """The finished app checked on the computer that built it: every format, then a real conversion in its window."""
    lines: list[str] = []
    result = {"code": 1}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        app = App(None)
        app.options["folder"] = str(folder / "out")

        def wait(script: str, what: str, seconds: float = 45) -> None:
            end, last = time.time() + seconds, None
            while time.time() < end:
                try:
                    if last := app.window.evaluate_js(script):
                        return
                except Exception as error:   # not ready yet
                    last = error
                time.sleep(0.2)
            raise RuntimeError(f"the window didn't {what} ({last!r})")

        def work() -> None:
            try:
                wait("document.getElementById('format').options.length === 11", "draw")
                tone = folder / "<b>tone.wav" if not WINDOWS else folder / "&lt;b&gt;tone.wav"
                engine.run_ffmpeg(["-f", "lavfi", "-i", "sine=duration=1", str(tone)], 1, None, "", threading.Event())
                app.add(tone)
                wait("document.querySelectorAll('.item').length === 1 && !document.getElementById('go').disabled",
                     "show a new item")
                app.window.evaluate_js("const f = document.getElementById('format'); f.value = 'mp4'; "
                                       "f.dispatchEvent(new Event('change', {bubbles: true}))")
                wait("document.getElementById('go').textContent === 'Convert'", "offer to convert")
                app.window.evaluate_js("document.getElementById('go').click()")
                wait("document.querySelector('.item').dataset.state === 'done'", "finish a conversion")
                wait("!document.querySelector('.item b')", "treat names as plain text", 3)
                wait("/ · [\\d.]+ [KM]B$/.test(document.querySelector('.item .text').textContent)", "show the file's size", 3)
                wait("document.getElementById('go').textContent === 'Convert'", "finish", 5)   # or it'd convert the next one too
                app.add(tone)
                wait("[...document.querySelectorAll('.item')].map((i) => i.dataset.state).join() === 'waiting,done'",
                     "put a new item on top", 3)
                if not list((folder / "out").glob("*.mp4")):
                    raise RuntimeError("the window's conversion wasn't saved")
                lines.append("OK  window")
                if not downloads_folder().is_dir():
                    raise RuntimeError(f"there's no Downloads folder at {downloads_folder()}")
                lines.append(f"OK  saves to {downloads_folder()}")
                result["code"] = 0
            except Exception as error:
                lines.append(f"FAILED  {error}")
            finally:
                app.window.confirm_close = False
                app.window.destroy()

        try:
            lines += engine.self_test()
            run_window(app, folder / "window", work)
        except Exception as error:
            lines.append(f"FAILED  {type(error).__name__}: {error}")
            result["code"] = 1
    text = "\n".join(lines)
    print(text)
    if report:
        report.write_text(text + "\n", "utf-8")
    return result["code"]


def after(flag: str) -> str | None:
    """What follows a flag on the command line."""
    rest = sys.argv[sys.argv.index(flag) + 1:]
    return rest[0] if rest else None


def main() -> int:
    for name in ("stdout", "stderr"):   # a Windows app has no console, and some libraries expect one
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if "--self-test" in sys.argv:       # the build scripts
        report = after("--self-test")
        return self_test(Path(report) if report else None)
    try:   # nobody is watching these two, so what goes wrong is only said by how they end
        if "--check" in sys.argv:           # an older version, asking whether this one runs here
            return 0 if updater.yt_dlp() and Path(engine.tool("ffmpeg")).is_file() and bundled("screen.html").is_file() else 1
        updater.hold()
        if "--update-from" in sys.argv:     # the update test on GitHub (tests/update_for_real.py)
            updater.prepare(source=after("--update-from") or "")
            return 0 if updater.install() else 1
    except Exception as error:
        if {"--check", "--update-from"} & set(sys.argv):
            print(f"{type(error).__name__}: {error}", file=sys.stderr)
            return 1
    if updater.move_in():
        return 0
    app = App(updater.data_folder() / "settings.json")
    threading.Thread(target=app.keep_current, daemon=True).start()
    try:
        run_window(app, updater.data_folder() / "window")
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


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)   # at once: an update may just have moved the files that a slower goodbye would still read
