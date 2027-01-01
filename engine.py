"""Download and convert. Nothing in this file knows about the window."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache
from itertools import islice
from pathlib import Path
from typing import Callable

from updater import NO_WINDOW, WINDOWS, kept_tool, yt_dlp

AUDIO = ["mp3", "wav", "m4a", "flac", "aiff", "ogg", "opus"]
VIDEO = ["mp4", "mov", "mkv", "webm"]
LOSSLESS = {"wav", "flac", "aiff"}
SOUND_FILES = {*AUDIO, "aac", "aif", "wma", "mka", "oga", "caf", "amr", "ac3"}      # what can be opened
MEDIA_FILES = {*SOUND_FILES, *VIDEO, "avi", "m4v", "wmv", "flv", "mpg", "mpeg", "ts", "mts", "m2ts", "3gp", "ogv"}

EXE = ".exe" if WINDOWS else ""


class Cancelled(Exception):
    pass


class ConvertError(Exception):
    """An error whose text is fit to show to a person."""


class SiteError(ConvertError):
    """A download that failed on the site's side, so asking again may help."""


# ---------------------------------------------------------------- tools

@cache
def tool(name: str) -> str:
    """Path to ffmpeg or deno: the copy inside the built app, or the installed one."""
    if kept := kept_tool(name):
        return kept
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "bin" / f"{name}{EXE}"
    if getattr(sys, "frozen", False) and bundled.is_file():
        return str(bundled)
    if name == "deno":
        import deno
        return deno.find_deno_bin()
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


# ---------------------------------------------------------------- settings and results

@dataclass
class Settings:
    fmt: str = "mp3"
    audio_kbps: int | None = None      # None = best; keeps the original stream when it can
    max_height: int | None = 1080      # None = highest available
    as_is: bool = False                # keeps the picture just as the site has it, whatever kind that is
    picture: str = "cover"             # "cover", "wave", or a path to an image
    folder: Path = field(default_factory=lambda: Path.home() / "Downloads")

    @property
    def is_video(self) -> bool:
        return self.fmt in VIDEO

    def uses_cover(self, has_picture: bool) -> bool:
        return self.picture == "cover" and not has_picture if self.is_video else self.fmt in {"mp3", "m4a", "flac"}


@dataclass
class Result:
    saved: list[Path] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


@dataclass
class Media:
    duration: float | None = None
    audio: list[dict] = field(default_factory=list)
    video: dict | None = None
    cover: dict | None = None


# fraction (or None = unknown), text, and where they're known: bytes a second, seconds left of this step
Progress = Callable[..., None]


class Pace:
    """How fast something goes and how long it has left. Worked out once a second, so the numbers can be read."""

    def __init__(self, window: float = 8):
        self.window, self.marks, self.last = window, deque(), (None, None)

    def __call__(self, done: float, total: float | None) -> tuple[float | None, float | None]:
        now = time.monotonic()
        if self.marks and now - self.marks[-1][0] < 1:
            return self.last
        self.marks.append((now, done))
        while len(self.marks) > 2 and now - self.marks[1][0] >= self.window:
            self.marks.popleft()
        began, had = self.marks[0]
        if now > began:
            rate = max(0, done - had) / (now - began)
            self.last = (rate or None, max(0, total - done) / rate if total and rate else None)
        return self.last


# ---------------------------------------------------------------- reading files

def probe(path: Path) -> Media:
    """Read a file's streams from ffmpeg's own summary, so ffprobe isn't needed."""
    done = subprocess.run([tool("ffmpeg"), "-hide_banner", "-i", str(path)],
                          stdin=subprocess.DEVNULL, capture_output=True, **NO_WINDOW)
    text = done.stderr.decode("utf-8", "replace")
    media = Media()
    if m := re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", text):
        media.duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for m in re.finditer(r"^\s*Stream #0:(\d+)[^\n]*?: (Video|Audio): (\w+)([^\n]*)", text, re.M):
        stream = {"index": int(m[1]), "codec": m[3], "mono": bool(re.search(r"\bmono\b", m[4]))}
        if m[2] == "Audio":
            media.audio.append(stream)
            continue
        size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", m[4])
        stream["size"] = (int(size[1]), int(size[2])) if size else (0, 0)
        stream["yuv420p"] = bool(re.search(r"\byuvj?420p\b", m[4]))
        if "attached pic" in m[4]:
            media.cover = media.cover or stream
        elif media.video is None:
            media.video = stream
    return media


