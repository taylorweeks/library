"""Convert: links and files in, sound or video out. The downloading and converting is in engine.py."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import engine
import ffmpeg
import places
import shell
from shell import Problem, clock, links_in, size_text

SOUND_QUALITY = {"Best": None, "320 kbps": 320, "256 kbps": 256, "192 kbps": 192, "128 kbps": 128}
VIDEO_QUALITY = {"Highest available": None, "1080p": 1080, "720p": 720, "480p": 480}
READ_LASTS = 3600                    # seconds that what was read at a link is relied on


def ending(path: Path | str) -> str:
    return Path(path).suffix.lower().lstrip(".")


def how_many(count: int) -> str:
    return f"{count} item{'s' * (count != 1)}"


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


class Converter(shell.App):
    DEFAULTS = {"format": "mp3", "sound quality": "Best", "video quality": "1080p"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.items: list[Item] = []
        self.next_id = 1
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None
        self.going = 0                   # how many are being converted
        self.readers = threading.BoundedSemaphore(4)
        self.picture, self.picture_file = "cover", ""
        if self.options["format"] not in engine.AUDIO + engine.VIDEO:
            self.options["format"] = "mp3"

    def functions(self) -> list[Any]:
        return [*super().functions(), self.add_text, self.show_item, self.open_file, self.remove, self.again, self.go, self.edit, self.tags]

    # ---- what's shown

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
            "picture_matters": self.is_video and any(i.wants_picture and i.state != "done" for i in self.items),
            "sound": engine.AUDIO, "video": engine.VIDEO, "format": self.options["format"],
            "qualities": list(choices), "quality": chosen, "picture": self.picture,
            "picture_name": Path(self.picture_file).name if self.picture_file else "",
            "running": running, "stopping": running and self.cancel.is_set(),
        }

    # ---- the list

    def find(self, id: int) -> Item | None:
        return next((i for i in self.items if i.id == id), None)

    def add_text(self, text: str) -> bool:
        links = links_in(text)
        self.add(*links)
        return bool(links)

    def saved(self, id: int) -> Path:
        item = self.find(id)
        if not item or not item.saved or not item.saved.is_file():
            raise Problem("That file isn't there any more. It may have been moved or deleted.")
        return item.saved

    def show_item(self, id: int) -> None:
        if (item := self.find(id)) and item.saved:
            shell.show_in_folder(item.saved)

    def open_file(self, id: int) -> None:
        """Plays what was saved. When that's several files, shows them instead."""
        path = self.saved(id)
        (shell.show_in_folder if self.find(id).several else shell.play)(path)

    def edit(self, id: int) -> None:
        self.home.bring("video-editor", [str(self.saved(id))], {})

    def tags(self, id: int) -> None:
        self.home.bring("tag-editor", [str(self.saved(id))], {})

    def add(self, *sources: str | Path) -> None:
        """Puts them at the top of the list, in the order given. One that's already waiting there moves up."""
        with self.lock:
            new: list[Item] = []
            for source in dict.fromkeys(sources):
                item = next((i for i in self.items if i.source == source and i.state in {"waiting", "working"}), None)
                if not item:
                    item = Item(self.next_id, source, source.name if isinstance(source, Path) else source)
                    item.wants_picture = isinstance(source, Path) and ending(source) in engine.SOUND_FILES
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
                size = how_many(len(entries)) if entries else clock(info["duration"]) if info.get("duration") else ""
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

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        found: list[Path] = []
        cannot = []
        for path in map(Path, paths):
            if path.is_dir():
                found += [c for c in sorted(path.iterdir()) if ending(c) in engine.MEDIA_FILES]
            elif ending(path) in engine.MEDIA_FILES or shell.look_into(path) in {"video", "sound"}:
                found.append(path)
            else:
                cannot.append(path.name)
        self.add(*found)
        self.refuse(cannot)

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
                fmt=self.options["format"], folder=places.downloaded(not self.is_video),
                picture=self.picture_file if self.picture == "choose" else self.picture,
                audio_kbps=None if self.is_video else number, max_height=number if self.is_video else None)
            self.cancel.clear()
            self.busy(True)
            self.thread = threading.Thread(target=self.work, args=(settings,), daemon=True)
            self.thread.start()
            self.change()

    def work(self, settings: engine.Settings) -> None:
        """Works through the list, a few at a time, with anything added meanwhile included."""
        with self.lock:
            while True:
                waiting = [] if self.cancel.is_set() else [i for i in self.items if i.state == "waiting"]
                if waiting and self.going < engine.AT_ONCE:
                    item = min(waiting, key=lambda i: i.id)   # first come, first served
                    self.going += 1
                    self.set(item, state="working", fraction=None, text="Starting", detail="")
                    threading.Thread(target=self.convert, args=(item, settings), daemon=True).start()
                elif waiting or self.going:
                    self.lock.wait()   # until something changes
                else:
                    break
            self.thread = None
            self.busy(False)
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
                        raise ffmpeg.Cancelled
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
        except ffmpeg.Cancelled:
            self.reset(item)
        except Exception as error:
            self.set(item, state="failed", text=self.problem(error))
        finally:
            with self.lock:
                self.going -= 1
                self.change()

    def close(self) -> None:
        """Stops the work and gives it a moment to tidy up."""
        self.cancel.set()
        super().close()
        if thread := self.thread:
            thread.join(timeout=5)

    # ---- choices

    def set_option(self, name: str, value: str) -> None:
        if self.thread:
            return self.change()   # what's being converted keeps the settings it started with
        elif name == "format" and value in engine.AUDIO + engine.VIDEO:
            self.options["format"] = value
        elif name == "quality" and value in self.quality()[0]:
            if self.options["format"] not in engine.LOSSLESS:
                self.options["video quality" if self.is_video else "sound quality"] = value
        elif name == "picture" and value in {"cover", "wave"}:
            self.picture = value
        elif name == "picture" and value == "choose":
            import webview
            kinds = "Pictures (*.jpg;*.jpeg;*.png;*.webp;*.bmp)"
            if found := self.window and self.window.create_file_dialog(webview.FileDialog.OPEN, file_types=(kinds,)):
                self.picture, self.picture_file = "choose", str(found[0])
        self.keep()

    def choose_files(self) -> None:
        import webview
        kinds = ";".join(f"*.{e}" for e in sorted(engine.MEDIA_FILES))
        found = self.window and self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                               file_types=(f"Sound and video ({kinds})", "All files (*.*)"))
        self.arrive([str(f) for f in found or []])


