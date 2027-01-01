"""Library: everything you made or downloaded, in its folders, one click from the app that it's for."""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import background
import capture
import media
import places
import shell
from shell import File, Problem, kind, look_through
from updater import NO_WINDOW, WINDOWS

ADDED = "*"          # where files are that were added one by one
RECENT = 60          # the newest files, under the folders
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
        self.followers: list[Any] = []       # who shows the same: the editor's media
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
            files, tree = sorted(seen.values(), key=lambda f: f.at, reverse=True), places.tree(self.options["folders"]) + ([{"name": "Added files", "path": ADDED, "subs": [], "yours": False}] if self.options["added"] else [])
            if files != self.files or tree != self.tree or not self.ready:
                self.files, self.tree, self.ready = files, tree, True
                if self.where and self.where != ADDED and not Path(self.where).is_dir():
                    self.where = ""
                self.change()
                for one in self.followers:
                    one.change()
            if self.now.wait(EVERY if self.showing() and not capture.game_on() else 30):
                shell.look_afresh()
            self.now.clear()

    def add_folder(self) -> None:
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.arrive([str(found if isinstance(found, str) else found[0])])

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        where, cannot = self.take(paths)
        self.refuse(cannot)
        self.where = where or self.where

    def take(self, paths: list[str]) -> tuple[str, list[str]]:
        """These show up here from now on: a folder with all that's in it, or a file by itself. Nothing is moved or copied. Gives where they are now,
        if that's somewhere new, and which can't be opened."""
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
        self.now.set()
        return new[-1] if new and not more else ADDED if more and not new else "", [p.name for p in cannot]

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

    def open_place(self, path: str = "") -> None:
        """A folder that's showing, in the computer's own way of showing it."""
        shown = any(Path(path).is_relative_to(t["path"]) for t in self.tree) and Path(path).is_dir()
        shell.play(Path(path) if shown else places.root())

    def move_place(self) -> None:
        """Studio's files go somewhere else from now on: to another drive, say."""
        import webview
        found = self.window and self.window.create_file_dialog(webview.FileDialog.FOLDER)
        if found:
            self.home.put_files_in(Path(found if isinstance(found, str) else found[0]))

    # ---- what's shown

    def within(self, where: str) -> list[File]:
        """The files in a folder and in the ones inside it."""
        if where == ADDED:
            mine = set(self.options["added"])
            return [f for f in self.files if f.path in mine]
        start = where.rstrip("\\/") + os.sep
        return [f for f in self.files if f.path.startswith(start)] if where else self.files

    def matching(self, where: str, words: str) -> list[File]:
        """What's in the folder that's open. Searching looks in all the folders inside it too."""
        found, looked = self.within(where), words.lower().split()
        if looked:
            return [f for f in found if all(w in f"{f.name} {f.folder}".lower() for w in looked)]
        if not where:
            return found[:RECENT]
        return found if where == ADDED else [f for f in found if os.path.dirname(f.path) == where.rstrip("\\/")]

    def folders(self, where: str, words: str = "") -> list[dict[str, Any]]:
        """The folders in the one that's open. Studio's own are there while they're empty too."""
        if words.strip() or where == ADDED:
            return []
        own, shown = Path(where).is_relative_to(places.root()) if where else True, []
        for one in places.inside(Path(where)) if where else self.tree:
            files = self.within(one["path"])
            if files or own:
                cover = next((f for f in files if f.kind != "sound"), files[0] if files else None)
                shown.append({"name": one["name"], "path": one["path"], "count": len(files), "yours": one.get("yours", False), "cover": shell.link(cover.path) and cover.path if cover else ""})
        return shown

    def way(self, where: str) -> list[dict[str, str]]:
        """The folders on the way to the one that's open."""
        top = next((t for t in self.tree if where == t["path"] or where.startswith(t["path"].rstrip("\\/") + os.sep)), None)
        if not top:
            return []
        steps, at = [{"name": top["name"], "path": top["path"]}], Path(top["path"])
        for part in Path(where).relative_to(at).parts if where != ADDED else ():
            at /= part
            steps.append({"name": part, "path": str(at)})
        return steps

    def view(self) -> dict[str, Any]:
        return {**self.shown(self.where, self.words, self.count), "all": len(self.files), "opened": self.opened, "key_taken": self.key_taken == self.options["keys"], "windows": WINDOWS, "types": list(media.PICTURES)}

    def shown(self, where: str, words: str, count: int) -> dict[str, Any]:
        """What's in a folder, or in all of them, with these words in its name."""
        if where and where != ADDED and not Path(where).is_dir():
            where = ""
        found = self.matching(where, words)
        shown = found[:max(0, count)]
        added = set(self.options["added"])
        for file in shown:
            shell.link(file.path)
        return {"files": [{"path": f.path, "name": f.name, "kind": f.kind, "at": f.at, "size": shell.size_text(f.size), "folder": f.folder, "mine": f.path in added} for f in shown],
                "found": len(found), "ready": self.ready, "where": where, "folders": self.folders(where, words), "way": self.way(where), "searching": bool(words.strip())}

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
        length = shell.clock(media.length(source)) if kind(source) != "picture" else ""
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
    wait("[...document.querySelectorAll('.fold .title')].map((t) => t.textContent).slice(0, 5).join() === 'Clips,Recordings,Downloaded,WIP Projects,Finished Projects'", "show the folders")
    app.window.evaluate_js("document.querySelector('.fold button').click()")
    wait("document.querySelectorAll('.fold').length === 1 && !document.querySelector('.file')", "open a folder")
    app.window.evaluate_js("document.querySelector('.fold button').click()")
    wait("document.querySelectorAll('.file').length === 1 && document.querySelectorAll('#way button').length === 2", "open the folder in it")
    wait("document.querySelector('.file .shot').style.backgroundImage", "show its picture")
    wait("!document.querySelector('.file b')", "treat names as plain text", 3)
    if time.time() - app.files[0].at > 60:
        raise RuntimeError("the time is wrong")
    lines.append("OK  finds and shows files")
    if os.environ.get("GITHUB_ACTIONS"):          # not on anyone's own computer: it takes the mouse
        check_drag(app, lines)