# ---------------------------------------------------------------- running ffmpeg

def run_ffmpeg(args: list[str], duration: float | None, progress: Progress | None,
               label: str, cancel: threading.Event) -> None:
    command = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
               "-progress", "pipe:1", "-nostats", *args]
    pace = Pace()
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=errors, **NO_WINDOW)
        try:
            for raw in process.stdout:
                if cancel.is_set():
                    raise Cancelled
                key, _, value = raw.decode("ascii", "replace").strip().partition("=")
                if key == "out_time_us" and progress and value.lstrip("-").isdigit():
                    done = max(0, int(value)) / 1e6
                    progress(min(done / duration, 1.0) if duration else None, label, None, pace(done, duration)[1])
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            errors.seek(0)
            lines = errors.read().decode("utf-8", "replace").strip().splitlines()
            raise ConvertError("Couldn't convert this file. " + (lines[-1] if lines else ""))


# ---------------------------------------------------------------- converting

def audio_args(fmt: str, streams: list[dict], kbps: int | None) -> list[str]:
    codecs = {s["codec"] for s in streams}
    mono = any(s["mono"] for s in streams)
    keeps = {"mp3": {"mp3"}, "m4a": {"aac"}, "opus": {"opus"}, "ogg": {"vorbis"}, "flac": {"flac"}}
    if (kbps is None or fmt == "flac") and codecs <= keeps.get(fmt, set()):
        return ["-c:a", "copy"]
    rate = kbps or 320
    if fmt == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", f"{rate}k"]
    if fmt == "m4a":
        return ["-c:a", "aac", "-b:a", f"{rate}k"]
    if fmt == "ogg":
        return ["-c:a", "libvorbis", "-q:a", {320: "9", 256: "8", 192: "6", 128: "4"}.get(rate, "6")]
    if fmt == "opus":
        return ["-c:a", "libopus", "-b:a", f"{min(rate, 192 if mono else 320)}k"]
    return ["-c:a", {"wav": "pcm_s16le", "aiff": "pcm_s16be", "flac": "flac"}[fmt]]


def video_sound_args(fmt: str, streams: list[dict]) -> list[str]:
    if not streams:
        return ["-an"]
    codecs = {s["codec"] for s in streams}
    if fmt == "webm":
        return ["-c:a", "copy"] if codecs <= {"opus", "vorbis"} else ["-c:a", "libopus", "-b:a", "160k"]
    if codecs <= {"aac", "mp3"} or (fmt == "mkv" and codecs <= {"opus", "vorbis", "flac", "ac3"}):
        return ["-c:a", "copy"]
    return ["-c:a", "aac", "-b:a", "256k"]


def encode_video_args(fmt: str) -> list[str]:
    if fmt == "webm":
        return ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-deadline", "realtime",
                "-cpu-used", "5", "-row-mt", "1", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]


# The computer's own video chip, which is many times faster on pictures above 1080p. What to ask of each kind:
CHIPS = {
    "darwin": [["h264_videotoolbox", "-q:v", "65"]],
    "win32": [["h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-spatial-aq", "1"], ["h264_nvenc", "-rc", "vbr", "-cq", "19", "-b:v", "0"], ["h264_qsv", "-global_quality", "21"],
              ["h264_amf", "-rc", "cqp", "-qp_i", "20", "-qp_p", "22", "-qp_b", "22"]],
}.get(sys.platform, [])


@cache
def video_chip() -> list[str]:
    """How to use this computer's video chip, or nothing if it has none that works. Tried out once, on a tiny clip."""
    for name, *how in CHIPS:
        args = ["-c:v", name, *how, "-pix_fmt", "nv12"]
        try:
            subprocess.run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=2560x1440:r=30:d=0.2", *args, "-f", "null", "-"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True, **NO_WINDOW)
            return args
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def video_args(fmt: str, video: dict, max_height: int | None, chip: list[str] | None = None, as_is: bool = False) -> list[str]:
    if as_is and fmt == "mp4" and video["codec"] in {"h264", "hevc", "vp9", "av1"}:      # for the editor, which reads them all: nothing is lost, and there's no wait
        return ["-c:v", "copy", *(["-tag:v", "hvc1"] if video["codec"] == "hevc" else [])]
    short_side = min(video["size"])
    too_big = bool(max_height and short_side > max_height)
    codec, apple = video["codec"], fmt in {"mp4", "mov"}
    if apple:
        can_copy = codec == "hevc" or (codec == "h264" and video["yuv420p"])
    else:
        can_copy = codec in {"vp8", "vp9", "av1"} or (fmt == "mkv" and codec in {"h264", "hevc"})
    if can_copy and not too_big:
        return ["-c:v", "copy", *(["-tag:v", "hvc1"] if codec == "hevc" and apple else [])]
    # H.264 needs even sides. The limit applies to the short side, so upright videos work too.
    if too_big:
        scale = f"scale=w='if(gte(iw,ih),-2,{max_height})':h='if(gte(iw,ih),{max_height},-2)'"
    else:
        scale = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    return ["-vf", scale, *(chip or encode_video_args(fmt))]


