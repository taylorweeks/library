"""Library: everything you made or downloaded, newest first, one click from the app that it's for."""
from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import background
import media
import places
import shell
from shell import File, Problem, kind, look_through
from updater import WINDOWS

ADDED = "*"          # where files are that were added one by one
EVERY = 5            # seconds between looks at the folders


class Library(shell.App):
    SIZE, SMALLEST = (1080, 720), (640, 460)
    DEFAULTS = {"folders": [], "added": [], "keys": "Ctrl+Alt+L", "login": False, "stay": True}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.files: list[File] = []
        self.where, self.words, self.count, self.ready = "", "", 60, False
        self.tree: list[dict[str, Any]] = []
        self.now = threading.Event()
        self.hotkey = background.Hotkey(self.up, self.taken_key)
        self.tray: background.Tray | None = None
        self.opened, self.key_taken = 0, ""
        threading.Thread(target=self.watch, daemon=True).start()

    def functions(self) -> list[Any]:
        return [*super().functions(), self.find, self.more, self.thumb, self.listen_to, self.remove, self.rename, self.add_folder, self.drop_folder, self.set_keys, self.hold_keys, self.open_place, self.move_place, self.resume, self.turn_into, self.choose_media, self.take_out]

    def menu(self) -> list[Any]:
        return [("Add a folder", self.add_folder), ("Quit", self.quit)]

    # ---- the folders

    def watch(self) -> None:
        while not self.finished:
            seen: dict[str, File] = {}
            for folder in [str(places.root()), *self.options["folders"]]:
                for file in look_through(folder):
                    seen.setdefault(file.path, file)
            for path in self.options["added"]:       # files that are somewhere else are only pointed at
                try:
                    about = os.stat(path)
                    seen.setdefault(path, File(path, Path(path).stem, kind(path), about.st_mtime, about.st_size, Path(path).parent.name))
                except OSError:
                    pass
            files, tree = sorted(seen.values(), key=lambda f: f.at, reverse=True), places.tree(self.options["folders"]) + ([{"name": "Added", "path": ADDED, "subs": [], "yours": False}] if self.options["added"] else [])
            if files != self.files or tree != self.tree or not self.ready:
                self.files, self.tree, self.ready = files, tree, True
                if self.where and self.where != ADDED and not Path(self.where).is_dir():
                    self.where = ""
                self.change()
            if self.now.wait(EVERY if self.showing() else 30):
                shell.look_afresh()
            self.now.clear()

    def add_folder(self) -> None:
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.arrive([str(found if isinstance(found, str) else found[0])])

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        """What's dropped here shows up here from now on: a folder with all that's in it, or a file by itself. Nothing is moved or copied."""
        there, folders = {f.path for f in self.files}, [str(p) for p in map(Path, paths) if p.is_dir()]
        files, cannot = [], []
        for path in map(Path, paths):
            if path.is_file():
                (files if shell.look_into(path) else cannot).append(path)
        files = [str(self.for_good(p)) for p in files]
        if new := [f for f in dict.fromkeys(folders) if f not in self.options["folders"] and not Path(f).is_relative_to(places.root())]:
            self.options["folders"] = [*self.options["folders"], *new]
        if more := [f for f in dict.fromkeys(files) if f not in there]:
            self.options["added"] = [*(f for f in self.options["added"] if f not in more), *more][-1000:]
        self.keep()
        self.refuse([p.name for p in cannot])
        if new and not more:
            self.where = new[-1]
        elif more and not new:
            self.where = ADDED
        self.now.set()

    def drop_folder(self, folder: str) -> None:
        self.options["folders"] = [f for f in self.options["folders"] if f != folder]
        if self.where == folder:
            self.where = ""
        self.keep()
        self.now.set()

    def for_good(self, path: Path) -> Path:
        """What was pasted is only there for a moment: it's kept."""
        if path.parent.name.startswith("suite-") and path.parent.parent == Path(tempfile.gettempdir()):
            kept = shell.free_name(places.folder("Finished Projects", "Pictures"), path.stem, path.suffix.lstrip("."))
            kept.write_bytes(path.read_bytes())
            return kept
        return path

    def choose_media(self) -> None:
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=(shell.every_kind(), "All files (*.*)"))
        self.arrive([str(f) for f in found or []])

    def take_out(self, path: str) -> None:
        """A file that was added isn't shown any more. It stays where it is."""
        self.options["added"] = [p for p in self.options["added"] if p != path]
        if self.where == ADDED and not self.options["added"]:
            self.where = ""
        self.keep()
        self.now.set()

    def open_place(self) -> None:
        """The folder that's showing, in the computer's own way of showing it."""
        shell.play(Path(self.where) if self.where and Path(self.where).is_dir() else places.root())

    def move_place(self) -> None:
        """Studio's files go somewhere else from now on: to another drive, say."""
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.home.put_files_in(Path(found if isinstance(found, str) else found[0]))

    # ---- what's shown

    def matching(self) -> list[File]:
        words, within = self.words.lower().split(), self.where.rstrip("\\/") + os.sep if self.where else ""
        if self.where == ADDED:
            mine = set(self.options["added"])
            return [f for f in self.files if f.path in mine and all(w in f"{f.name} {f.folder}".lower() for w in words)]
        return [f for f in self.files if f.path.startswith(within) and all(w in f"{f.name} {f.folder}".lower() for w in words)]

    def view(self) -> dict[str, Any]:
        found = self.matching()
        shown = found[:self.count]
        added = set(self.options["added"])
        for file in shown:
            shell.link(file.path)
        return {"files": [{"path": f.path, "name": f.name, "kind": f.kind, "at": f.at, "size": shell.size_text(f.size), "folder": f.folder, "mine": f.path in added} for f in shown],
                "found": len(found), "all": len(self.files), "ready": self.ready, "where": self.where, "places": self.tree, "root": str(places.root()), "opened": self.opened, "key_taken": self.key_taken == self.options["keys"], "windows": WINDOWS,
                "types": list(media.PICTURES)}

    def find(self, where: str, words: str) -> None:
        self.where, self.words, self.count = where, words, 60
        self.change()

    def more(self) -> None:
        self.count += 60
        self.change()

    def resume(self, path: str) -> None:
        """A project, in the editor that it's from."""
        self.home.bring(places.app_of(self.file_of(path)), [path], {})

    def turn_into(self, path: str, type: str) -> None:
        """A picture as another type of file."""
        source = self.file_of(path)
        if type not in media.PICTURES or kind(source) != "picture":
            raise Problem("It can't be saved as that.")
        target = shell.free_name(places.folder("Finished Projects", "Pictures"), source.stem, media.PICTURES[type])
        try:
            media.save_picture(source, target, type)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        self.say(f"Saved as {target.name} in Finished Projects")
        self.now.set()

    def thumb(self, path: str) -> dict[str, Any]:
        source = self.file_of(path)
        if kind(source) == "project":
            project = shell.read_json(source, {})
            if project.get("look", "").startswith("data:image/"):
                return {"src": project["look"], "length": "Project"}
            clips = (project.get("data", {}).get("P") or {}).get("clips", [])
            first = next((c["src"] for c in sorted(clips, key=lambda c: (c.get("row", 0) != 0, c.get("start", 0))) if c.get("kind") in {"video", "picture"} and Path(c.get("src", "")).is_file()), None)
            try:
                return {"src": shell.link(media.thumbnail(Path(first))) if first else "", "length": "Project"}
            except Problem:
                return {"src": "", "length": "Project"}
        length = shell.clock(media.probe(source).duration) if kind(source) != "picture" else ""
        try:
            return {"src": shell.link(media.thumbnail(source)), "length": length}
        except Problem:
            return {"src": "", "length": length}     # a song without a cover

    def listen_to(self, path: str) -> str:
        return shell.link(self.file_of(path))

    def remove(self, path: str) -> None:
        shell.to_bin(self.file_of(path))
        self.renamed(path, "")
        self.now.set()

    def renamed(self, old: str, new: str) -> None:
        """An editor may have it open, or have to know where it went."""
        if self.home and kind(old) == "project":
            for id in places.WORKS_IN:
                self.home.rooms[id].project_moved(old, new)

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
            self.renamed(path, str(target))
            if path in self.options["added"]:
                self.options["added"] = [str(target) if p == path else p for p in self.options["added"]]
                self.keep()
        self.now.set()

    # ---- one key away

    def up(self) -> None:
        self.now.set()
        self.opened += 1             # the page goes back to the top, with everything showing
        self.where = self.words = ""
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
        self.key_taken = keys
        if self.home:                # said under Options, where the key is. It's no reason to interrupt
            return self.change()
        self.say(f"Another app already uses {keys}. Choose another key under Options.")

    def set_option(self, name: str, value: Any) -> None:
        super().set_option(name, value)
        if name == "login":
            background.opens_with_computer(value)
        if self.home:
            self.home.agree(self, name)

    def started(self) -> None:
        if self.tray is None and self.folder:
            self.tray = background.Tray([("Open", self.up), ("Quit", self.quit)])
            self.hotkey.set(self.options["keys"])
            if self.options["login"]:
                background.opens_with_computer(True)      # it may have moved since

    def closing(self) -> bool:
        if WINDOWS and self.options["stay"] and self.folder and not self.leaving:
            return self.tuck_away()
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
    clips = places.folder("Clips") / ("A &lt;b&gt;game" if WINDOWS else "A <b>game")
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