def check_drag(app: Library, lines: list[str]) -> None:
    """The mouse takes a file from the Library to the desktop, at the pace of a hand."""
    window, file, taken, drag_out = app.window, Path(app.files[0].path), [], shell.drag_out
    there = Path.home() / "Desktop" / file.name
    shell.drag_out = lambda *what: taken.append(drag_out(*what))
    if WINDOWS:                            # other windows would be in the mouse's way
        subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"], timeout=60, check=False, **NO_WINDOW)
    time.sleep(1)
    shell.above(window)
    time.sleep(2)                          # it's coming back up
    window.move(-100, 30)
    window.resize(1020, 640)               # the desktop shows to the right of it, and just above the taskbar whatever else is open
    time.sleep(2)
    x, y = window.evaluate_js("(() => { const r = document.querySelector('.file .shot').getBoundingClientRect(), f = frameElement.getBoundingClientRect(); return [f.left + r.left + r.width / 2, f.top + r.top + r.height / 2]; })()")
    if WINDOWS:
        import ctypes
        from ctypes import wintypes
        user, corner = ctypes.windll.user32, wintypes.POINT(0, 0)
        user.ClientToScreen(ctypes.c_void_p(window.native.Handle.ToInt64()), ctypes.byref(corner))
        x, y, right, bottom = x + corner.x, y + corner.y, user.GetSystemMetrics(0), user.GetSystemMetrics(1)

        def mouse(x: int, y: int, down: bool, was: bool) -> None:
            user.SetCursorPos(x, y)
            if down != was:
                user.mouse_event(2 if down else 4, 0, 0, 0, 0)
    else:
        import Quartz
        screen, frame, inner = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size, window.native.frame(), window.native.contentView().frame()
        x, y, right, bottom = x + frame.origin.x, y + screen.height - frame.origin.y - inner.size.height, screen.width, screen.height

        def mouse(x: int, y: int, down: bool, was: bool) -> None:
            what = (Quartz.kCGEventLeftMouseDragged if down else Quartz.kCGEventMouseMoved) if down == was else Quartz.kCGEventLeftMouseDown if down else Quartz.kCGEventLeftMouseUp
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, what, (x, y), Quartz.kCGMouseButtonLeft))
    window.evaluate_js("for (const n of ['pointerdown', 'dragstart', 'click']) addEventListener(n, () => { (window.seen ??= []).push(n); }, true)")
    way = [(round(x + (right - 45 - x) * i / 40), round(y + (bottom - 82 - y) * i / 40)) for i in range(41)]
    mouse(*way[0], False, False)
    time.sleep(0.5)
    mouse(*way[0], True, False)
    for spot in way:
        mouse(*spot, True, True)
        time.sleep(0.05)
    time.sleep(0.5)
    mouse(*way[-1], False, True)
    end = time.time() + 20
    while not there.exists() or there.stat().st_size < file.stat().st_size:
        if time.time() > end:
            break
        time.sleep(0.2)
    shell.drag_out = drag_out
    arrived = there.exists()
    if not (arrived or taken == [True] and not WINDOWS):       # GitHub's Mac sometimes takes it and then has a question of its own
        raise RuntimeError(f"the file didn't arrive on the desktop: {taken} {window.evaluate_js("`${window.seen} ${document.getElementById('hint').textContent}`")}, from {way[0]} to {way[-1]}, the window at {window.x}, {window.y}, {window.width} by {window.height}")
    time.sleep(1)
    if arrived:
        shell.patiently(there.unlink)
    lines.append("OK  drags a file to the desktop" + ("" if arrived else ", which took it but hasn't put it there"))


if __name__ == "__main__":
    shell.main(make, check)