def is_heavy(fmt: str, video: dict, max_height: int | None) -> bool:
    """Whether the picture has to be made anew, which the video chip does many times faster."""
    return fmt != "webm" and "copy" not in video_args(fmt, video, max_height)


def extract_cover(source: Path, media: Media, folder: Path, cancel: threading.Event) -> Path | None:
    if not media.cover:
        return None
    target = folder / "embedded-cover.jpg"
    try:
        run_ffmpeg(["-i", str(source), "-map", f"0:{media.cover['index']}", "-frames:v", "1",
                    "-update", "1", "-q:v", "2", str(target)], None, None, "", cancel)
    except ConvertError:
        return None
    return target if target.is_file() else None


def convert(source: Path, target: Path, settings: Settings, progress: Progress,
            cancel: threading.Event, cover: Path | None = None, tags: dict | None = None,
            sound_file: Path | None = None) -> None:
    """`sound_file` has the sound, where a site keeps picture and sound apart. They're joined here, in the same go."""
    media = probe(source)
    if sound_file:
        media.audio = probe(sound_file).audio
    fmt, label = settings.fmt, f"Converting to {settings.fmt.upper()}"
    if not media.audio and not media.video:
        raise ConvertError("There's no sound or video in this file.")
    if not media.audio and (media.duration or 0) < 0.1:
        raise ConvertError("This looks like a picture, not a sound or video file.")
    if not media.audio and not settings.is_video:
        raise ConvertError("This video has no sound to save.")

    meta = [part for key, value in (tags or {}).items() if value for part in ("-metadata", f"{key}={value}")]
    cover = (cover or extract_cover(source, media, target.parent, cancel)) if settings.uses_cover(bool(media.video)) else None

    if not settings.is_video:
        args = ["-i", str(source), *(["-i", str(cover)] if cover else []), "-map", f"0:{media.audio[0]['index']}"]
        if cover:
            args += ["-map", "1:v:0", "-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj420p",
                     "-disposition:v:0", "attached_pic"]
        args += audio_args(fmt, media.audio[:1], settings.audio_kbps)
        args += {"mp3": ["-id3v2_version", "3"], "aiff": ["-write_id3v2", "1"]}.get(fmt, [])
        run_ffmpeg([*args, *meta, str(target)], media.duration, progress, label, cancel)
        return

    finish = ["-movflags", "+faststart"] if fmt in {"mp4", "mov"} else []
    if media.video:
        inputs = [part for file in (source, sound_file) if file for part in ("-i", str(file))]
        sound = [part for s in media.audio for part in ("-map", f"{1 if sound_file else 0}:{s['index']}")]

        quick = settings.as_is and "copy" in video_args(fmt, media.video, settings.max_height, None, True)
        said = "Finishing" if quick else label

        def encode(chip: list[str] | None = None) -> None:
            run_ffmpeg([*inputs, "-map", f"0:{media.video['index']}", *sound,
                        *video_args(fmt, media.video, settings.max_height, chip, settings.as_is),
                        *(["-c:a", "copy"] if quick and {a["codec"] for a in media.audio} <= {"aac", "mp3", "opus"} else video_sound_args(fmt, media.audio)), *finish, *meta, str(target)],
                       media.duration, progress, said, cancel)

        if not quick and is_heavy(fmt, media.video, settings.max_height) and (chip := video_chip()):
            try:
                return encode(chip)
            except ConvertError:
                pass   # chips have limits, on size for one: do it the usual way
        encode()
        return

    # Sound going into a video format: it needs something to look at.
    height = min(settings.max_height or 1080, 1080)
    width = {1080: 1920, 720: 1280, 480: 854}[height]
    sound_index = media.audio[0]["index"]
    chosen = {"cover": cover, "wave": None}.get(settings.picture, Path(settings.picture))
    length = ["-t", f"{media.duration:.3f}"] if media.duration else ["-shortest"]
    if chosen:
        if not chosen.is_file():
            raise ConvertError("The picture you chose isn't there any more. Pick another one.")
        still = ["-tune", "stillimage"] if fmt != "webm" else []
        args = ["-framerate", "10", "-i", str(chosen), "-i", str(source),
                "-map", "0:v:0", "-map", f"1:{sound_index}",
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                       f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
                       "loop=loop=-1:size=1",   # drawn once, then repeated
                *encode_video_args(fmt), *still]
    else:
        args = ["-i", str(source), "-filter_complex",
                f"[0:{sound_index}]aformat=channel_layouts=mono,showwaves=s={width}x{height}:mode=cline:"
                f"rate=25:colors=0xFFFFFF,format=yuv420p[v]",
                "-map", "[v]", "-map", f"0:{sound_index}", *encode_video_args(fmt)]
    run_ffmpeg([*args, *video_sound_args(fmt, media.audio[:1]), *length, *finish, *meta, str(target)],
               media.duration, progress, label, cancel)


