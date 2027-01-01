"""Studio: every app of the suite in one window. Each keeps its own page and its own work; this has the window, the strip on the left that
goes from one to the next, and what there's only one of: the icon by the clock, closing, and staying current."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import background
import clip_recorder
import engine
import home
import library
import media
import parts
import photo_editor
import places
import recorder
import shell
import shrinker
import tag_check
import tagapp
import updater
import video_editor
from convert import ConverterRoom
from shell import APPS, MAC, WINDOWS

ROOMS = {"library": library.Library, "video-editor": video_editor.VideoEditor, "photo-editor": photo_editor.PhotoEditor, "tag-editor": tagapp.TagEditor,
         "clip-recorder": clip_recorder.ClipRecorder, "recorder": recorder.RecorderApp, "shrinker": shrinker.Shrinker, "media-converter": ConverterRoom}
NAMES = {"library": "Library", "video-editor": "Video", "photo-editor": "Photo", "tag-editor": "Tags", "clip-recorder": "Clips", "recorder": "Record",
         "shrinker": "Shrink", "media-converter": "Convert"}
OPENED_IN = {"picture": "photo-editor", "video": "video-editor", "sound": "video-editor"}


class Studio(shell.App):
    SCREEN, PLAIN_WINDOW = "studio.html", True
    SIZE, SMALLEST = (1360, 840), (1020, 640)
    DEFAULTS = {"root": "", "gathered": False}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.rooms: dict[str, Any] = {}
        self.room, self.moved = "library", 0
        self.working: set[str] = set()       # the rooms that are in the middle of something
        self.signs: tuple = ()
        self.tray: background.Tray | None = None
        self.old: list[str] = []             # the apps that are also here by themselves
        self.removing = ""
        self.chosen: list[str] = []

    def build(self) -> None:
        for id, kind in ROOMS.items():
            room = kind(self.folder and self.folder / id)
            room.home, room.id = self, id
            if id != "media-converter":
                room.SCREEN = "tags.html" if id == "tag-editor" else f"{id}.html"
            self.rooms[id] = room
        self.settle_folders()
        self.one_list()
        self.old = self.separate()
        self.room_changed()

    def one_list(self) -> None:
        """The video editor had a list of folders and files of its own until build 50. Once, they go to the Library, which both show now."""
        had = shell.read_json(self.folder / "video-editor" / "settings.json", {}) if self.folder else {}
        files, inside = self.rooms["library"], lambda p: Path(p).is_relative_to(places.root())      # noqa: E731
        for theirs, mine in (("pool", "folders"), ("imported", "added")):
            if more := [p for p in had.get(theirs) or [] if isinstance(p, str) and not inside(p) and p not in files.options[mine]]:
                files.options[mine] = [*files.options[mine], *more]
        if "pool" in had or "imported" in had:
            files.keep()
            files.now.set()
            self.rooms["video-editor"].keep()        # without them

    def settle_folders(self) -> None:
        """Each room saves in its own place in Studio's folder."""
        places.set_up()
        for id, parts in places.SAVES_IN.items():
            self.rooms[id].options["folder"] = str(places.folder(*parts))
        for id, parts in places.WORKS_IN.items():
            self.rooms[id].wip = places.folder(*parts)
        for id in ("clip-recorder", "recorder"):
            self.rooms[id].look()

    def put_files_in(self, folder: Path) -> None:
        """From now on. What's there already stays where it is, and stays in the Library."""
        before = places.root()
        there = folder if folder.name == "Studio" else folder / "Studio"
        if there == before:
            return
        self.options["root"], places.ROOT = str(there), there
        self.keep()
        self.settle_folders()
        files = self.rooms["library"]
        files.options["folders"] = [*(f for f in files.options["folders"] if f != str(there)), str(before)]
        files.where = ""
        files.keep()
        files.now.set()
        files.say(f"New files go to {there}")

    # ---- the page

    def functions(self) -> list[Any]:
        return [*super().functions(), self.enter, self.edit, self.remove_old, self.check_for_updates, self.update_now, self.quit_all]

    def view(self) -> dict[str, Any]:
        filming, recording, busy, settings = self.signs or ((), False, (), {})
        return {"rooms": NAMES, "room": self.room, "moved": self.moved, "filming": filming, "recording": recording, "busy": busy, "settings": settings, "old": self.old, "removing": self.removing, "mac": MAC, "newer": bool(self.folder) and updater.waiting()}

    def settings(self) -> dict[str, Any]:
        """What can be changed on the Settings page. Each setting stays with the room it's for."""
        rooms, usual = self.rooms, {id: self.rooms[id].DEFAULTS["keys"] for id in ("library", "clip-recorder", "recorder")}
        mine = lambda id, *names: {name: rooms[id].options[name] for name in names}      # noqa: E731
        return {"library": mine("library", "stay", "keys"), "clip-recorder": mine("clip-recorder", "login", "microphone", "beep", "keys"), "recorder": mine("recorder", "count", "tuck", "keys"),
                "video-editor": mine("video-editor", "shortcuts"), "photo-editor": mine("photo-editor", "shortcuts"), "usual": usual, "taken": rooms["library"].key_taken == rooms["library"].options["keys"],
                "place": str(places.root()), "build": updater.build_number(), "windows": WINDOWS}

    def menu(self) -> list[Any]:
        return [("Choose files", lambda: self.rooms[self.room].choose_files()), ("Save a clip", self.rooms["clip-recorder"].save_clip), ("Quit", self.quit)]

    def quit_all(self) -> None:
        self.leave()

    def enter(self, room: str) -> None:
        if room in self.rooms:
            self.room = room

    def lead(self, room: str) -> None:
        """Takes the page to a room."""
        self.room, self.moved = room, self.moved + 1
        self.change()

    def room_changed(self) -> None:
        """Something changed in a room. This page only shows a few signs of that."""
        if len(self.rooms) < len(ROOMS):
            return
        clips = self.rooms["clip-recorder"].recorder
        signs = (bool(clips.on and clips.running), self.rooms["recorder"].state in {"counting", "on"}, tuple(sorted(self.working)), self.settings())
        if signs != self.signs:
            self.signs = signs
            self.change()

    # ---- between the rooms

    def apps(self) -> list[str]:
        return list(self.rooms)

    def options_of(self, app: str) -> dict[str, Any]:
        return self.rooms[app].options if app in self.rooms else {}

    def bring(self, to: str, paths: list[str], extra: dict | None = None) -> bool:
        if to not in self.rooms:
            return False
        if paths or extra:
            self.rooms[to].arrive(paths, extra or {})
        self.lead(to)
        return True

    def edit(self, paths: list[str]) -> None:
        self.bring("video-editor", [str(self.file_of(p)) for p in paths])

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        """Dropped or pasted: for the room that's open. Opened from the computer's own folders: for the one that fits."""
        if (extra or {}).get("how") in {"dropped", "pasted"}:
            return self.rooms[self.room].arrive(paths, extra)
        if paths:
            self.bring(places.app_of(paths[0]) if shell.kind(paths[0]) == "project" else OPENED_IN.get(shell.kind(paths[0]), "library"), paths)

    def dropped(self, event: dict[str, Any]) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        if paths := [f["pywebviewFullPath"] for f in files if f.get("pywebviewFullPath")]:
            self.rooms[self.room].arrive(paths, {"how": "dropped"})

    def set_theme(self, theme: str) -> None:
        super().set_theme(theme)
        for room in self.rooms.values():
            room.theme = self.theme
            room.change()

    def adopt_theme(self) -> None:
        super().adopt_theme()
        for room in self.rooms.values():
            room.theme = self.theme
            room.change()

    def agree(self, room: Any, name: str) -> None:
        """Opening with the computer is one choice, wherever it's made."""
        if name == "login":
            for other in self.rooms.values():
                if other is not room and "login" in getattr(other, "options", {}) and other.options["login"] != room.options["login"]:
                    other.options["login"] = room.options["login"]
                    other.keep()
        self.weigh()

    # ---- closing, and staying on

    @property
    def stays(self) -> bool:
        """Whether closing the window leaves it running out of sight."""
        clips = self.rooms["clip-recorder"].recorder.on
        return bool(self.folder and ((WINDOWS and self.rooms["library"].options["stay"]) or ((WINDOWS or MAC) and clips)))

    def room_busy(self, id: str, is_busy: bool) -> None:
        (self.working.add if is_busy else self.working.discard)(id)
        self.weigh()
        self.room_changed()

    def weigh(self) -> None:
        if self.window:                      # work goes on out of sight, so then there's nothing to ask
            self.window.confirm_close = bool(self.working) and not self.stays

    def may_renew(self) -> bool:
        return not self.working and super().may_renew()

    def quiet(self) -> bool:
        return self.rooms["clip-recorder"].quiet()

    def update_now(self) -> None:
        if self.working:
            raise shell.Problem("It's in the middle of something. Update when that's done.")
        super().update_now()

    def make_way(self) -> None:
        if self.working:
            raise shell.Problem("It's busy.")
        self.leave()

    def front_room(self, id: str) -> None:
        self.lead(id)
        self.front()

    def started(self) -> None:
        shell.allow_camera(self.window)
        if not self.folder or self.tray:
            return
        clips, files = self.rooms["clip-recorder"], self.rooms["library"]
        if MAC:
            clips.started()                  # the icon in the menu bar
            self.tray = clips.tray
        else:
            self.tray = background.Tray([("Open", self.front), ("Save a clip", clips.save_clip), ("Start or stop recording", self.rooms["recorder"].press), ("Quit", self.quit)])
            files.hotkey.set(files.options["keys"])
            if files.options["login"] or clips.options["login"]:
                background.opens_with_computer(True)
        self.weigh()

    def closing(self) -> bool:
        return self.tuck_away() if self.stays and not self.leaving else True

    def close(self) -> None:
        for room in self.rooms.values():
            room.close()
        if self.tray and not MAC:
            self.tray.stop()
        super().close()

    def refresh_parts(self) -> str:
        found = updater.update_downloader()
        threading.Thread(target=engine.warm_up, daemon=True).start()
        return "The part that reads links was updated. Reopen T-Studio to use it." if found else ""

    # ---- the apps by themselves, from before

    def settle_in(self) -> None:
        """The first time: the settings and projects of the separate apps come along. They stay where they were, too."""
        if not self.folder:
            return
        for id, name in APPS.items():
            if id == "studio":
                continue
            mine, theirs = self.folder / id, self.folder.with_name(name)
            if mine.exists():
                continue
            mine.mkdir(parents=True)
            for what in ("settings.json", "projects"):
                source = theirs / what
                try:
                    if source.is_dir():
                        shutil.copytree(source, mine / what)
                    elif source.is_file():
                        shutil.copy2(source, mine / what)
                except OSError:
                    pass                     # it begins afresh, and what was there is still there
            kept = shell.read_json(mine / "settings.json", {})
            if id in places.SAVES_IN and isinstance(own := kept.get("folder"), str) and own and Path(own).is_dir() and own not in self.usual():
                self.chosen.append(own)              # a folder someone chose stays in the Library
            if id == "clip-recorder" and not (mine / "settings.json").exists():
                shell.write_json(mine / "settings.json", {"on": False})     # it only films once you've turned it on
        if self.options["root"]:
            places.ROOT = Path(self.options["root"])
        for id in ("clip-recorder", "library"):      # those two stay on out of sight, and there can only be one of them
            card = shell.read_json(shell.shared() / "apps" / f"{id}.json", {})
            if card.get("address") and shell._ask(card["address"], "leave"):
                end = time.time() + 8
                while shell._ask(card["address"], "adopt_theme") and time.time() < end:
                    time.sleep(0.2)

        if not self.options["gathered"]:
            self.gather()

    @staticmethod
    def usual() -> set[str]:
        """Where the separate apps saved, unless they were told otherwise."""
        videos, pictures = shell.known_folder("Videos"), shell.known_folder("Pictures")
        return {str(p) for p in (videos / "Clips", videos / "Recordings", videos / "Edits", videos / "Shrunk", pictures / "Edits", shell.known_folder("Downloads"), shell.known_folder("Videos"))}

    def gather(self) -> None:
        """Once: what was made before goes to its place in Studio's folder."""
        places.set_up()
        projects = [p for id in places.WORKS_IN for p in (self.folder / id / "projects").glob("*.json")]
        places.gather(projects)
        self.chosen += [str(p) for p in places.left_behind() if str(p) not in self.chosen]
        for id in places.SAVES_IN:                   # Studio itself had folders to choose from at first
            own = shell.read_json(self.folder / id / "settings.json", {}).get("folder")
            if isinstance(own, str) and own and own not in self.usual() and Path(own).is_dir() and not Path(own).is_relative_to(places.root()) and own not in self.chosen:
                self.chosen.append(own)
        settings = self.folder / "library" / "settings.json"
        kept = shell.read_json(settings, {})
        folders = kept.get("folders") if isinstance(kept.get("folders"), list) else []
        shell.write_json(settings, kept | {"folders": list(dict.fromkeys([*folders, *self.chosen]))})
        self.options["gathered"] = True
        self.keep()

    @staticmethod
    def program(name: str) -> Path:
        return home.belongs().parents[1] / name / f"{name}.exe"

    def separate(self) -> list[str]:
        if not WINDOWS or not self.folder:
            return []
        going = home.was() if home.MOVED in sys.argv and shell.after(home.MOVED) == str(home.was()) else None      # what this was until a moment ago
        return [name for id, name in APPS.items() if id != "studio" and self.program(name) != going and self.program(name).is_file()]

    def remove_old(self) -> None:
        """Uninstalls the separate apps, the way Windows' own list would. Projects and everything saved stay."""
        if self.removing:
            return
        try:
            for name in self.old:
                self.removing = name
                self.change()
                subprocess.run([str(self.program(name)), home.UNINSTALL], timeout=90, env=home._environment(), check=False)
                end = time.time() + 20
                while self.program(name).exists() and time.time() < end:
                    time.sleep(0.5)
        except (OSError, subprocess.SubprocessError) as error:
            raise shell.Problem(f"Couldn't remove {self.removing}. You can do it under Settings > Apps.") from error
        finally:
            self.old, self.removing = self.separate(), ""
            self.change()


