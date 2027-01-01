"""The editor's media: the Library, with the same folders and files, and whatever you get from a link."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import engine
import library
import places
import shell
from shell import Problem

if TYPE_CHECKING:
    from video_editor import VideoEditor

VIDEO_SIZES = {"Best": None, "2160p": 2160, "1440p": 1440, "1080p": 1080, "720p": 720, "480p": 480}
SOUND_SIZES = {"Best": None, "320 kbps": 320, "192 kbps": 192, "128 kbps": 128}
TYPES = {"mp4": VIDEO_SIZES, "mp3": SOUND_SIZES, "m4a": SOUND_SIZES, "wav": {}, "flac": {}}


def links_in(text: str) -> list[str]:
    found = []
    for word in text.split():
        word = word.strip("<>,;\"'").rstrip(".")
        if re.match(r"https?://[^/\s]+", word, re.I):
            found.append(word)
        elif re.match(r"(?i)^(?:[\w-]+\.)+[a-z]{2,}/\S+$", word):
            found.append("https://" + word)
    return list(dict.fromkeys(found))


class Pool:
    def __init__(self, editor: VideoEditor):
        self.editor = editor
        self.own: library.Library | None = None      # for an editor by itself
        self.version, self.next, self.went = 0, 1, (0, "")
        self.getting: list[dict[str, Any]] = []
        self.stops: dict[int, threading.Event] = {}

    @property
    def library(self) -> library.Library:
        """The same one that has a screen of its own: what's added in one of the two is in both."""
        if home := self.editor.home:
            found = home.rooms["library"]
        else:
            found = self.own = self.own or library.Library(None)
        if self not in found.followers:
            found.followers.append(self)
        return found

    def functions(self) -> list[Any]:
        files = self.library
        return [self.media, self.choose_media, self.add_folder, self.get, self.stop_getting, files.thumb, files.drop_folder, files.take_out, files.open_place, files.resume]

    def view(self) -> dict[str, Any]:
        return {"version": self.version, "went": self.went, "getting": [dict(g) for g in self.getting], "types": {t: list(sizes) for t, sizes in TYPES.items()}}

    def change(self) -> None:
        self.version += 1
        self.editor.change()

    def media(self, where: str, words: str, count: int) -> dict[str, Any]:
        """What's in one of the folders, as the Library shows it."""
        got = self.library.shown(where, words, count)
        return got | {"files": [f | {"title": f["name"], "name": Path(f["path"]).name, "link": shell.link(f["path"])} for f in got["files"]]}

    def take(self, paths: list[str]) -> None:
        """Files and folders from somewhere else. They're only pointed at, not copied."""
        where, cannot = self.library.take([p for p in paths if "suite-" not in Path(p).parent.name])
        self.editor.refuse(cannot)
        if where:
            self.went = self.went[0] + 1, where
            self.editor.change()

    def choose_media(self) -> None:
        import webview
        found = self.editor.window and self.editor.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=(shell.every_kind(), "All files (*.*)"))
        self.take([str(f) for f in found or []])

    def add_folder(self) -> None:
        import webview
        found = self.editor.window and self.editor.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.take([str(found if isinstance(found, str) else found[0])])

    # ---- from a link

    def get(self, text: str, type: str, size: str) -> None:
        links = links_in(text)
        if not links:
            raise Problem("That isn't a link. Copy it from the address bar, then paste it here.")
        if type not in TYPES:
            raise Problem("It can't be saved as that.")
        number = TYPES[type].get(size)
        settings = engine.Settings(fmt=type, folder=places.downloaded(type not in engine.VIDEO), audio_kbps=None if type in engine.VIDEO else number, max_height=number if type in engine.VIDEO else None, as_is=True)
        for link in links:
            if any(g["link"] == link and g["state"] == "working" for g in self.getting):
                continue
            one = {"id": self.next, "link": link, "title": link.split("://")[-1], "text": "Reading the link", "fraction": None, "state": "working"}
            self.next += 1
            self.stops[one["id"]] = threading.Event()
            self.getting = [one, *(g for g in self.getting if g["link"] != link)]
            threading.Thread(target=self.work, args=(one, settings), daemon=True).start()
        self.editor.occupied()
        self.editor.change()

    def work(self, one: dict[str, Any], settings: engine.Settings) -> None:
        last = 0.0

        def progress(fraction: float | None, text: str, speed: float | None = None, left: float | None = None) -> None:
            nonlocal last
            one.update(fraction=fraction, text=text + (f", {shell.clock(left)} left" if left else ""))
            if time.time() - last > 0.2:
                last = time.time()
                self.editor.change()

        def named(title: str) -> None:
            one["title"] = title
        try:
            result = engine.process_link(one["link"], settings, progress, self.stops[one["id"]], named)
            for path in result.saved:
                os.utime(path)               # new here, however long ago it was put online
            if result.failed:
                one.update(state="failed", text=f"{len(result.failed)} didn't work: " + "; ".join(result.failed[:3]))
            else:
                self.forget(one["id"])
        except engine.Cancelled:
            self.forget(one["id"])
        except Exception as error:
            one.update(state="failed", text=str(error) if isinstance(error, engine.ConvertError) else f"Something unexpected went wrong. {error}")
        self.library.now.set()
        self.editor.occupied()
        self.editor.change()

    def forget(self, id: int) -> None:
        self.getting = [g for g in self.getting if g["id"] != id]

    def stop_getting(self, id: int) -> None:
        """Stops one that's under way, or clears away one that didn't work."""
        if stop := self.stops.get(id):
            stop.set()
        if any(g["id"] == id and g["state"] == "failed" for g in self.getting):
            self.forget(id)
            self.editor.change()

    @property
    def working(self) -> bool:
        return any(g["state"] == "working" for g in self.getting)

    def close(self) -> None:
        for stop in self.stops.values():
            stop.set()
        if self.own:
            self.own.close()