# ---------------------------------------------------------------- file names

def safe_name(title: str) -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", title)
    name = re.sub(r"\s+", " ", name).strip(" .")
    while len(name.encode("utf-8")) > 180:
        name = name[:-1]
    name = name.rstrip(" .") or "Untitled"
    return f"_{name}" if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name) else name


_saving = threading.Lock()


def save(made: Path, folder: Path, title: str) -> Path:
    """Move a finished file into place without ever replacing an existing one."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        base, number = safe_name(title), 1
        target = folder / f"{base}{made.suffix}"
        with _saving:   # several finish at once: each claims its name before moving in
            while target.exists():
                number += 1
                target = folder / f"{base} ({number}){made.suffix}"
            target.touch()
        try:
            try:
                os.replace(made, target)
            except OSError:   # another drive. (Not tried first: on Windows it copies when the name is taken, as it is here.)
                shutil.move(made, target)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    except OSError as error:
        raise ConvertError(f"Couldn't save to {folder}. {error.strerror or error}") from error
    return target


# ---------------------------------------------------------------- links

class _Log:
    def debug(self, message): pass
    info = warning = error = debug


# What the downloader's message contains, and what to say instead. The first that fits is used.
PLAINLY = [
    (["drm"], "This one is copy-protected (DRM), so it can't be downloaded."),
    (["not a bot"], "YouTube wants a sign-in check for this connection. Wait a while, then try again."),
    (["rate-limit", "rate limit", "http error 429", "empty media response"],
     "The site is limiting downloads right now, or wants a sign-in. Wait a while, then try again."),
    (["no video formats", "there is no video", "no media found"], "There's no video or sound in this post."),
    (["logged-in", "logged in", "login", "authentication", "registered users"],
     "This one needs a sign-in, so it can't be downloaded."),
    (["private", "sign in", "log in"], "This one is private or needs a sign-in, so it can't be downloaded."),
    (["unsupported url", "is not a valid url"],
     "There's nothing to download at this link. Check that it opens a video or track."),
    (["http error 404", "http error 410"], "There's nothing at this link any more. Check the address."),
    (["unable to connect", "failed to resolve", "resolve host", "getaddrinfo", "name or service", "nodename nor servname",
      "timed out", "connection refused", "network is unreachable"],
     "Couldn't reach the site. Check your internet connection and the link."),
]
SITE_CHANGED = ["http error 403", "unable to extract", "nsig", "signature", "requested format is not available", "player response"]


def friendly(error: Exception) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    text = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]+:\s+)?", "", text).strip()
    low = text.lower()
    for signs, plainly in PLAINLY:
        if any(s in low for s in signs):
            return plainly
    text = re.split(r"(?<=[.;])\s|\n|; please report|\s\(caused by", text)[0].strip()
    if any(s in low for s in SITE_CHANGED):
        text += " The site may have changed: try Help > Check for updates."
    return text or "The download failed."


AT_ONCE = 3          # downloads running side by side
CONNECTIONS = 8      # connections each one may use
PIECE = 4 << 20      # how much each connection asks for at a time

_slots = threading.BoundedSemaphore(AT_ONCE)


@contextmanager
def _slot(cancel: threading.Event):
    while not _slots.acquire(timeout=0.1):
        if cancel.is_set():
            raise Cancelled
    try:
        if cancel.is_set():
            raise Cancelled
        yield
    finally:
        _slots.release()


def _in_pieces(downloader, filename: str, info: dict) -> bool:
    """Fetch one plain file over several connections. False means the site won't, so do it the usual way."""
    from yt_dlp.networking import Request

    size = info.get("filesize")
    headers = {**(info.get("http_headers") or {}), "Accept-Encoding": "identity"}
    if (size and size < 2 * PIECE) or info.get("request_data") or any(h.lower() == "range" for h in headers) \
            or downloader._get_impersonate_target(info) is not None:
        return False
    piece = min(PIECE, (info.get("downloader_options") or {}).get("http_chunk_size") or PIECE)

    def ask(start: int):
        reply = downloader.ydl.urlopen(Request(info["url"], headers={
            **headers, "Range": f"bytes={start}-{start + piece - 1}"}))
        found = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", reply.headers.get("Content-Range") or "")
        if reply.status != 206 or not found or int(found[1]) != start:
            reply.close()
            return None, 0, None
        return reply, int(found[3]), reply.headers.get("ETag")

    first, total, tag = ask(0)
    if first is None:
        return False
    if total < 2 * piece:
        first.close()
        return False

    part = Path(downloader.temp_name(filename))
    with open(part, "wb") as file:
        file.truncate(total)
    starts, lock, stop = iter(range(0, total, piece)), threading.Lock(), threading.Event()
    got, problems = [0], []

    def fetch(start: int, reply) -> None:
        length = min(piece, total - start)
        for attempt in range(4):
            count = 0
            try:
                if reply is None:
                    reply, size_now, tag_now = ask(start)
                    if reply is None or size_now != total or tag_now != tag:
                        raise OSError("the file changed, or the site stopped sending pieces")
                with reply, open(part, "r+b") as file:
                    file.seek(start)
                    while count < length and not stop.is_set():
                        block = reply.read(min(1 << 18, length - count))
                        if not block:
                            raise OSError("cut short")
                        file.write(block)
                        count += len(block)
                        with lock:
                            got[0] += len(block)
                return
            except Exception:
                with lock:
                    got[0] -= count
                reply = None
                if attempt == 3 or stop.wait(0.5 * 2 ** attempt):
                    raise

    def worker(start: int | None, reply) -> None:
        try:
            while start is not None and not stop.is_set():
                fetch(start, reply)
                reply = None
                with lock:
                    start = next(starts, None)
        except Exception as error:
            problems.append(error)
            stop.set()

    begun = time.time()

    def report(status: str) -> None:
        downloader._hook_progress({"status": status, "filename": filename, "tmpfilename": str(part),
                                   "downloaded_bytes": got[0], "total_bytes": total,
                                   "elapsed": time.time() - begun}, info)

    threads = [threading.Thread(target=worker, args=(start, None if start else first), daemon=True)
               for start in islice(starts, CONNECTIONS)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            while thread.is_alive():
                thread.join(0.1)
                report("downloading")   # raises when you press Stop
        if problems or got[0] != total:
            raise problems[0] if problems else OSError("cut short")
    except BaseException:
        stop.set()
        for thread in threads:
            thread.join(5)
        part.unlink(missing_ok=True)    # or the usual way would take it for a finished file
        raise
    downloader.try_rename(str(part), filename)
    report("finished")
    return True


def _speed_up() -> None:
    """Teach yt-dlp's plain-file downloader to use _in_pieces first."""
    from yt_dlp.downloader.http import HttpFD
    from yt_dlp.utils import DownloadCancelled

    if hasattr(HttpFD, "usual_way"):
        return
    HttpFD.usual_way = HttpFD.real_download

    def real_download(self, filename, info):
        if type(self) is HttpFD:   # (not the kind that fetches a stream's own small pieces)
            try:
                if _in_pieces(self, filename, info):
                    return True
            except DownloadCancelled:
                raise
            except Exception:
                pass
        return self.usual_way(filename, info)
    HttpFD.real_download = real_download


def link_options() -> dict:
    return {
        "noplaylist": True, "extract_flat": "in_playlist", "format": "bv*+ba/b/ba/bv*",
        "logger": _Log(), "quiet": True, "noprogress": True, "color": "never",
        "retries": 5, "fragment_retries": 5, "socket_timeout": 20,
        "ffmpeg_location": tool("ffmpeg"), "js_runtimes": {"deno": {"path": tool("deno")}},
        # YouTube's files as a list of pieces, which can then be fetched side by side.
        "extractor_args": {"youtube": {"formats": ["dashy"]}},
    }


def download_options(folder: Path, settings: Settings, hook) -> dict:
    options = link_options() | {
        "outtmpl": str(folder / "download.%(format_id)s.%(ext)s"), "progress_hooks": [hook],
        "concurrent_fragment_downloads": CONNECTIONS, "fixup": "never",   # convert() rewrites the file anyway
    }
    if settings.is_video:
        # Biggest picture allowed, then the codec that needs no re-encoding.
        size = f"res:{settings.max_height}" if settings.max_height else "res"
        codecs = ["vcodec:vp9", "acodec:opus"] if settings.fmt == "webm" else ["vcodec:h264", "acodec:aac"]
        return options | {"format_sort": [size, "fps", *codecs]}
    # For sound, the kind that can be kept exactly as it is, where there is one.
    keep = {"m4a": ["acodec:aac"], "opus": ["acodec:opus"]}.get(settings.fmt)
    return options | {"format": "ba/b"} | ({"format_sort": keep} if keep and not settings.audio_kbps else {})


def name_from(caption: str) -> str:
    """The start of a caption, to name a post by. Nothing if there are no words in it."""
    for line in caption.splitlines():
        line = re.sub(r"(?:(?:^|\s+)[#@][\w.]+)+\s*$", "", " ".join(line.split()))   # hashtags at the end
        if re.search(r"\w\w", line):
            return line if len(line) <= 70 else line[:71].rsplit(" ", 1)[0][:70].rstrip(" ,.;:-")
    return ""


def better_names(info: dict) -> None:
    """Instagram calls everything "Video by someone", which makes posts hard to tell apart."""
    if str(info.get("extractor_key") or "").startswith("Instagram"):
        for post in [info, *(info.get("entries") or [])]:
            if re.fullmatch(r"(Video|Post) by \S+", post.get("title") or ""):
                post["title"] = name_from(post.get("description") or "") or post["title"]


def warm_up() -> None:
    """Loads the slow parts ahead of the first link."""
    yt_dlp().YoutubeDL(link_options())


def read_link(url: str) -> dict:
    """What's at a link: its title, length and formats, or a playlist's entries. Downloads nothing."""
    downloader = yt_dlp()
    from yt_dlp.utils import YoutubeDLError

    try:
        with downloader.YoutubeDL(link_options()) as ydl:
            info = ydl.extract_info(url, download=False)
    except YoutubeDLError as error:
        raise ConvertError(friendly(error)) from error
    if info and info.get("_type") in {"playlist", "multi_video"}:
        info["_type"] = "playlist"
        info["entries"] = [e for e in info.get("entries") or [] if e]
        if not info["entries"]:
            raise ConvertError("This playlist is empty.")
    elif not info:
        raise ConvertError("There's nothing to download at this link.")
    elif info.get("is_live") or info.get("live_status") == "is_upcoming":
        raise ConvertError("This is a live stream. Try again once it has ended and can be replayed.")
    better_names(info)
    return info


def is_sound_only(info: dict) -> bool:
    formats = info.get("formats") or []
    return bool(formats) and all(f.get("vcodec") == "none" for f in formats)


def download_one(info: dict, settings: Settings, progress: Progress, cancel: threading.Event) -> Path:
    """Download one video or track that has been read already, convert it, and save it."""
    downloader = yt_dlp()
    from yt_dlp.utils import DownloadCancelled, YoutubeDLError

    _speed_up()
    title, formats = info.get("title") or "Untitled", info.get("formats") or []
    if not settings.is_video and formats and all(f.get("acodec") == "none" for f in formats):
        raise ConvertError("This video has no sound to save.")
    with tempfile.TemporaryDirectory(prefix="media-converter-", ignore_cleanup_errors=True) as tmp:
        folder, seen, sizes, shares, furthest = Path(tmp), [], [0], [1.0], 0.0
        pace, before, latest = Pace(), 0, 0      # bytes from the files before this one, and of this one

        def hook(d):
            nonlocal furthest, before, latest
            if cancel.is_set():
                raise DownloadCancelled
            if d["status"] != "downloading":
                return
            if d["filename"] not in seen:
                seen.append(d["filename"])
                before, latest = before + latest, 0
            at = min(len(seen), len(shares)) - 1
            latest, total = d.get("downloaded_bytes") or 0, d.get("total_bytes") or d.get("total_bytes_estimate")
            rest = sizes[at + 1:]
            going = pace(before + latest, before + total + sum(rest) if total and all(rest) else None)
            if total:   # streams that arrive in pieces revise their size as they go; never step back
                furthest = max(furthest, 0.85 * min(sum(shares[:at]) + min(latest / total, 1) * shares[at], 1))
            progress(furthest or None, "Downloading", *going)

        def choose(context: dict) -> list[dict]:
            """What to download: one file, or the picture and the sound where they're kept apart."""
            nonlocal sizes, shares
            if not (chosen := next(iter(usual(context)), None)):
                return []
            if "preview" in str(chosen.get("format_id")):
                raise ConvertError("The site only offers a short preview of this track, so it was skipped.")
            parts = chosen.get("requested_formats") or [chosen]
            sizes = [p.get("filesize") or p.get("filesize_approx") or 0 for p in parts]
            shares = [x / sum(sizes) for x in sizes] if all(sizes) else [1 / len(parts)] * len(parts)
            # The cover is only fetched when it will be used.
            ydl.params["writethumbnail"] = settings.uses_cover(any(p.get("vcodec") != "none" for p in parts))
            return parts

        progress(None, "Downloading")
        try:
            options = download_options(folder, settings, hook)
            if info.get("stretched_ratio") not in {None, 1}:
                options["fixup"] = "detect_or_warn"
            # The link has been read, so the parts that read sites needn't be loaded again: that's most of the start.
            with downloader.YoutubeDL(options | {"format": choose}, auto_init=False) as ydl:
                usual = ydl.build_format_selector(options["format"])
                done = ydl.process_ie_result(ydl.sanitize_info(info, True), download=True)
        except DownloadCancelled as error:
            raise Cancelled from error
        except YoutubeDLError as error:
            if cancel.is_set():
                raise Cancelled from error
            raise SiteError(friendly(error)) from error
        if cancel.is_set():
            raise Cancelled

        files = [Path(d["filepath"]) for d in done.get("requested_downloads") or [] if d.get("filepath")]
        if len(files) != len(shares) or not all(f.is_file() for f in files):
            raise SiteError("The download didn't finish. Try again.")
        cover = next((p for p in folder.iterdir()
                      if p not in files and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}), None)
        made = folder / "out" / f"result.{settings.fmt}"
        made.parent.mkdir()
        tags = {"title": info.get("track") or title,
                "artist": info.get("artist") or info.get("uploader") or info.get("channel"),
                "album": info.get("album")}
        convert(files[0], made, settings,
                lambda f, text, *going: progress(None if f is None else 0.85 + 0.15 * f, text, *going),
                cancel, cover, tags, files[1] if len(files) > 1 else None)
        return save(made, settings.folder, title)


