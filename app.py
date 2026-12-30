"""Library: everything you made or downloaded, newest first, one click from the app that it's for."""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import background
import media
import shell
from shell import Problem, kind, known_folder
from updater import WINDOWS

EVERY = 5            # seconds between looks at the folders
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


def look_through(folder: str, deep: int = 5) -> list[File]:
    """The videos, pictures and sounds in a folder and the ones inside it."""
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


class Library(shell.App):
    SIZE, SMALLEST = (1080, 720), (640, 460)
    DEFAULTS = {"folders": [], "keys": "Ctrl+Alt+L", "login": False, "stay": True}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.files: list[File] = []
        self.what, self.words, self.count, self.ready = "", "", 60, False
        self.now = threading.Event()
        self.hotkey = background.Hotkey(self.up, self.taken_key)
        self.tray: background.Tray | None = None
        self.opened = 0
        threading.Thread(target=self.watch, daemon=True).start()

    def functions(self) -> list[Any]:
        return [*super().functions(), self.find, self.more, self.thumb, self.listen_to, self.remove, self.rename, self.add_folder, self.drop_folder, self.set_keys, self.hold_keys]

    def menu(self) -> list[Any]:
        return [("Add a folder", self.add_folder), ("Quit", self.quit)]

    # ---- the folders

    def standard(self) -> list[Path]:
        """Where the other apps save, wherever you told them to."""
        folders = [known_folder("Videos") / "Clips", known_folder("Videos") / "Edits", known_folder("Videos") / "Shrunk", known_folder("Pictures") / "Edits"]
        apart = known_folder("Downloads")
        for name in shell.APPS.values():
            kept = shell.read_json(shell.updater.data_folder().with_name(name) / "settings.json", {}) if self.folder else {}
            if isinstance(kept, dict) and isinstance(kept.get("folder"), str) and kept["folder"]:
                folders.append(Path(kept["folder"]))
        kept = shell.read_json(shell.updater.data_folder().with_name("Video Editor") / "converter.json", {}) if self.folder else {}
        folders.append(Path(kept["folder"]) if isinstance(kept, dict) and kept.get("folder") else apart)
        return list(dict.fromkeys(folders))

    def watch(self) -> None:
        while not self.finished:
            seen: dict[str, File] = {}
            for folder in [*self.standard(), *map(Path, self.options["folders"])]:
                for file in look_through(str(folder)):
                    seen.setdefault(file.path, file)
            files = sorted(seen.values(), key=lambda f: f.at, reverse=True)
            if files != self.files or not self.ready:
                self.files, self.ready = files, True
                self.change()
            self.now.wait(EVERY)
            self.now.clear()

    def add_folder(self) -> None:
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.arrive([str(found if isinstance(found, str) else found[0])])

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        """A folder that's dropped here is looked through from now on. So is the folder of a file."""
        folders = [str(p if p.is_dir() else p.parent) for p in map(Path, paths)]
        here = [*map(str, self.standard()), *self.options["folders"]]
        if new := [f for f in dict.fromkeys(folders) if f not in here]:
            self.options["folders"] = [*self.options["folders"], *new]
            self.keep()
        self.now.set()

    def drop_folder(self, folder: str) -> None:
        self.options["folders"] = [f for f in self.options["folders"] if f != folder]
        self.keep()
        self.now.set()

    # ---- what's shown

    def matching(self) -> list[File]:
        words = self.words.lower().split()
        return [f for f in self.files if (not self.what or f.kind == self.what) and all(w in f"{f.name} {f.folder}".lower() for w in words)]

    def view(self) -> dict[str, Any]:
        found = self.matching()
        shown = found[:self.count]
        for file in shown:
            shell.link(file.path)
        return {"files": [{"path": f.path, "name": f.name, "kind": f.kind, "at": f.at, "size": shell.size_text(f.size), "folder": f.folder} for f in shown],
                "found": len(found), "all": len(self.files), "ready": self.ready, "what": self.what, "opened": self.opened, "windows": WINDOWS}

    def find(self, what: str, words: str) -> None:
        self.what, self.words, self.count = what, words, 60
        self.change()

    def more(self) -> None:
        self.count += 60
        self.change()

    def thumb(self, path: str) -> dict[str, Any]:
        source = self.file_of(path)
        length = shell.clock(media.probe(source).duration) if kind(source) != "picture" else ""
        try:
            return {"src": shell.link(media.thumbnail(source)), "length": length}
        except Problem:
            return {"src": "", "length": length}     # a song without a cover

    def listen_to(self, path: str) -> str:
        return shell.link(self.file_of(path))

    def remove(self, path: str) -> None:
        shell.to_bin(self.file_of(path))
        self.now.set()

    def rename(self, path: str, name: str) -> None:
        source, name = self.file_of(path), shell.safe_name(name)
        target = source.with_name(name + source.suffix)
        if target != source:
            if target.exists():
                raise Problem("There's a file with that name already.")
            try:
                source.rename(target)
            except OSError as error:
                raise Problem(f"Couldn't rename it. It may be open somewhere. {error.strerror or error}") from error
        self.now.set()

    # ---- one key away

    def up(self) -> None:
        self.now.set()
        self.opened += 1             # the page goes back to the top, with everything showing
        self.what = self.words = ""
        self.count = 60
        self.change()
        self.front()

    def set_keys(self, keys: str) -> None:
        try:
            held, _ = background.parts(keys)
        except (ValueError, KeyError) as error:
            raise Problem("That key can't be used. Try Ctrl and Alt with a letter.") from error
        if not held and not keys.startswith("F"):
            raise Problem("Hold Ctrl, Alt or Shift with it, or typing that key would open the Library.")
        self.options["keys"], self.notice = keys, ""
        self.keep()
        self.hotkey.set(keys)

    def hold_keys(self) -> None:
        self.hotkey.stop()

    def taken_key(self, keys: str) -> None:
        self.say(f"Another app already uses {keys}. Choose another key under Options.")

    def set_option(self, name: str, value: Any) -> None:
        super().set_option(name, value)
        if name == "login":
            background.opens_with_computer(value)

    def started(self) -> None:
        if self.tray is None and self.folder:
            self.tray = background.Tray([("Open", self.up), ("Quit", self.quit)])
            self.hotkey.set(self.options["keys"])
            if self.options["login"]:
                background.opens_with_computer(True)      # it may have moved since

    def closing(self) -> bool:
        if WINDOWS and self.options["stay"] and self.folder and not self.leaving:
            self.window.hide()
            return False
        return True

    def close(self) -> None:
        self.hotkey.stop()
        if self.tray:
            self.tray.stop()
        super().close()
        self.now.set()


def make(folder: Path | None) -> dict[str, shell.App]:
    return {"": Library(folder)}


def check(app: Library, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app finds a file and shows it."""
    clips = known_folder("Videos") / "Clips" / ("A &lt;b&gt;game" if WINDOWS else "A <b>game")
    clips.mkdir(parents=True)
    media.run(["-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clips / "First.mp4")])
    app.now.set()
    wait("document.querySelectorAll('.file').length === 1", "show a new file")
    wait("document.querySelector('.file .shot').style.backgroundImage", "show its picture")
    wait("!document.querySelector('.file b')", "treat names as plain text", 3)
    if time.time() - app.files[0].at > 60:
        raise RuntimeError("the time is wrong")
    lines.append("OK  finds and shows files")


if __name__ == "__main__":
    shell.main(make, check)