def make(folder: Path | None) -> dict[str, Any]:
    places.ROOT = None
    if not folder:
        recorder.pretend_camera()
    studio = Studio(folder)
    studio.settle_in()
    studio.build()
    if folder:
        studio.rooms["clip-recorder"].begin()
        studio.rooms["recorder"].begin()
    return {"": studio, **studio.rooms}


class Inside:
    """The window as the check of one app knows it: what it runs, runs in that app's page."""

    def __init__(self, window: Any, room: str):
        self.window, self.room = window, room

    def __getattr__(self, name: str) -> Any:
        return getattr(self.window, name)

    def evaluate_js(self, script: str) -> Any:
        return self.window.evaluate_js(self.there(script))

    def there(self, script: str) -> str:
        return f"document.querySelector('iframe[data-room={self.room}]').contentWindow.eval({json.dumps(script)})"


def check_parts(folder: Path, lines: list[str]) -> None:
    """What's downloaded the first time works inside the finished app: a picture without its background, and words from a voice."""
    from PIL import Image, ImageDraw
    picture = Image.new("RGB", (600, 600), "white")
    ImageDraw.Draw(picture).ellipse([120, 120, 480, 480], fill="#f2b035")
    updater.seldom()
    import pillow_heif
    pillow_heif.from_pillow(picture).save(folder / "phone.heic")
    with Image.open(media.showable(folder / "phone.heic")) as shown:
        if shown.size != picture.size or abs(shown.convert("RGB").getpixel((300, 300))[0] - 0xF2) > 8:
            raise RuntimeError("a picture from an iPhone isn't shown right")
    lines.append("OK  opens a picture from an iPhone")
    try:
        for name in parts.PARTS:
            parts.get(name)
    except shell.Problem as error:
        lines.append(f"..  the extra parts couldn't be tried: {error}")
        return
    picture.save(folder / "disc.png")
    parts.cut_out(folder / "disc.png", folder / "disc cut.png")
    with Image.open(folder / "disc cut.png") as cut:
        around, inside = cut.getpixel((20, 20))[3], cut.getpixel((300, 300))[3]
    if around > 25 or inside < 230:
        raise RuntimeError(f"the background wasn't removed ({around}, {inside})")
    lines.append("OK  removes a background")
    spoken, words = folder / ("spoken.wav" if WINDOWS else "spoken.aiff"), "Good morning. This is a test of the captions in my new video."
    if WINDOWS:
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile('{spoken}'); $s.Speak('{words}')"],
                       timeout=60, check=False, capture_output=True, **updater.NO_WINDOW)
    elif MAC:
        subprocess.run(["say", "-o", str(spoken), words], timeout=60, check=False)
    if not spoken.is_file():
        lines.append("..  this computer has no voice to try the captions with")
        return
    found = parts.words_in(media.output(["-i", str(spoken), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]))
    if "captions" not in (said := " ".join(f["text"] for f in found).lower()) and "morning" not in said:
        raise RuntimeError(f"the captions are wrong ({found})")
    lines.append(f"OK  writes captions: {' / '.join(f['text'] for f in found)}")