def process_link(url: str, settings: Settings, progress: Progress, cancel: threading.Event,
                 on_title: Callable[[str], None], known: dict | None = None, had: dict | None = None) -> Result:
    """Everything at a link, saved. `known` is what read_link said about it earlier, to save asking again.
    `had` remembers which of a playlist's items are saved: given again, only the others are fetched."""
    had = {} if had is None else had

    def handle(link: str, info: dict | None, tell: Progress, inside: frozenset, top: bool = False) -> Result:
        with _slot(cancel):
            fresh = info is None
            if fresh:
                tell(None, "Reading the link")
                info = read_link(link)
            if top:
                on_title(info.get("title") or link)
            if info.get("_type") != "playlist":
                try:
                    return Result([download_one(info, settings, tell, cancel)])
                except SiteError:
                    if fresh or not link:
                        raise
                tell(None, "Reading the link")   # addresses read a while ago can run out: ask once more
                return Result([download_one(read_link(link), settings, tell, cancel)])
        if link and link in inside:
            raise ConvertError("This playlist only leads back to itself.")
        return several(link, info["entries"], tell, inside | {link})

    def is_link(entry: dict) -> bool:
        """A post with several videos hands them over complete instead. Opening its link again would only find the same post."""
        return entry.get("_type") in {"url", "url_transparent"}

    def address(entry: dict) -> str:
        return is_link(entry) and (entry.get("url") or entry.get("webpage_url")) or ""

    def several(parent: str, entries: list[dict], tell: Progress, inside: frozenset) -> Result:
        keys, times = [], Counter()      # an item can be in a playlist twice
        for place, entry in enumerate(entries):
            key = (parent, address(entry) or entry.get("id") or place)
            times[key] += 1
            keys.append((*key, times[key]))
        ready = [had[k] if k in had and all(p.is_file() for p in had[k]) else None for k in keys]
        lock, shares, speeds, pace = threading.Lock(), [float(r is not None) for r in ready], [0.0] * len(entries), Pace(120)
        finished = int(sum(shares))

        def one(place: int, entry: dict) -> Result:
            if ready[place] is not None:
                return Result(list(ready[place]))

            def share(fraction, _text, speed=None, _left=None, final=False):
                nonlocal finished
                with lock:
                    shares[place] = 1.0 if final else max(shares[place], fraction or 0)
                    speeds[place] = speed or 0
                    finished += final
                    tell(sum(shares) / len(shares), f"{finished} of {len(entries)} done",
                         sum(speeds) or None, pace(sum(shares), len(shares))[1])

            link = address(entry)
            try:
                result = handle(link, None if is_link(entry) else entry, share, inside)
                if not result.failed:
                    had[keys[place]] = result.saved
                return result
            except Cancelled:
                raise
            except Exception as error:
                why = error if isinstance(error, ConvertError) else f"{type(error).__name__}: {error}"
                return Result(failed=[f"{entry.get('title') or link}: {why}"])
            finally:
                if not cancel.is_set():
                    share(1, "", final=True)

        tell(sum(shares) / len(shares) or None, f"{finished} of {len(entries)} done")
        with ThreadPoolExecutor(AT_ONCE) as pool:
            results = list(pool.map(one, range(len(entries)), entries))
        return Result([p for r in results for p in r.saved], [f for r in results for f in r.failed])

    result = handle(url, known, progress, frozenset(), top=True)
    if not result.saved and result.failed:
        raise ConvertError(result.failed[0])
    return result


