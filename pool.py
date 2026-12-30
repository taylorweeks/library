"""The media pool: everything in your clips folder and the folders you add, and whatever you get from a link."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import engine
import media
import shell
from shell import Problem, kind, known_folder

if TYPE_CHECKING:
    from app import VideoEditor

EVERY = 4            # seconds between looks at the folders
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
        self.all: list[shell.File] = []
        self.version, self.ready, self.next = 0, False, 1
        self.now = threading.Event()
        self.getting: list[dict[str, Any]] = []
        self.stops: dict[int, threading.Event] = {}
        threading.Thread(target=self.watch, daemon=True).start()

    def functions(self) -> list[Any]:
        return [self.media, self.thumb, self.add_folder, self.drop_folder, self.get, self.stop_getting, self.choose_media, self.import_files, self.forget_file]

    def view(self) -> dict[str, Any]:
        return {"version": self.version, "folders": self.folders(), "getting": [dict(g) for g in self.getting], "types": {t: list(sizes) for t, sizes in TYPES.items()}}

    # ---- the folders

    def folders(self) -> list[dict[str, Any]]:
        """The Clip Recorder's folder, wherever you told it to save, then what came from links, then the ones you added."""
        def where(app: str, usual: str) -> str:
            folder = self.editor.told(app).get("folder")
            return folder if isinstance(folder, str) and folder else str(known_folder("Videos") / usual)
        ours = [(where("clip-recorder", "Clips"), "Clips"), (where("recorder", "Recordings"), "Recordings")]
        if self.editor.home:
            ours += [(str(self.from_links("mp4").parent), "Downloaded"), (str(Path(self.editor.options["folder"]).parent), "Finished Projects")]
        else:
            ours.append((str(self.from_links("")), "From links"))
        return [{"path": p, "name": n, "yours": False} for p, n in ours] + [
            {"path": p, "name": Path(p).name or p, "yours": True} for p in self.editor.options["pool"] if p not in {q for q, _ in ours}]

    def from_links(self, type: str) -> Path:
        if self.editor.home:
            import places
            return places.downloaded(type not in engine.VIDEO)
        return known_folder("Videos") / "From links"

    def watch(self) -> None:
        while not self.editor.finished:
            seen: dict[str, shell.File] = {}
            for folder in self.folders():
                for file in shell.look_through(folder["path"]):
                    if file.kind != "project":
                        seen.setdefault(file.path, file)
            for path in self.editor.options["imported"]:
                try:
                    about = os.stat(path)
                    seen.setdefault(path, shell.File(path, Path(path).stem, kind(path), about.st_mtime, about.st_size, Path(path).parent.name))
                except OSError:
                    pass                     # not there now. It may be back later, with its drive
            order = {p: i for i, p in enumerate(self.editor.options["imported"])}      # what was just brought in comes first
            files = sorted(seen.values(), key=lambda f: (order.get(f.path, -1), f.at), reverse=True)
            if files != self.all or not self.ready:
                self.all, self.ready = files, True
                self.change()
            if self.now.wait(EVERY if self.editor.showing() else 30):
                shell.look_afresh()
            self.now.clear()

    def change(self) -> None:
        self.version += 1
        self.editor.change()

    def media(self, folder: str, words: str, count: int) -> dict[str, Any]:
        """What's in one of the folders, or in all of them, newest first."""
        looked = words.lower().split()
        within = folder.rstrip("\\/") + os.sep if folder else ""
        found = [f for f in self.all if f.path.startswith(within) and all(w in f"{f.name} {f.folder}".lower() for w in looked)]
        return {"files": [{"path": f.path, "name": Path(f.path).name, "title": f.name, "kind": f.kind, "at": f.at, "folder": f.folder, "mine": f.path in self.editor.options["imported"], "link": shell.link(f.path)}
                          for f in found[:max(0, count)]], "found": len(found), "ready": self.ready}

    def thumb(self, path: str) -> dict[str, str]:
        source = self.editor.file_of(path)
        length = shell.clock(media.probe(source).duration) if kind(source) != "picture" else ""
        try:
            return {"src": shell.link(media.thumbnail(source)), "length": length}
        except Problem:
            return {"src": "", "length": length}     # a song without a cover

    def add(self, folders: list[str]) -> None:
        have = {f["path"] for f in self.folders()}
        if new := [f for f in dict.fromkeys(folders) if f not in have]:
            self.editor.options["pool"] = [*self.editor.options["pool"], *new]
            self.editor.keep()
        self.now.set()

    # Files that are somewhere else are only pointed at, not copied.

    def import_files(self, paths: list[str]) -> None:
        there = {f.path for f in self.all}
        for path in paths:
            shell.link(path)
        new = [str(self.editor.file_of(p)) for p in paths if "suite-" not in Path(p).parent.name]
        if new := [p for p in new if p not in there and kind(p) in {"video", "sound", "picture"}]:
            self.editor.options["imported"] = [*(p for p in self.editor.options["imported"] if p not in new), *new][-500:]
            self.editor.keep()
            self.now.set()

    def forget_file(self, path: str) -> None:
        self.editor.options["imported"] = [p for p in self.editor.options["imported"] if p != path]
        self.editor.keep()
        self.now.set()

    def choose_media(self) -> None:
        import webview
        window = self.editor.window
        found = window and window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=(shell.every_kind(), "All files (*.*)"))
        paths = [str(f) for f in found or []]
        self.editor.refuse([Path(p).name for p in paths if not shell.look_into(p)])
        self.import_files(paths)

    def add_folder(self) -> str:
        """The folder that was chosen, or nothing."""
        import webview
        window = self.editor.window
        found = window and window.create_file_dialog(webview.FileDialog.FOLDER)
        if not found:
            return ""
        folder = str(Path(found if isinstance(found, str) else found[0]))
        self.add([folder])
        return folder

    def drop_folder(self, folder: str) -> None:
        self.editor.options["pool"] = [f for f in self.editor.options["pool"] if f != folder]
        self.editor.keep()
        self.now.set()

    # ---- from a link

    def get(self, text: str, type: str, size: str) -> None:
        links = links_in(text)
        if not links:
            raise Problem("That isn't a link. Copy it from the address bar, then paste it here.")
        if type not in TYPES:
            raise Problem("It can't be saved as that.")
        number = TYPES[type].get(size)
        settings = engine.Settings(fmt=type, folder=self.from_links(type), audio_kbps=None if type in engine.VIDEO else number, max_height=number if type in engine.VIDEO else None, as_is=True)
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
        self.now.set()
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
        self.now.set()
