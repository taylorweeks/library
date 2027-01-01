"""Video Editor: a timeline for video, pictures, text and sound, with a media pool and the tag editor inside.

The page (screen.html) holds the project and shows it. This keeps the files, measures them, and makes the finished one (render.py).
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import engine
import media
import parts
import pool
import render
import shell
import tagging
import updater
from shell import Problem
from tagapp import TagEditor
from updater import NO_WINDOW

SOUNDS = {"mp3", "wav", "flac", "m4a"}


class Blurring:
    """A video that's read by one ffmpeg and written by another, with the page in between."""

    AT_ONCE = 100_000_000        # bytes

    def __init__(self, target: Path, size: int, reads: list[str], writes: list[str]):
        self.target, self.size, self.count = target, size, 0
        self.folder = Path(tempfile.mkdtemp(prefix="t-studio-blur-"))
        self.said = open(self.folder / "said.txt", "w+b")  # noqa: SIM115  (it's closed in the end)
        start = [media.tool(), "-hide_banner", "-loglevel", "error", "-y"]
        self.reader = subprocess.Popen([*start, *reads], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **NO_WINDOW)
        self.writer = subprocess.Popen([*start, *writes], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.said, **NO_WINDOW)

    def more(self) -> Path | None:
        data = self.reader.stdout.read(max(2, self.AT_ONCE // self.size) * self.size)
        if len(data) < self.size:
            return None
        self.count += 1
        path = self.folder / f"{self.count}.raw"
        path.write_bytes(data[:len(data) // self.size * self.size])
        (self.folder / f"{self.count - 1}.raw").unlink(missing_ok=True)
        return path

    def put(self, path: Path) -> None:
        try:
            with open(path, "rb") as file:
                shutil.copyfileobj(file, self.writer.stdin, 1 << 20)
        except OSError as error:
            raise self.wrong() from error
        shutil.rmtree(path.parent, ignore_errors=True)

    def finish(self) -> None:
        self.writer.stdin.close()
        if self.writer.wait(600):
            raise self.wrong()
        self.stop(True)

    def wrong(self) -> Problem:
        self.said.seek(0)
        lines = self.said.read().decode("utf-8", "replace").strip().splitlines()
        self.stop()
        return Problem("The motion blur couldn't be saved. " + (lines[-1] if lines else ""))

    def stop(self, keep: bool = False) -> None:
        for process in (self.reader, self.writer):
            if process.poll() is None:
                process.kill()
                process.wait()
        self.said.close()
        shutil.rmtree(self.folder, ignore_errors=True)
        if not keep:
            self.target.unlink(missing_ok=True)


class VideoEditor(shell.Projects):
    OPENS = {"video", "sound", "picture"}
    SIZE, SMALLEST = (1280, 820), (940, 620)
    PAGE_FILES = {"blur.js"}
    DEFAULTS = {"folder": "", "shortcuts": {}, "format": "mp4", "quality": "", "limit": 20, "font": "Arial",
                "pool": [], "imported": [], "link_type": "mp4", "link_video": "1080p", "link_sound": "Best"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Videos") / "Edits")
        self.job: dict[str, Any] = {}
        self.thread: threading.Thread | None = None
        self.cancel = threading.Event()
        self.room, self.rooms, self.refreshed, self.moved = "edit", {}, 0, 0
        self.pool = pool.Pool(self)
        self.blurring: Blurring | None = None

    def functions(self) -> list[Any]:
        return [*super().functions(), *self.pool.functions(), self.about, self.strip, self.peaks, self.beats, self.silences, self.sound_of, self.playable, self.light, self.frame,
                self.reverse, self.under, self.steady, self.apart, self.blur, self.blur_next, self.blur_put, self.blur_stop, self.voice, self.part, self.get_part, self.captions, self.own_picture, self.make, self.stop, self.enter, self.tags]

    def view(self) -> dict[str, Any]:
        return super().view() | {"folder_name": Path(self.options["folder"]).name, "job": self.job, "refreshed": self.refreshed, "room": self.room, "moved": self.moved, "rooms": list(self.rooms),
                               "pool": self.pool.view()}

    def menu(self) -> list[Any]:
        return [("Choose files", lambda: self.rooms.get(self.room, self).choose_files())]

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        if (extra or {}).get("refresh"):            # a picture of the project was changed in the Photo Editor
            self.refreshed += 1
            return self.change()
        if (extra or {}).get("how") != "dropped" or self.room == "edit":
            self.lead("edit")
            self.pool.add([p for p in paths if Path(p).is_dir()])
            if (extra or {}).get("how") == "dropped":
                self.pool.import_files([p for p in paths if Path(p).is_file() and shell.look_into(p)])
            return super().arrive([p for p in paths if not Path(p).is_dir()], extra)
        self.dropped_here(paths)

    # ---- the rooms: editing, and tags

    def enter(self, room: str) -> None:
        """The page went to another room."""
        if room in {"edit", *self.rooms}:
            self.room = room

    def lead(self, room: str) -> None:
        """Takes the page to another room."""
        if room != self.room:
            self.room, self.moved = room, self.moved + 1
            self.change()

    def dropped(self, event: dict[str, Any]) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        if paths := [f["pywebviewFullPath"] for f in files if f.get("pywebviewFullPath")]:
            self.dropped_here(paths)

    def choose_files(self) -> None:
        self.pool.choose_media()

    def dropped_here(self, paths: list[str]) -> None:
        if self.room == "edit":
            self.arrive(paths, {"how": "dropped"})
        else:
            self.rooms["tags"].arrive(paths)

    def tags(self, path: str) -> None:
        """A song's title, artist and cover, in the other room."""
        if self.home:
            self.home.bring("tag-editor", [str(self.file_of(path))], {})
            return
        self.rooms["tags"].arrive([str(self.file_of(path))])
        self.lead("tags")

    def occupied(self) -> None:
        """Closing asks first while it's saving something or getting something."""
        self.busy(self.thread is not None or self.pool.working)

    def refresh_parts(self) -> str:
        found = updater.update_downloader()
        threading.Thread(target=engine.warm_up, daemon=True).start()
        return "The part that reads links was updated. Reopen the app to use it." if found else ""

    # ---- what's in a file

    def about(self, path: str) -> dict[str, Any]:
        source, link = self.file_of(path), ""
        if shell.kind(source) == "picture":
            link = shell.link(media.showable(source))
            try:
                source = media.flat(source)
            except Problem:
                return {"duration": 0, "w": 0, "h": 0, "fps": 0, "video": True, "audio": False, "codec": "", "link": link}     # the page tries it by itself
        found = media.probe(source)
        return {"duration": found.duration, "w": found.width, "h": found.height, "fps": found.fps, "video": found.video, "audio": found.audio, "sounds": found.sounds, "codec": found.codec, "link": link, "moves": shell.kind(path) == "picture" and media.probe(self.file_of(path)).duration > 0.15}

    def strip(self, path: str, duration: float) -> str:
        return shell.link(media.strip(self.file_of(path), duration))

    def peaks(self, path: str) -> list[int]:
        return media.peaks(self.file_of(path))

    def beats(self, path: str) -> list[float]:
        return media.beats(self.file_of(path))

    def silences(self, path: str) -> list[list[float]]:
        return media.silences(self.file_of(path))

    def sound_of(self, path: str, effects: list[str]) -> str:
        return shell.link(render.treat(str(self.file_of(path)), effects))

    def playable(self, path: str) -> str:
        """A copy that the window can play, of a video that it can't. The finished file is still made from the real one."""
        source = self.file_of(path)

        def make(target: Path) -> None:
            self.say(f"Getting {source.name} ready to play")
            try:
                media.run(["-i", str(source), "-map", "0:v:0?", "-map", "0:a:0?", "-vf", (f"{media.TO_SDR}," if media.probe(source).hdr and media.tone_maps() else "") + "scale='min(1920,iw)':-2", *media.quick(), "-g", "15", "-c:a", "aac", "-movflags", "+faststart", str(target)])
            finally:
                self.say("")
        return shell.link(media.cached(source, "playable", "mp4", make))

    def light(self, path: str) -> str:
        """A small copy to look through while dragging along the timeline: every few pictures one that stands by itself, so any moment is there at once."""
        source = self.file_of(path)
        about = media.probe(source)
        if not about.video or not 2 < about.duration < 3600:
            return ""

        def make(target: Path) -> None:
            how = [*media.quick()[:2], *media.LIGHT.get(media.quick()[1], ["-preset", "ultrafast", "-crf", "27"]), "-pix_fmt", "yuv420p"] if shell.WINDOWS or shell.MAC else ["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "2M"]
            look = (f"{media.TO_SDR}," if about.hdr and media.tone_maps() else "") + "scale='if(gte(iw,ih),-2,min(480,iw))':'if(gte(iw,ih),min(480,ih),-2)':flags=fast_bilinear"
            media.run(["-hwaccel", "auto", "-threads", "2", "-i", str(source), "-map", "0:v:0", "-an", "-vf", look, "-fps_mode", "passthrough", *how, "-g", "8", "-threads", "2", "-movflags", "+faststart", str(target)] if shell.WINDOWS or shell.MAC else
                      ["-i", str(source), "-map", "0:v:0", "-an", "-vf", look, *how, "-g", "8", "-threads", "2", str(target)])
        return shell.link(media.cached(source, "light", "mp4" if shell.WINDOWS or shell.MAC else "webm", make))

    # ---- new files for the project

    def own(self) -> Path:
        folder = (self.folder or self.projects.parent) / "made"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def frame(self, path: str, at: float) -> dict[str, str]:
        """One moment of a video, as a picture."""
        source = self.file_of(path)
        target = shell.free_name(self.own(), f"{source.stem} still", "png")
        media.run(["-ss", f"{max(0, at):.3f}", "-i", str(source), "-map", "0:v:0", "-frames:v", "1", "-update", "1", str(target)])
        if not target.stat().st_size:
            raise Problem("There's no picture at that moment.")
        return {"path": str(target), "link": shell.link(target)}

    def reverse(self, path: str, begin: float, long: float) -> dict[str, str]:
        source = self.file_of(path)
        if long > 60:
            raise Problem("Only up to a minute can be reversed at once. Split off the part you want first.")
        about = media.probe(source)
        target = shell.free_name(self.own(), f"{source.stem} reversed", "mp4" if about.video else "wav")
        look = ["-vf", "scale='if(gte(iw,ih),min(1920,iw),-2)':'if(gte(iw,ih),-2,min(1920,ih))',reverse", *(media.chip() or media.video_args())] if about.video else []
        heard = ["-af", "areverse", *(["-c:a", "aac", "-b:a", "256k"] if about.video else [])] if about.audio else []
        media.run(["-ss", f"{begin:.3f}", "-t", f"{long:.3f}", "-i", str(source), *look, *heard, str(target)])
        return {"path": str(target), "link": shell.link(target)}

    def steady(self, path: str, begin: float, long: float) -> dict[str, str]:
        """The same bit of video without the shaking."""
        source = self.file_of(path)
        if long > 300:
            raise Problem("Only up to five minutes can be steadied at once. Split off the part you want first.")
        about, target = media.probe(source), shell.free_name(self.own(), f"{source.stem} steady", "mp4")
        found = self.own() / "shakes.trf"
        name = str(found).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        piece = ["-ss", f"{begin:.3f}", "-t", f"{long:.3f}", "-i", str(source)]
        media.run([*piece, "-an", "-vf", f"vidstabdetect=shakiness=6:accuracy=12:result='{name}'", "-f", "null", "-"])
        media.run([*piece, "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"vidstabtransform=input='{name}':smoothing=20:zoom=1:optzoom=1:interpol=bicubic,unsharp=5:5:0.4:3:3:0,scale=trunc(iw/2)*2:trunc(ih/2)*2",
                   *(media.chip() or media.video_args()), *(["-c:a", "aac", "-b:a", "256k"] if about.audio else []), str(target)])
        return {"path": str(target), "link": shell.link(target)}

    def apart(self, path: str) -> list[dict[str, str]]:
        """The game and the voice of a clip or a recording, which has them side by side."""
        return [{"path": str(p), "link": shell.link(p)} for p in media.apart(self.file_of(path))]

    # ---- motion blur. The page works it out on the graphics card (blur.js), a bit at a time

    def blur(self, path: str, begin: float, long: float, much: float) -> dict[str, Any]:
        """`much`: for how long the shutter is open, in pictures of the finished video."""
        source = self.file_of(path)
        if long > 1800:
            raise Problem("Only up to half an hour can get motion blur at once. Split off the part you want first.")
        self.blur_stop()
        about, target = media.probe(source), shell.free_name(self.own(), f"{source.stem} motion blur", "mp4")
        often = max(1.0, about.fps / 60)             # it was filmed this much more often than it's shown
        w, h = math.ceil(about.width / 8) * 8, math.ceil(about.height / 2) * 2
        mixed = max(1, round(often * much))
        after = f"tmix=frames={mixed},fps=60" if often > 1.01 else f"tmix=frames={mixed}" if mixed > 1 else "null"
        last = [*(media.chip() or ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p"]), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
        piece, heard = ["-ss", f"{begin:.3f}", "-t", f"{long:.3f}", "-i", str(source)], ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "256k"]
        ready = f"fps={about.fps},setparams=colorspace={media.MATRIX[about.colors]},scale={w}:{h}:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p"
        if often * much >= 8:                        # there are enough real ones
            media.run([*piece, "-map", "0:v:0", *heard, "-vf", f"{ready},{after}", *last, str(target)], long, lambda f: self.say(f"Adding motion blur, {f:.0%}"))
            self.say("")
            return {"path": str(target), "link": shell.link(target)}
        self.blurring = Blurring(target, w * h * 3 // 2, [*piece, "-map", "0:v:0", "-vf", ready, "-f", "rawvideo", "-"],
                                 ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(about.fps), "-i", "-", *piece, "-map", "0:v:0", *(x.replace("0:a", "1:a") for x in heard), "-vf", after, *last, "-shortest", str(target)])
        return {"w": w, "h": h, "count": round(long * about.fps), "open": min(1.0, often * much)}

    def blur_next(self) -> dict[str, Any] | None:
        """The next pictures as they are, one after the other in a file, or nothing after the last."""
        got = self.blurring.more() if self.blurring else None
        return {"path": str(got), "link": shell.link(got)} if got else None

    def blur_put(self, path: str) -> dict[str, str] | None:
        """The same pictures, blurred. Nothing: that was all, and here's the video."""
        work = self.blurring
        if path:
            work.put(self.file_of(path))
            return None
        self.blurring = None
        work.finish()
        return {"path": str(work.target), "link": shell.link(work.target)}

    def blur_stop(self) -> None:
        if self.blurring:
            self.blurring.stop()
            self.blurring = None

    def voice(self, path: str) -> dict[str, str]:
        """What was just spoken, kept as a proper file."""
        source = self.file_of(path)
        folder = Path(self.told("recorder").get("folder") or self.own()) / "Voice"
        target = shell.free_name(folder, f"Voice {time.strftime('%Y-%m-%d %H.%M.%S')}", "wav")
        media.run(["-i", str(source), "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0", "-ar", "48000", "-c:a", "pcm_s16le", str(target)])
        self.pool.now.set()
        return {"path": str(target), "link": shell.link(target), "name": target.name}

    # ---- captions

    @staticmethod
    def part(name: str) -> int:
        """How many megabytes are still to be downloaded before this can be used."""
        return 0 if parts.have(name) else parts.size(name)

    def get_part(self, name: str) -> None:
        def progress(f: float) -> None:
            if (text := f"Downloading, {f:.0%}") != self.notice:
                self.say(text)
        try:
            parts.get(name, progress)
        finally:
            self.say("")

    def captions(self, path: str, begin: float, long: float) -> list[dict[str, Any]]:
        """What's said, and when, counted from where the piece begins."""
        source = self.file_of(path)
        sound = media.output(["-ss", f"{begin:.3f}", "-t", f"{long:.3f}", "-i", str(source), "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])

        def progress(f: float) -> None:
            if (text := f"Listening, {f:.0%}") != self.notice:
                self.say(text)
        self.say("Listening")
        try:
            return parts.words_in(sound, progress)
        finally:
            self.say("")

    def under(self, project: dict, above: int, begin: float, end: float, width: int, fps: float) -> dict[str, Any]:
        """What's under a clip, small and gray, for the page to follow something in."""
        self.check(project)
        kept = self.own() / "under.raw"
        kept.write_bytes(render.small_frames(project, {}, above, begin, min(end, begin + 90), width, fps))
        return {"link": shell.link(kept), "height": render.even(width * project["h"] / project["w"])}

    def own_picture(self, path: str) -> str:
        """A copy of a picture for this project alone, which the Photo Editor may then change."""
        source = self.file_of(path)
        if source.parent.parent.name == "Video Editor pictures":
            return str(source)
        folder = shell.known_folder("Pictures") / "Video Editor pictures" / str(int(time.time() * 1000))
        folder.mkdir(parents=True)
        kept = folder / f"{source.stem}.{source.suffix.lstrip('.') if source.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'} else 'png'}"
        if kept.suffix.lower() == source.suffix.lower():
            kept.write_bytes(source.read_bytes())
        else:
            kept.write_bytes(media.showable(source, True).read_bytes())
        shell.link(kept)
        return str(kept)

    # ---- the finished file

    def check(self, project: dict) -> None:
        for clip in project["clips"]:
            if clip["kind"] != "text" and clip["src"] not in shell.link.by_path:
                raise Problem("The project has a file that isn't open here.")

    def make(self, project: dict, title: str, texts: dict[str, str], how: dict[str, Any]) -> None:
        if self.thread:
            return
        self.check(project)
        texts = {k: str(self.file_of(v)) for k, v in texts.items()}
        self.cancel.clear()
        self.job = {"state": "working", "text": "Starting", "fraction": 0}
        self.thread = threading.Thread(target=self.work, args=(project, title, texts, how), daemon=True)
        self.occupied()
        self.thread.start()
        self.change()

    def stop(self) -> None:
        self.cancel.set()

    def work(self, project: dict, title: str, texts: dict[str, str], how: dict[str, Any]) -> None:
        format, last, begun, steps = how["format"], 0.0, time.time(), min(2, max(0, int(how.get("steps") or 0)))

        def progress(fraction: float, text: str = "Saving") -> None:
            nonlocal last
            if time.time() - last > 0.2:
                last = time.time()
                left = (last - begun) * (1 - fraction) / fraction if fraction > 0.03 and last - begun > 3 else 0
                self.job = {"state": "working", "fraction": fraction, "text": "Finishing" if fraction > 0.995 else text + (f", {shell.clock(left)} left" if left >= 1 else "")}
                self.change()

        target = fresh = None
        try:
            folder = self.folder_for(how)
            if self.home and format in SOUNDS and not how.get("elsewhere"):
                folder = folder.with_name("Audio")
            target = shell.free_name(folder, title, format if format in SOUNDS | {"gif"} else "mp4")
            fresh = shell.unfinished(target)                 # it has its own name only once it's whole
            if format in SOUNDS:
                render.make_sound(project, fresh, render.treat, progress, self.cancel, steps)
                heard = [c for c in project["clips"] if c["kind"] == "sound"]
                if heard and len({c["src"] for c in heard}) == 1:   # one song, tidied up: it's still that song
                    tagging.copy_tags(Path(heard[0]["src"]), fresh)
            elif format == "gif":
                render.make_gif(project, fresh, texts, render.treat, how["height"], progress, self.cancel)
            elif format == "small":
                import tempfile
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                    whole = Path(tmp, "whole.mp4")
                    render.make_video(project, whole, texts, render.treat, how["height"], lambda f: progress(f * 0.5), self.cancel)
                    media.fit_size(whole, fresh, int(how["limit"] * 1_000_000), lambda f, text: progress(0.5 + f / 2, text), self.cancel)
            else:
                render.make_video(project, fresh, texts, render.treat, how["height"], progress, self.cancel, steps=steps)
            shell.patiently(os.replace, fresh, target)
            shell.link(target)
            self.job = {"state": "done", "text": f"Saved as {target.name} · {shell.size_text(target.stat().st_size)}", "saved": str(target)}
        except media.Cancelled:
            self.job = {}
        except Exception as error:
            self.job = {"state": "failed", "text": str(error) if isinstance(error, Problem) else f"Something unexpected went wrong. {error}"}
        if target and self.job.get("state") != "done":
            target.unlink(missing_ok=True)
            fresh and fresh.unlink(missing_ok=True)
        with self.lock:
            self.thread = None
            self.occupied()
            self.change()

    def close(self) -> None:
        self.cancel.set()
        self.blur_stop()
        for room in self.rooms.values():
            room.close()
        super().close()
        self.pool.close()
        if thread := self.thread:
            thread.join(5)


def make(folder: Path | None) -> dict[str, Any]:
    editor = VideoEditor(folder)
    editor.rooms = {"tags": TagEditor(folder and folder / "tags")}
    return {"": editor, **editor.rooms}


def check(app: VideoEditor, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app puts a video and a song on its timeline, plays them, and saves the result."""
    usual = shell.WINDOWS or shell.MAC            # (the web view of the tests on Linux has no H.264)
    video, song = folder / ("video.mp4" if usual else "video.webm"), folder / "song.mp3"
    media.run(["-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=d=3", *(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"] if usual else ["-c:v", "libvpx", "-c:a", "libvorbis"]), str(video)])
    media.run(["-f", "lavfi", "-i", "sine=f=660:d=2", str(song)])
    app.arrive([str(video), str(song)])
    wait("window.P && P.clips.length === 2 && P.w === 640", "put files on the timeline")
    wait("(() => { const v = [...pool.values()].find((m) => m.v); return v && v.v.readyState >= 2; })()", "play this kind of video")
    app.window.evaluate_js("(() => { T = 1; split(); addText(); })()")
    wait("P.clips.length === 4", "split and add text")
    app.window.evaluate_js("['go', 'out-go'].forEach((id) => document.getElementById(id).click())")
    wait("view.job.state === 'done' || (view.job.state === 'failed' && (document.title = view.job.text))", "save", 120)
    if app.job["state"] != "done":
        raise RuntimeError(app.job["text"])
    made = media.probe(Path(app.job["saved"]))
    if abs(made.duration - 3) > 0.1 or made.height != 360 or not made.audio:
        raise RuntimeError(f"it was saved wrong ({made})")
    lines.append(f"OK  edits and saves ({(media.chip() or ['', 'without a video chip'])[1]})")
    app.window.evaluate_js("onCard().then((m) => { const b = m.blurrer(64, 64, 1), one = new Uint8Array(6144).map((_, i) => i * 37), two = one.slice(), out = new Uint8Array(6144); two.copyWithin(0, 2); b.first(one); b.step(two, out); b.end(); window.melted = `${out.some((v) => v) ? 'OK ' : 'nothing came out'}`; }).catch((e) => { window.melted = `${e}`; })")
    lines.append(f"{'OK ' if (said := wait('window.melted', 'try the motion blur', 60)).startswith('OK') else '.. '} motion blur{'' if said.startswith('OK') else f': {said}'}")
    clip = Path(app.pool.folders()[0]["path"]) / "A game" / f"Goal{video.suffix}"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(video.read_bytes())
    app.pool.now.set()
    there = "[...document.querySelectorAll('#media .m')].find((m) => m.textContent.includes('Goal'))"
    wait(f"!!{there}", "show a clip in the media pool")
    before = app.window.evaluate_js(f"({there}.click(), P.clips.length)")
    wait(f"P.clips.length === {before + 1}", "add it to the timeline")
    if not app.rooms:                         # in Studio, that's a screen of its own
        lines.append("OK  media pool inside")
        return
    wait("(show('tags'), document.querySelector('#tags iframe')?.contentDocument?.body?.dataset.ready === 'yes')", "show the tags")
    lines.append("OK  media pool and tags inside")


if __name__ == "__main__":
    shell.main(make, check)