def process_file(path: Path, settings: Settings, progress: Progress, cancel: threading.Event) -> Result:
    if not path.is_file():
        raise ConvertError("This file has been moved or deleted.")
    with tempfile.TemporaryDirectory(prefix="media-converter-", ignore_cleanup_errors=True) as tmp:
        made = Path(tmp) / f"result.{settings.fmt}"
        convert(path.resolve(), made, settings, progress, cancel)
        return Result([save(made, settings.folder, path.stem)])


# ---------------------------------------------------------------- self-test

def self_test() -> list[str]:
    """Used by the build scripts to prove that the finished app works on this computer."""
    report, cancel, quiet = [], threading.Event(), (lambda *a: None)
    with tempfile.TemporaryDirectory(prefix="media-converter-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        tone = folder / "tone.wav"
        run_ffmpeg(["-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(tone)], 2, None, "", cancel)
        for fmt in AUDIO + VIDEO:
            made = process_file(tone, Settings(fmt=fmt, folder=folder / "out", max_height=480), quiet, cancel).saved[0]
            media = probe(made)
            if not media.audio or not 1.8 < (media.duration or 0) < 2.4:
                raise RuntimeError(f"{fmt} came out wrong: {media}")
        report.append(f"OK  conversion: {', '.join(AUDIO + VIDEO)}")
        report.append(f"OK  big pictures: {video_chip()[1] if video_chip() else 'no video chip to use, so the usual way'}")
    done = subprocess.run([tool("deno"), "eval", "console.log(6*7)"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, **NO_WINDOW)
    if done.stdout.strip() != "42":
        raise RuntimeError(f"deno failed: {done.stderr or done.stdout}")
    report.append("OK  JavaScript helper for YouTube")
    downloader = yt_dlp()
    import yt_dlp_ejs
    import yt_dlp_ejs.yt.solver as solver
    if not solver.core() or not solver.lib():
        raise RuntimeError("the YouTube solver scripts are missing")
    with downloader.YoutubeDL({"logger": _Log(), "js_runtimes": {"deno": {"path": tool("deno")}}}) as ydl:
        if not {"Youtube", "Soundcloud"} <= set(ydl._ies):
            raise RuntimeError("YouTube or SoundCloud support is missing")
        from yt_dlp.networking.impersonate import ImpersonateTarget
        if not ydl._impersonate_target_available(ImpersonateTarget()):
            raise RuntimeError("the browser look-alike that Vimeo and others need is missing")
    report.append("OK  browser look-alike for Vimeo, TikTok, Instagram and others")
    report.append(f"OK  downloader {downloader.version.__version__} (solver {yt_dlp_ejs.version})")
    return report