def check(app: Studio, folder: Path, wait: Any, lines: list[str]) -> None:
    """Each app's own check, in its own screen, one after the other in the same window."""
    window = app.window
    for id, own in {"library": library, "video-editor": video_editor, "photo-editor": photo_editor, "tag-editor": tag_check, "clip-recorder": clip_recorder,
                    "recorder": recorder, "shrinker": shrinker}.items():
        view = Inside(window, id)
        app.lead(id)
        wait(f"document.querySelector('iframe[data-room={id}]')?.contentDocument?.body?.dataset.ready === 'yes'", f"open {id}")
        app.rooms[id].window = view
        own.check(app.rooms[id], folder, lambda script, what, seconds=60, view=view: wait(view.there(script), f"{what} ({view.room})", seconds), lines)
        app.rooms[id].window = window
        if id in {"library", "video-editor"}:
            shutil.rmtree(places.folder("Clips"), ignore_errors=True)       # (what a player still holds stays)
        elif id == ("clip-recorder" if MAC else "recorder"):          # on Windows it records while clips can be saved, too, as it does in use
            if not MAC and not app.rooms["clip-recorder"].recorder.running:
                raise RuntimeError("recording stopped the clips")
            app.rooms["clip-recorder"].recorder.stop()
    if os.environ.get("GITHUB_ACTIONS"):          # not on anyone's own computer: it's a big download
        check_parts(folder, lines)
    app.lead("media-converter")
    wait("document.querySelector('iframe[data-room=media-converter]')?.contentDocument?.getElementById('format')?.options.length === 11", "show the converter")
    lines.append(f"OK  all {len(ROOMS)} screens in one window")


if __name__ == "__main__":
    shell.main(make, check)
