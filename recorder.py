"""Recorder: the screen, the camera, or both, from one press to the next. The screen is filmed by capture.py (mac.py on a Mac), the camera by
the page (screen.html), and this puts them together."""
from __future__ import annotations

import shutil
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

SOURCES = {"screen", "camera", "both"}
CORNERS = {"Bottom right": ("W-w-M", "H-h-M"), "Bottom left": ("M", "H-h-M"), "Top right": ("W-w-M", "M"), "Top left": ("M", "M")}
FOREVER = 1e9


class RecorderApp(shell.App):
    SIZE, SMALLEST = (820, 720), (620, 520)
    DEFAULTS = {"folder": "", "source": "screen", "microphone": True, "sound": True, "fps": 60, "screen": 0, "corner": "Bottom right", "count": True, "tuck": True,
                "camera": "", "keys": "Ctrl+Alt+R"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Videos") / "Recordings")
        if self.options["source"] not in SOURCES:
            self.options["source"] = "screen"
        if self.options["corner"] not in CORNERS:
            self.options["corner"] = "Bottom right"
        if MAC:
            import mac
            self.helper = mac.Helper(self.helper_said)
            self.recorder, self.hotkey = mac.MacLongRecorder(self.film_changed, self.helper), mac.Hotkey(self.helper)
        else:
            self.recorder, self.hotkey = capture.LongRecorder(self.film_changed), background.Hotkey(self.press, self.taken_key)
        self.state, self.count, self.begun_at, self.text, self.fraction = "off", 0, 0.0, "", None      # off, counting, on, saving
        self.source = self.options["source"]                                                         # of the one that's being made
        self.film: Path | None = None        # what the camera has seen so far
        self.film_at, self.filmed = 0.0, threading.Event()
        self.turn = threading.Lock()
        self.fresh = ""
        self.recordings: list[dict[str, Any]] = []
        self.look()

    def functions(self) -> list[Any]:
        return [*super().functions(), self.press, self.set_keys, self.hold_keys, self.thumb, self.remove, self.rename, self.allow, self.camera_began, self.camera_part, self.camera_ended]

    def menu(self) -> list[Any]:
        return [("Start or stop", self.press)]

    def view(self) -> dict[str, Any]:
        return {"state": self.state, "count": self.count, "source": self.source if self.state != "off" else self.options["source"], "long": max(0.0, time.time() - self.begun_at) if self.state == "on" else 0,
                "text": self.text, "fraction": self.fraction, "recordings": self.recordings, "fresh": self.fresh, "screens": capture.screens(), "corners": list(CORNERS), "mac": MAC, "app": NAME,
                "forbidden": getattr(self.recorder, "forbidden", False), "folder_name": Path(self.options["folder"]).name}

    def begin(self) -> None:
        self.hotkey.set(self.options["keys"])

    # ---- the key

    def set_keys(self, keys: str) -> None:
        try:
            held, _ = background.parts(keys)
        except (ValueError, KeyError) as error:
            raise Problem("That key can't be used. Try Ctrl and Alt with a letter.") from error
        if not held and not keys.startswith("F"):
            raise Problem("Hold Ctrl, Alt or Shift with it, or typing that key would start a recording.")
        self.options["keys"], self.notice = keys, ""
        self.keep()
        self.hotkey.set(keys)

    def hold_keys(self) -> None:
        self.hotkey.stop()

    def taken_key(self, keys: str) -> None:
        self.say(f"Another app already uses {keys}. Choose another key under Options.")

    def helper_said(self, word: str, rest: str) -> None:
        if self.recorder.hear(word, rest):
            return
        if word == "pressed":
            threading.Thread(target=self.press, daemon=True).start()
        elif word == "taken":
            self.taken_key(self.options["keys"].replace("Alt", "Option"))

    def allow(self) -> None:
        if MAC:
            import mac
            mac.allow()

    # ---- recording

    def film_changed(self) -> None:
        self.change()

    def press(self) -> None:
        """Starts, or stops. The same button and the same key do both."""
        if not self.turn.acquire(blocking=False):
            return
        try:
            if self.state == "off":
                self.state, self.source, self.text, self.notice, self.fresh = "counting", self.options["source"], "", "", ""
                self.count = 3 if self.options["count"] else 0
                self.busy(True)
                if self.source != "screen":
                    self.come_back()         # the page has to be there to film
                threading.Thread(target=self.start, daemon=True).start()
            elif self.state == "counting":
                self.end("")
            elif self.state == "on":
                self.state, self.text, self.fraction = "saving", "Saving", None
                threading.Thread(target=self.save, args=(time.time(),), daemon=True).start()
        finally:
            self.turn.release()
            self.change()

    def end(self, problem: str) -> None:
        """Back to where it can start again."""
        if self.recorder.on:
            self.recorder.stop()
        self.forget_film()
        self.state, self.count, self.text, self.fraction, self.notice = "off", 0, "", None, problem
        self.busy(False)
        self.look()
        self.change()

    def forget_film(self) -> None:
        film, self.film = self.film, None
        if film:
            shutil.rmtree(film.parent, ignore_errors=True)

    def start(self) -> None:
        with_screen, with_camera = self.source != "camera", self.source != "screen"
        self.filmed.clear()
        self.film_at = 0.0
        if with_camera:
            self.film = Path(tempfile.mkdtemp(prefix="recorder-")) / "camera"
        if with_screen:                      # it's warm by the time the counting is done
            self.recorder.sound = self.options["sound"]
            self.recorder.start(FOREVER, self.options["fps"], self.options["screen"], self.options["microphone"])
        ready = time.time() + (45 if MAC else 15)
        while self.count > 0 and self.state == "counting":
            if self.count == 1 and with_screen and not with_camera:
                self.step_aside()
            time.sleep(1)
            self.count -= 1
            self.change()
        if with_screen and not with_camera and not self.options["count"]:
            self.step_aside()
            time.sleep(0.6)
        while self.state == "counting" and with_screen and not self.recorder.running and time.time() < ready:
            if not self.recorder.on:
                break
            time.sleep(0.05)
        if self.state != "counting":
            return
        if with_screen and not self.recorder.running:
            said = self.recorder.problem or f"The screen can't be filmed. {getattr(self.recorder, 'why', '')}".strip()
            self.come_back()
            return self.end(said)
        self.begun_at, self.state = time.time(), "on"
        self.change()
        if with_camera:
            end = time.time() + 12
            while not self.film_at and self.state == "on" and time.time() < end:
                time.sleep(0.05)
            if self.state == "on" and not self.film_at:
                self.end("The camera didn't start. Another app may be using it.")
            elif self.state == "on" and with_screen:
                self.step_aside()
                self.begun_at = max(time.time() + (0.6 if self.options["tuck"] else 0), self.film_at)
                self.change()

    def step_aside(self) -> None:
        """The window isn't in the picture, unless you want it there."""
        if self.window and self.options["tuck"]:
            self.window.minimize()

    def come_back(self) -> None:
        if self.window:
            self.front()

    # ---- the camera: the page films, and hands over what it has every second

    def camera_began(self, at: float) -> None:
        self.film_at = at
        self.change()

    def camera_part(self, path: str) -> None:
        part = self.file_of(path)
        if self.film:
            with open(self.film, "ab") as film:
                film.write(part.read_bytes())
        shutil.rmtree(part.parent, ignore_errors=True)

    def camera_ended(self, problem: str = "") -> None:
        self.filmed.set()
        if problem and self.state in {"on", "counting"}:
            self.come_back()
            self.end(problem)

    # ---- the finished file

    def save(self, stopped: float) -> None:
        folder, title = Path(self.options["folder"]), f"Recording {time.strftime('%Y-%m-%d %H.%M.%S', time.localtime(self.begun_at))}"
        screen: list[tuple[Path, float]] = []
        try:
            if self.source != "camera":
                screen = self.recorder.finish(self.begun_at, stopped, folder, title)
                self.recorder.stop()
            if self.source != "screen":
                self.filmed.wait(15)
                if not self.film or not self.film.is_file() or not self.film.stat().st_size:
                    raise Problem("The camera didn't record anything." + (" The screen was saved." if screen else ""))
                made = self.together(screen, folder, title, stopped - self.begun_at) if screen else self.only_camera(folder, title, stopped - self.film_at)
            else:
                made = screen[0][0]
            self.fresh = str(made)
            self.come_back()
            self.end("")
        except Exception as error:
            self.come_back()
            self.end(str(error) if isinstance(error, Problem) else f"Something unexpected went wrong. {type(error).__name__}: {error}")

    def progress(self, fraction: float) -> None:
        if self.fraction is None or fraction - self.fraction > 0.01 or fraction >= 1:
            self.fraction, self.text = fraction, "Putting it together"
            self.change()

    @staticmethod
    def picture() -> list[str]:
        return media.chip() or media.video_args()

    def only_camera(self, folder: Path, title: str, long: float) -> Path:
        about = media.probe(self.film)
        target = shell.free_name(folder, title, "mp4")
        look = ["-c:v", "copy"] if about.codec == "h264" else ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-r", "30", *self.picture()]
        return self.make(["-i", str(self.film), "-map", "0:v:0", "-map", "0:a:0?", *look, "-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "192k"], target, long)

    def together(self, screen: list[tuple[Path, float]], folder: Path, title: str, long: float) -> Path:
        """The camera in a corner of the screen, with round corners of its own."""
        base, begins = screen[0]
        about, camera = media.probe(base), media.probe(self.film)
        wide = round(about.width * 0.22 / 2) * 2
        tall = round(wide * (camera.height or 9) / (camera.width or 16) / 2) * 2
        margin, round_ = round(about.width * 0.018), max(4, round(wide * 0.07))
        mask = self.film.with_name("mask.png")
        inside = f"lte(hypot(max(0,abs(X-{wide}/2+.5)-({wide}/2-{round_})),max(0,abs(Y-{tall}/2+.5)-({tall}/2-{round_}))),{round_})"
        media.run(["-f", "lavfi", "-i", f"color=black:s={wide}x{tall}", "-vf", f"format=gray,geq=lum='255*{inside}'", "-frames:v", "1", "-update", "1", str(mask)])
        x, y = (v.replace("M", str(margin)) for v in CORNERS[self.options["corner"]])
        graph = (f"[1:v]setpts=PTS-STARTPTS+{max(0.0, self.film_at - begins):.3f}/TB,scale={wide}:{tall},format=yuv420p[c];[2:v]format=gray[m];[c][m]alphamerge[r];"
                 f"[0:v][r]overlay=x={x}:y={y}:eof_action=pass,format=yuv420p[v]")
        target = shell.free_name(folder, f"{title} with camera", "mp4")
        made = self.make(["-i", str(base), "-i", str(self.film), "-loop", "1", "-framerate", "30", "-i", str(mask), "-filter_complex", graph, "-map", "[v]", "-map", "0:a:0?", *self.picture(),
                          "-c:a", "copy"], target, about.duration)
        if len(screen) > 1:                  # the screen changed its size: the rest is there, without the camera
            return made
        base.unlink(missing_ok=True)
        try:
            return made.rename(base)
        except OSError:
            return made

    def make(self, args: list[str], target: Path, long: float) -> Path:
        try:
            media.run([*args, "-t", f"{long:.3f}", "-movflags", "+faststart", str(target)], long, self.progress)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target

    # ---- what's been recorded

    def look(self) -> None:
        folder = Path(self.options["folder"])
        found = sorted((p for p in folder.glob("*.mp4") if p.stat().st_size), key=lambda p: p.stat().st_mtime, reverse=True)[:200] if folder.is_dir() else []
        for path in found:
            shell.link(path)
        self.recordings = [{"path": str(p), "name": p.stem, "at": p.stat().st_mtime, "size": shell.size_text(p.stat().st_size)} for p in found]

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        self.look()
        self.change()

    def choose_folder(self, option: str = "folder") -> None:
        super().choose_folder(option)
        self.arrive([])

    def thumb(self, path: str) -> dict[str, Any]:
        source = self.file_of(path)
        return {"src": shell.link(media.thumbnail(source)), "length": shell.clock(media.probe(source).duration)}

    def remove(self, path: str) -> None:
        shell.to_bin(self.file_of(path))
        self.arrive([])

    def rename(self, path: str, name: str) -> None:
        source, name = self.file_of(path), shell.safe_name(name)
        target = source.with_name(name + source.suffix)
        if target != source:
            if target.exists():
                raise Problem("There's a recording with that name already.")
            source.rename(target)
        self.arrive([])

    # ---- the window

    def started(self) -> None:
        shell.allow_camera(self.window)

    def close(self) -> None:
        if self.state == "on" and self.source == "screen":       # nothing that was recorded is lost by closing
            self.state = "saving"
            self.save(time.time())
        self.hotkey.stop()
        self.recorder.stop()
        self.forget_film()
        if MAC:
            self.helper.end()
        super().close()


def pretend_camera() -> None:
    """For the check on the computers that build it, which have no camera: the browser draws one. (This setting is the only one whose text
    reaches the browser as it is.)"""
    if WINDOWS:
        import webview
        webview.settings["REMOTE_DEBUGGING_PORT"] = "0 --use-fake-device-for-media-stream"


def make(folder: Path | None) -> dict[str, shell.App]:
    if not folder:
        pretend_camera()
    app = RecorderApp(folder)
    if folder and __name__ == "__main__":
        app.begin()
    return {"": app}


def check(app: RecorderApp, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app records this very screen, and then what a camera sees, where there is one."""
    app.options |= {"source": "screen", "fps": 30, "count": False, "microphone": False, "tuck": False}
    app.change()

    def record(source: str, seconds: float) -> media.Media:
        before = set(Path(app.options["folder"]).glob("*.mp4"))
        app.options["source"] = source
        app.change()
        app.press()
        end = time.time() + 60
        while (app.state != "on" or (source != "screen" and not app.film_at)) and app.state != "off" and time.time() < end:
            time.sleep(0.1)
        if app.state != "on":
            raise RuntimeError(f"it doesn't record the {source} ({app.notice or app.state})")
        time.sleep(seconds)
        app.press()
        end = time.time() + 120
        while app.state != "off" and time.time() < end:
            time.sleep(0.1)
        new = set(Path(app.options["folder"]).glob("*.mp4")) - before
        if app.notice or len(new) != 1:
            raise RuntimeError(f"the {source} wasn't saved ({app.notice or new})")
        return media.probe(new.pop())
    for attempt in range(4):
        try:
            made = record("screen", 6)
            break
        except RuntimeError as error:        # GitHub's Macs sometimes drop Apple's recorder for a minute, right after something else used it
            if not MAC or attempt == 3 or "interrupted" not in str(error):
                raise
            lines.append(f"..  {error}. Again in 30 seconds")
            app.recorder.helper.end()
            time.sleep(30)
    if not made.video or not 5 <= made.duration <= 9:
        raise RuntimeError(f"the recording is wrong ({made})")
    lines.append(f"OK  records the screen: {made.width}x{made.height}, {made.duration:.1f}s")
    if WINDOWS:
        for source in ("camera", "both"):
            made = record(source, 5)
            if not made.video or not 4 <= made.duration <= 8:
                raise RuntimeError(f"the recording of the {source} is wrong ({made})")
            lines.append(f"OK  records the {source}: {made.width}x{made.height}, {made.duration:.1f}s")


if __name__ == "__main__":
    shell.main(make, check)
