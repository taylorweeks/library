"""The Mac's side of Clip Recorder. The filming, the key and the icon in the menu bar are in helper.swift; this talks to it."""
from __future__ import annotations

import functools
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import media
from capture import LongRecorder, Piece, Recorder, mixed, monitor
from shell import Problem, bundled, free_name
from updater import IDENTIFIER, KEPT, NAME, place

HELD = {"Win": 256, "Shift": 512, "Alt": 2048, "Ctrl": 4096}
KEYS = {**dict(zip("ASDFHGZXCV", range(10))), "B": 11, "Q": 12, "W": 13, "E": 14, "R": 15, "Y": 16, "T": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22,
        "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "O": 31, "U": 32, "I": 34, "P": 35, "L": 37, "J": 38, "K": 40, "N": 45, "M": 46, "Space": 49,
        "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100, "F9": 101, "F10": 109, "F11": 103, "F12": 111, "F13": 105,
        "F14": 107, "F15": 113, "F16": 106, "F17": 64, "F18": 79, "F19": 80, "Home": 115, "End": 119, "PageUp": 116, "PageDown": 121, "Delete": 117}
FORBIDDEN = "macOS doesn't let it record the screen yet"
SETTING = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def program() -> Path:
    if getattr(sys, "frozen", False):
        return bundled("bin") / "mac-helper"
    made = bundled(".build") / "tools" / "mac-helper"
    if not made.exists():
        made.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["swiftc", "-O", str(bundled("helper.swift")), "-o", str(made)], check=True)
    return made


