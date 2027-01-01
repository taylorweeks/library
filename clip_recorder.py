"""Clip Recorder: press a key, and the last half minute of your screen is a video. The filming is in capture.py."""
from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import background
import capture
import media
import shell
from shell import Problem
from updater import MAC, NAME, WINDOWS

LENGTHS = {"15 seconds": 15, "30 seconds": 30, "1 minute": 60, "2 minutes": 120, "5 minutes": 300}


class ClipRecorder(shell.App):
    SIZE, SMALLEST = (680, 620), (560, 440)
    DEFAULTS = {"folder": "", "length": "30 seconds", "fps": 60, "quality": 0, "learned": [], "screen": "", "microphone": False, "keys": "Ctrl+Alt+C" if MAC else "Alt+F10", "on": True, "beep": True, "login": False}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Videos") / "Clips")
        if self.options["quality"] not in range(len(capture.QUALITIES)):
            self.options["quality"] = 0
        if self.options["length"] not in LENGTHS:
            self.options["length"] = "30 seconds"
        self.tray: Any = None
        if MAC:
            import mac
            self.helper = mac.Helper(self.helper_said)
            self.recorder, self.hotkey = mac.MacRecorder(self.change, self.helper), mac.Hotkey(self.helper)
        else:
            self.recorder, self.hotkey = capture.Recorder(self.change), background.Hotkey(self.save_clip, self.taken_key)
        self.saving, self.fresh = 0, ""
        self.clips: list[dict[str, Any]] = []
        self.look()

    def functions(self) -> list[Any]:
        return [*super().functions(), self.save_clip, self.turn, self.set_keys, self.hold_keys, self.thumb, self.look_at, self.trim, self.remove, self.rename, self.allow, self.using, self.report, self.monitors]

    @staticmethod
    def monitors() -> list[dict[str, Any]]:
        """With a picture of each, to choose from."""
        return capture.to_choose()

    def menu(self) -> list[Any]:
        return [("Save a clip", self.save_clip), ("Quit", self.quit)]

    def view(self) -> dict[str, Any]:
        r = self.recorder
        return {"clips": self.clips, "lengths": list(LENGTHS), "rates": capture.rates(self.options["screen"]), "sizes": capture.sizes(self.options["screen"], self.options["fps"], LENGTHS[self.options["length"]], self.options["learned"]), "monitors": capture.listed(), "app": NAME, "folder_name": Path(self.options["folder"]).name,
                "on": r.on, "running": r.running, "problem": r.problem, "chip": r.how not in {"", "libx264"}, "saving": self.saving, "fresh": self.fresh, "mac": MAC,
                "forbidden": getattr(r, "forbidden", False), "note": getattr(r, "note", "")}

    # ---- recording

    def helper_said(self, word: str, rest: str) -> None:
        """On a Mac: what the part that films, listens for the key and has the icon in the menu bar tells."""
        if self.recorder.hear(word, rest):
            return
        if word == "pressed":
            threading.Thread(target=self.save_clip, daemon=True).start()
        elif word == "taken":
            self.taken_key(self.options["keys"].replace("Alt", "Option").replace("Win", "Cmd"))
        elif word == "menu":
            what = {"open": self.front, "save": self.save_clip, "quit": self.quit}.get(rest)
            if what:
                threading.Thread(target=what, daemon=True).start()

    def using(self) -> str:
        """How it films, and what that takes, for under Options."""
        cost = self.recorder.cost() if self.recorder.running and not MAC else None
        return "" if cost is None else f"{self.recorder.route[:1].upper()}{self.recorder.route[1:]}, {cost:.1f}% CPU"

    def report(self) -> str:
        return self.recorder.report() if self.recorder.on else ""

    def allow(self) -> None:
        """Opens the setting where a Mac's owner lets an app record the screen."""
        if MAC:
            import mac
            mac.allow()

    def begin(self) -> None:
        if self.options["on"]:
            self.turn(True)
        self.hotkey.set(self.options["keys"])
        if self.options["login"]:
            self.set_option("login", True)      # it may have moved since

    def turn(self, on: bool) -> None:
        self.options["on"] = bool(on)
        self.keep()
        if on:
            self.recorder.start(LENGTHS[self.options["length"]], self.options["fps"], self.options["screen"], self.options["microphone"], self.options["quality"])
        else:
            self.recorder.stop()

    def set_option(self, name: str, value: Any) -> None:
        super().set_option(name, value)
        if name in {"length", "fps", "quality", "screen", "microphone"} and self.recorder.on:
            self.turn(True)
        if name == "login":
            if MAC:
                import mac
                mac.opens_with_computer(value)
            else:
                background.opens_with_computer(value)
        if self.home:
            self.home.agree(self, name)

    def set_keys(self, keys: str) -> None:
        try:
            held, _ = background.parts(keys)
        except (ValueError, KeyError) as error:
            raise Problem("That key can't be used. Try Alt with one of the F keys.") from error
        if not held and not keys.startswith("F"):
            raise Problem("Hold Ctrl, Alt or Shift with it, or typing that key would save clips.")
        self.options["keys"], self.notice = keys, ""
        self.keep()
        self.hotkey.set(keys)

    def hold_keys(self) -> None:
        """While a new key is being chosen, the old one does nothing."""
        self.hotkey.stop()

    def taken_key(self, keys: str) -> None:
        self.say(f"Another app already uses {keys}, so it can't save clips here. Choose another key.")

    def save_clip(self) -> None:
        game = capture.in_front()
        with self.lock:
            self.saving += 1
            self.change()
        try:
            name = f"{game} {time.strftime('%Y-%m-%d %H.%M.%S')}"
            with media.calmly():             # the game goes on meanwhile
                made = self.recorder.save(LENGTHS[self.options["length"]], Path(self.options["folder"]) / shell.safe_name(game), name)
            self.fresh, self.notice = str(made), ""
            self.options["learned"] = capture.learn(made, capture.showing(self.options["screen"]), self.options["fps"], self.options["quality"], self.options["learned"])
            self.keep()
            if self.options["beep"] and WINDOWS:
                import winsound
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            elif self.options["beep"] and MAC:
                import mac
                mac.ding()
        except Problem as problem:
            self.notice = str(problem)
        finally:
            with self.lock:
                self.saving -= 1
            self.look()
            self.change()

    # ---- the clips

    def look(self) -> None:
        folder = Path(self.options["folder"])
        found = sorted((p for p in folder.glob("*/*.mp4") if p.stat().st_size), key=lambda p: p.stat().st_mtime, reverse=True)[:200] if folder.is_dir() else []
        for path in found:
            shell.link(path)
        self.clips = [{"path": str(p), "name": p.stem, "game": p.parent.name, "at": p.stat().st_mtime, "size": shell.size_text(p.stat().st_size)} for p in found]

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        self.look()
        self.change()

    def choose_folder(self, option: str = "folder") -> None:
        super().choose_folder(option)
        self.arrive([])

    def thumb(self, path: str) -> dict[str, Any]:
        source = self.file_of(path)
        return {"src": shell.link(media.thumbnail(source)), "length": shell.clock(media.length(source))}

    def look_at(self, path: str) -> dict[str, Any]:
        """What it takes to trim a clip."""
        source = self.file_of(path)
        about = media.probe(source)
        return {"link": shell.link(source), "long": about.duration, "fps": about.fps, "strip": shell.link(media.strip(source, about.duration)), "sounds": [shell.link(p) for p in media.apart(source)]}

    def trim(self, path: str, begin: float, end: float, levels: list[float], keep: bool) -> None:
        """Leaves a part of a clip, exactly as it was filmed: in its place, with the whole one in the bin, or on the clipboard."""
        source = self.file_of(path)
        made = source.with_name(f".new {source.name}") if keep else Path(tempfile.mkdtemp(prefix="t-studio-clip-")) / source.name
        sound = capture.mixed([1, 2], (levels[0], levels[1]), True) if min(levels) < 1 else ["-map", "0:a?", "-c:a", "copy"]
        media.run(["-ss", f"{begin:.4f}", "-i", str(source), "-t", f"{end - begin:.4f}", "-map", "0:v:0", *sound, "-c:v", "copy", "-movflags", "+faststart", str(made)])
        if not keep:
            return shell.copy_file(made)
        at = source.stat().st_mtime + 1      # it stays where it was in the list, and is still seen to be another
        try:
            shell.patiently(shell.to_bin, source)
        except Problem:
            made.unlink(missing_ok=True)
            raise
        shell.patiently(os.replace, made, source)
        os.utime(source, (at, at))
        self.arrive([])

    def remove(self, path: str) -> None:
        shell.to_bin(self.file_of(path))
        self.arrive([])

    def rename(self, path: str, name: str) -> None:
        source, name = self.file_of(path), shell.safe_name(name)
        target = source.with_name(name + source.suffix)
        if target != source:
            if target.exists():
                raise Problem("There's a clip with that name already.")
            source.rename(target)
        self.arrive([])

    # ---- staying on out of sight

    def started(self) -> None:
        if MAC and self.tray is None:
            import mac
            self.helper.tell("icon", shell.bundled("icon.png"))
            self.tray = mac.when_opened_again(self.seen)
        elif self.tray is None:
            self.tray = background.Tray([("Open", self.front), ("Save a clip", self.save_clip), ("Quit", self.quit)])

    def seen(self) -> None:
        self.hidden = False
        self.window.show()

    def quiet(self) -> bool:
        return not self.saving and not capture.game_on()     # the seconds just before are lost, and never in a game

    def closing(self) -> bool:
        if (WINDOWS or MAC) and self.recorder.on and not self.leaving and self.folder:
            return self.tuck_away()  # it goes on by the clock
        return True

    def close(self) -> None:
        self.recorder.stop()
        self.hotkey.stop()
        if MAC:
            self.helper.end()
        elif self.tray:
            self.tray.stop()
        super().close()