def check(app: Converter, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app converts to every kind, has what YouTube and others need, and does one in its window."""
    for line in engine.self_test():
        lines.append(line)               # (one by one, as they're printed as they come)
    tone = folder / ("&lt;b&gt;tone.wav" if shell.WINDOWS else "<b>tone.wav")
    engine.run_ffmpeg(["-f", "lavfi", "-i", "sine=duration=1", str(tone)], 1, None, "", threading.Event())
    app.add(tone)
    wait("document.querySelectorAll('.item').length === 1 && !document.getElementById('go').disabled", "show a new item")
    app.window.evaluate_js("(() => { const f = document.getElementById('format'); f.value = 'mp4'; f.dispatchEvent(new Event('change', { bubbles: true })); })()")
    wait("document.getElementById('format').value === 'mp4' && view.format === 'mp4'", "choose video")
    app.window.evaluate_js("document.getElementById('go').click()")
    wait("document.querySelector('.item').dataset.state === 'done'", "finish a conversion")
    wait("!document.querySelector('.item b') && / · [\\d.]+ [KM]B$/.test(document.querySelector('.item .text').textContent)", "show names as plain text, and the size", 5)
    if not list(places.downloaded(False).glob("*tone*.mp4")):
        raise RuntimeError("the window's conversion wasn't saved")
    lines.append("OK  converts in its window")