class Helper:
    """The other program. It ends by itself when this one does."""

    def __init__(self, heard: Callable[[str, str], None]):
        self.heard, self.process, self.lock = heard, None, threading.Lock()
        self.standing: dict[str, tuple] = {}     # the key and the icon, for when it has to begin again

    def tell(self, *words: Any) -> None:
        with self.lock:
            if words[0] in {"key", "icon"}:
                self.standing[words[0]] = words
            elif words[0] == "nokey":
                self.standing.pop("key", None)
            if self.process is None or self.process.poll() is not None:
                self.process = subprocess.Popen([str(program())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
                threading.Thread(target=self.listen, args=(self.process,), daemon=True).start()
                for others in self.standing.values():
                    if others != words:
                        self.process.stdin.write("\t".join(map(str, others)) + "\n")
            try:
                self.process.stdin.write("\t".join(map(str, words)) + "\n")
            except OSError:
                pass                     # it's going; the next thing to say starts it again

    def listen(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            word, _, rest = line.strip().partition(" ")
            self.heard(word, rest)

    def end(self) -> None:
        with self.lock:
            if process := self.process:
                self.process = None
                process.stdin.close()
                try:
                    process.wait(3)
                except subprocess.TimeoutExpired:
                    process.kill()

    def renew(self) -> None:
        """A new one. One that has filmed keeps hold of Apple's recorder for as long as it's open, and breaks off whatever films next."""
        self.end()
        for words in list(self.standing.values())[:1]:       # (the others come along)
            self.tell(*words)


class MacRecorder(Recorder):
    def __init__(self, changed: Callable[[], None], helper: Helper):
        super().__init__(changed)
        self.helper, self.run, self.failures, self.wanted = helper, 0, 0, ()
        self.starts: dict[str, Path] = {}
        self.voice: deque[Piece] = deque()
        self.forbidden, self.note = False, ""
        self.sound, self.why = True, ""

    def start(self, keep: float, fps: int, screen: str, microphone: bool, steps: int = 0) -> None:
        self.stop()
        if self.forbidden:
            self.helper.end()            # what it's allowed is only looked at when it starts
        self.on, self.keep, self.problem, self.forbidden, self.failures, self.note = True, keep, "", False, 0, ""
        self.folder = Path(tempfile.mkdtemp(prefix="clip-recorder-"))
        self.wanted, self.steps = (fps, monitor(screen).handle, int(microphone)), steps
        self.go()

    def go(self) -> None:
        self.run += 1
        self.helper.tell("start", self.folder, *self.wanted, self.run, self.steps)
        if self.failures:                    # after a break, Apple's recorder may not even answer: then it's asked by a new helper
            threading.Timer(6, self.still_nothing, (self.run,)).start()
        self.changed()

    def still_nothing(self, run: int) -> None:
        if self.on and not self.running and self.run == run and not self.forbidden:
            self.helper.end()
            self.hear("failed", self.why or "It doesn't answer.")

    def stop(self) -> None:
        was = self.on
        if was:
            self.helper.tell("stop")
            self.helper.renew()
        with self.lock:
            self.voice.clear()
            self.starts.clear()
        super().stop()

    def hear(self, word: str, rest: str) -> bool:
        """What the helper says about filming."""
        if word in {"begin", "piece"}:
            name, file, *times = rest.split(" ")
            if not self.folder or not file.startswith(f"{self.run}"):
                return True
            with self.lock:
                if word == "begin":
                    self.starts[name] = self.folder / file
                else:
                    kept = self.voice if name.endswith("m") else self.pieces
                    kept.append(Piece(self.folder / file, float(times[0]), float(times[1]), int(name[:-1])))
                    while kept and kept[0].end < time.time() - self.keep - 6:
                        kept.popleft().path.unlink(missing_ok=True)
                self.lock.notify_all()
            if word == "piece" and not self.running and self.on:
                self.running, self.how, self.problem, self.failures = True, "Apple's recorder", "", 0
                self.changed()
        elif word == "forbidden":
            self.on = self.running = False
            self.forbidden, self.problem = True, FORBIDDEN
            self.helper.tell("ask")
            self.changed()
        elif word in {"failed", "stopped"}:      # the screen was locked, unplugged or changed: begin again
            self.running, self.why = False, rest
            self.failures += 1
            if self.failures > 1:                # its line to Apple's recorder may be broken: a new one gets a new line
                self.helper.end()
            if self.failures > 8:
                self.on, self.problem = False, f"Couldn't film the screen. {rest}"
            elif self.on:
                threading.Timer(1.5, lambda run=self.run: self.on and self.run == run and self.go()).start()
            self.changed()
        elif word == "note":
            self.note = rest
            self.changed()
        else:
            return False
        return True

    def save(self, seconds: float, folder: Path, title: str) -> Path:
        now = time.time()
        if not self.on:
            raise Problem("It isn't recording. Turn it on first.")
        with self.saving:
            with self.lock:
                self.lock.wait_for(lambda: self.pieces and self.pieces[-1].end >= now or not self.on, timeout=5)
                pieces = [p for p in self.pieces if p.end > now - seconds]
                pieces = [p for p in pieces if p.run == pieces[-1].run and p.start < now + 0.2]
            return self.put_together(pieces, folder, title, now)

    def put_together(self, pieces: list[Piece], folder: Path, title: str, until: float) -> Path:
        with self.lock:
            begin = self.starts.get(f"{pieces[-1].run}s") if pieces else None
            voice = [p for p in self.voice if pieces and p.run == pieces[-1].run and p.end > pieces[0].start and p.start < pieces[-1].end]
            spoken = self.starts.get(f"{pieces[-1].run}m") if voice else None
        if not pieces or not begin:
            raise Problem("There's nothing recorded yet. Try again in a moment.")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            def join(name: str, first: Path, rest: list[Piece]) -> Path:
                with open(Path(tmp, name), "wb") as file:
                    for part in (first, *(p.path for p in rest)):
                        file.write(part.read_bytes())
                return Path(tmp, name)
            args, sound = ["-i", str(join("seen.mp4", begin, pieces))], ["-map", "0:a:0?", "-c:a", "copy"] if self.sound else ["-an"]
            if voice and spoken:
                args += ["-itsoffset", f"{voice[0].start - pieces[0].start:.3f}", "-i", str(join("said.mp4", spoken, voice))]
                sound = mixed([0, 1] if self.sound else [1])
            target = free_name(folder, title, "mp4")
            try:
                media.run([*args, "-map", "0:v:0", *sound, "-c:v", "copy", "-t", f"{min(pieces[-1].end, until) - pieces[0].start:.3f}", "-movflags", "+faststart", str(target)])
            except BaseException:
                target.unlink(missing_ok=True)
                raise
        return target


class MacLongRecorder(MacRecorder, LongRecorder):
    """From when it's started until it's stopped."""

    def finish(self, begin: float, end: float, folder: Path, title: str) -> list[tuple[Path, float]]:
        with self.lock:
            self.lock.wait_for(lambda: self.pieces and self.pieces[-1].end >= end or not self.on, timeout=6)
            pieces = [p for p in self.pieces if p.end > begin + 0.05 and p.start < end]
        if not pieces:
            raise Problem("Nothing was recorded." + (f" {self.problem}" if self.problem else ""))
        runs = sorted({p.run for p in pieces})
        return [(self.put_together([p for p in pieces if p.run == run], folder, title if len(runs) == 1 else f"{title}, part {i}", end), next(p.start for p in pieces if p.run == run))
                for i, run in enumerate(runs, 1)]


class Hotkey:
    def __init__(self, helper: Helper):
        self.helper = helper

    def set(self, keys: str) -> None:
        *held, key = keys.split("+")
        if key in KEYS:
            self.helper.tell("key", KEYS[key], sum(HELD[h] for h in held))

    def stop(self) -> None:
        if self.helper.process:
            self.helper.tell("nokey")


def in_front() -> str:
    from AppKit import NSWorkspace
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    name = str(app.localizedName() or "") if app else ""
    return "Desktop" if name in {"", "Finder", NAME, KEPT, "loginwindow"} else name


def monitors() -> list[Any]:
    from AppKit import NSScreen
    from capture import Monitor
    all_ = list(NSScreen.screens())
    top = all_[0].frame().size.height if all_ else 0       # a Mac counts from the bottom of its main screen
    found = []
    for i, one in enumerate(all_):
        f, k, number = one.frame(), one.backingScaleFactor(), int(one.deviceDescription()["NSScreenNumber"])
        found.append((f.origin.x, Monitor(str(one.localizedName()) + f" {number}", str(one.localizedName()), int(f.origin.x), int(top - f.origin.y - f.size.height), int(f.size.width * k), int(f.size.height * k), i == 0, number, rate=int(one.maximumFramesPerSecond() or 60))))
    return [m for _, m in sorted(found, key=lambda x: x[0])]


def picture_of(screen: Any, wide: int = 480) -> bytes:
    from AppKit import NSScreen
    k = next((s.backingScaleFactor() for s in NSScreen.screens() if int(s.deviceDescription()["NSScreenNumber"]) == screen.handle), 1)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        kept = Path(tmp, "seen.jpg")
        subprocess.run(["screencapture", "-x", "-t", "jpg", "-R", f"{screen.x},{screen.y},{int(screen.width / k)},{int(screen.height / k)}", str(kept)], capture_output=True, timeout=10)
        if not kept.is_file():
            return b""
        subprocess.run(["sips", "-Z", str(wide), str(kept)], capture_output=True, timeout=10)
        return kept.read_bytes()


def when_opened_again(show: Callable[[], None]) -> Any:
    """A click on its picture in the Dock brings a hidden window back."""
    from Foundation import NSNotificationCenter
    return NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        "NSApplicationDidBecomeActiveNotification", None, None, lambda _: threading.Thread(target=show, daemon=True).start())


def opens_with_computer(on: bool) -> None:
    where, kept = place(), Path.home() / "Library" / "LaunchAgents" / f"{IDENTIFIER}.plist"
    if on and where:
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(plistlib.dumps({"Label": IDENTIFIER, "ProgramArguments": ["/usr/bin/open", "-g", str(where), "--args", "--hidden"], "RunAtLoad": True}))
    elif not on:
        kept.unlink(missing_ok=True)


def allow() -> None:
    subprocess.Popen(["open", SETTING])


@functools.cache
def _dragger() -> Any:
    import objc
    from Foundation import NSObject

    class Dragger(NSObject):
        """What the Mac asks about a file that's being dragged out."""
        @objc.typedSelector(b"Q@:@q")
        def draggingSession_sourceOperationMaskForDraggingContext_(self, session, context):
            return 1                         # only ever a copy

        @objc.typedSelector(b"v@:@{CGPoint=dd}Q")
        def draggingSession_endedAtPoint_operation_(self, session, point, operation):
            self.taken = operation != 0
            self.ended.set()
    return Dragger


def drag_out(window: Any, path: Path) -> bool:
    """The Mac's side of shell.drag_out."""
    from AppKit import NSDraggingItem, NSEvent, NSEventTypeLeftMouseDragged, NSWorkspace
    from Foundation import NSURL, NSMakeRect, NSProcessInfo
    from PyObjCTools import AppHelper
    dragger = _dragger().alloc().init()
    dragger.ended, dragger.taken = threading.Event(), False

    def drag() -> None:
        try:
            if not NSEvent.pressedMouseButtons() & 1:    # it was let go by now
                return dragger.ended.set()
            there, view = window.native, window.native.contentView()
            at = there.mouseLocationOutsideOfEventStream()
            spot = view.convertPoint_fromView_(at, None)
            item = NSDraggingItem.alloc().initWithPasteboardWriter_(NSURL.fileURLWithPath_(str(path)))
            item.setDraggingFrame_contents_(NSMakeRect(spot.x - 24, spot.y - 24, 48, 48), NSWorkspace.sharedWorkspace().iconForFile_(str(path)))
            moved = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                NSEventTypeLeftMouseDragged, at, 0, NSProcessInfo.processInfo().systemUptime(), there.windowNumber(), None, 0, 1, 1)
            view.beginDraggingSessionWithItems_event_source_([item], moved, dragger)
        except Exception:
            dragger.ended.set()
            raise
    AppHelper.callAfter(drag)
    dragger.ended.wait()
    return dragger.taken


def tint(window: Any, theme: str, colors: tuple[str, str]) -> None:
    """The Mac's side of shell.tint."""
    from AppKit import NSAppearance, NSColor
    from PyObjCTools import AppHelper

    def paint() -> None:
        there = window.native
        there.setAppearance_(NSAppearance.appearanceNamed_({"dark": "NSAppearanceNameDarkAqua", "light": "NSAppearanceNameAqua"}[theme]) if theme else None)
        dark = "Dark" in there.effectiveAppearance().name()
        there.setTitlebarAppearsTransparent_(True)
        there.setBackgroundColor_(NSColor.colorWithSRGBRed_green_blue_alpha_(*(c / 255 for c in bytes.fromhex(colors[dark][1:])), 1))
    AppHelper.callAfter(paint)


def ding() -> None:
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