def make(folder: Path | None) -> dict[str, shell.App]:
    app = ClipRecorder(folder)
    if folder:
        app.begin()
    return {"": app}


def check(app: ClipRecorder, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app films this very screen."""
    app.options |= {"length": "15 seconds", "fps": 30, "beep": False}
    app.turn(True)
    end = time.time() + 40
    while not app.recorder.running and time.time() < end and app.recorder.on:
        time.sleep(0.2)
    if not app.recorder.running:
        raise RuntimeError(f"it doesn't film ({app.recorder.problem})")
    time.sleep(5)
    app.look()
    app.change()
    had = len(app.clips)
    wait(f"document.querySelectorAll('.clip').length === {had}", "show the clips from before")
    app.window.evaluate_js("document.getElementById('go').click()")
    wait(f"document.querySelectorAll('.clip').length === {had + 1}", "save a clip", 30)
    made = media.probe(Path(app.clips[0]["path"]))
    if not made.video or made.duration < 3:
        raise RuntimeError(f"the clip is wrong ({made})")
    lines.append(f"OK  films with {app.recorder.how}: {made.width}x{made.height}, {made.duration:.1f}s, {'with' if made.audio else 'without'} sound"
                 + "".join(f" ({ear.problem})" for ear in app.recorder.ears if ear.problem))
    app.leaving = True


if __name__ == "__main__":
    shell.main(make, check)
