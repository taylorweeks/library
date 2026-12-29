"""Reading, measuring and making sound and video with ffmpeg. Nothing in this file knows about the window."""
from __future__ import annotations

import hashlib
import math
import re
import subprocess
import sys
import tempfile
import threading
from array import array
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from operator import mul
from pathlib import Path

from shell import Problem, kind, read_json, shared, write_json
from updater import NO_WINDOW, WINDOWS

EXE = ".exe" if WINDOWS else ""


class Cancelled(Exception):
    pass


@cache
def tool() -> str:
    """Path to ffmpeg: the copy inside the built app, or the installed one."""
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "bin" / f"ffmpeg{EXE}"
    if getattr(sys, "frozen", False) and bundled.is_file():
        return str(bundled)
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@cache
def newer() -> bool:
    """Whether it's ffmpeg 7 or later, which reads a list of filters from a file in another way."""
    said = subprocess.run([tool(), "-version"], capture_output=True, **NO_WINDOW).stdout.decode("utf-8", "replace")
    found = re.search(r"version n?(\d+)\.", said)
    return not found or int(found[1]) >= 7      # (one without a number is built from the latest)


# ---------------------------------------------------------------- running it

def run(args: list[str], duration: float | None = None, progress: Callable[[float], None] | None = None,
        cancel: threading.Event | None = None) -> None:
    command = [tool(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *args]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, **NO_WINDOW)
        try:
            for raw in process.stdout:
                if cancel and cancel.is_set():
                    raise Cancelled
                key, _, value = raw.decode("ascii", "replace").strip().partition("=")
                if key == "out_time_us" and progress and duration and value.lstrip("-").isdigit():
                    progress(min(max(0, int(value)) / 1e6 / duration, 1.0))
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            errors.seek(0)
            lines = errors.read().decode("utf-8", "replace").strip().splitlines()
            raise Problem("Couldn't work with this file. " + (lines[-1] if lines else ""))


def output(args: list[str]) -> bytes:
    """What ffmpeg writes to its output, for small results."""
    done = subprocess.run([tool(), "-hide_banner", "-nostdin", "-loglevel", "error", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, **NO_WINDOW)
    if done.returncode:
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Problem("Couldn't read this file. " + (lines[-1] if lines else ""))
    return done.stdout


# ---------------------------------------------------------------- what's in a file

@dataclass
class Media:
    duration: float = 0
    width: int = 0
    height: int = 0
    fps: float = 0
    video: bool = False
    audio: bool = False
    codec: str = ""
    sound_codec: str = ""
    cover: bool = False
    tags: dict = field(default_factory=dict)


def probe(path: Path | str) -> Media:
    """Read from ffmpeg's own summary, so ffprobe isn't needed."""
    done = subprocess.run([tool(), "-hide_banner", "-i", str(path)], stdin=subprocess.DEVNULL, capture_output=True, **NO_WINDOW)
    text = done.stderr.decode("utf-8", "replace")
    media = Media()
    if m := re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", text):
        media.duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for m in re.finditer(r"^\s*Stream #0:\d+[^\n]*?: (Video|Audio): (\w+)([^\n]*)((?:\n(?!\s*Stream)[^\n]*)*)", text, re.M):
        if m[1] == "Audio":
            media.audio, media.sound_codec = True, media.sound_codec or m[2]
        elif "attached pic" in m[3]:
            media.cover = True
        elif not media.video:
            size, rate = re.search(r"\b(\d{1,5})x(\d{1,5})\b", m[3]), re.search(r"([\d.]+)(k?) (?:fps|tbr)", m[3])
            media.video, media.codec = True, m[2]
            if size:
                media.width, media.height = int(size[1]), int(size[2])
            if ratio := re.search(r"SAR (\d+):(\d+)", m[3]):
                if int(ratio[1]) and int(ratio[2]):
                    media.width = round(media.width * int(ratio[1]) / int(ratio[2]))
            if turn := re.search(r"rotation of (-?[\d.]+)", m[4]):
                if round(abs(float(turn[1]))) % 180 == 90:
                    media.width, media.height = media.height, media.width
            media.fps = float(rate[1]) * (1000 if rate[2] else 1) if rate else 30
    return media


def cache_file(path: Path, what: str, ending: str) -> Path:
    """Where something worked out about a file is kept. Another name when the file changes."""
    about = path.stat()
    name = hashlib.sha1(f"{path}|{about.st_mtime_ns}|{about.st_size}|{what}".encode()).hexdigest()
    folder = shared() / "cache"
    folder.mkdir(exist_ok=True)
    return folder / f"{name}.{ending}"


_making: dict[str, threading.Lock] = {}
_few = threading.BoundedSemaphore(3)     # how many small jobs run side by side


def cached(path: Path, what: str, ending: str, make: Callable[[Path], None]) -> Path:
    target = cache_file(path, what, ending)
    with _making.setdefault(str(target), threading.Lock()):
        if not target.exists():
            fresh = target.with_name(f"new-{target.name}")
            try:
                with _few:
                    make(fresh)
                fresh.replace(target)
            finally:
                fresh.unlink(missing_ok=True)
    return target


def thumbnail(path: Path, width: int = 320) -> Path:
    """A small picture of it: a moment from a video, a song's cover, or the picture itself."""
    def make(target: Path) -> None:
        out = ["-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-c:v", "png", "-update", "1", str(target)]
        media = probe(path)
        if kind(path) == "video" and media.duration > 1:
            run(["-ss", f"{min(media.duration * 0.25, 20):.2f}", "-i", str(path), *out])
        if not target.exists() or not target.stat().st_size:
            run(["-i", str(path), "-map", "0:v:0", *out])
        if not target.exists():
            raise Problem("There's no picture in this file.")
    return cached(path, f"thumb {width}", "png", make)


STRIP = 60          # pictures in a strip


def strip(path: Path, duration: float) -> Path:
    """A row of small pictures from all through a video, to draw on the timeline."""
    def make(target: Path) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            step = max(duration, 0.1) / STRIP
            quick = ["-skip_frame", "nokey"] if duration > 120 else []
            run([*quick, "-i", str(path), "-an", "-vf",
                 f"fps=1/{step:.5f}:start_time=0,scale=96:54:force_original_aspect_ratio=increase,crop=96:54,"
                 f"tile={STRIP}x1", "-frames:v", "1", "-q:v", "5", "-update", "1", str(Path(tmp, "strip.jpg"))])
            Path(tmp, "strip.jpg").replace(target) if target.drive == Path(tmp).drive else target.write_bytes(Path(tmp, "strip.jpg").read_bytes())
    return cached(path, "strip", "jpg", make)


# ---------------------------------------------------------------- listening

RATE = 11025
PER_SECOND = 100


def _samples(path: Path, extra: str = "") -> array:
    raw = output(["-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), *(["-af", extra] if extra else []), "-f", "s16le", "-"])
    samples = array("h")
    samples.frombytes(raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def _loudness(samples: array) -> list[int]:
    """The loudest moment of each hundredth of a second."""
    count = len(samples) * PER_SECOND // RATE
    edges = [i * RATE // PER_SECOND for i in range(count + 1)]
    return [max(max(part), -min(part)) for a, b in zip(edges, edges[1:]) if (part := samples[a:b])]


def peaks(path: Path) -> list[int]:
    """The shape of the sound, 100 numbers a second from 0 to 255."""
    def make(target: Path) -> None:
        write_json(target, [min(255, p >> 7) for p in _loudness(_samples(path))])
    return read_json(cached(path, "peaks", "json", make), [])


def beats(path: Path) -> list[float]:
    """When the beats fall, in seconds."""
    def make(target: Path) -> None:
        low, full = _loudness(_samples(path, "lowpass=f=150")), _loudness(_samples(path))
        write_json(target, find_beats(low, full))
    return read_json(cached(path, "beats 2", "json", make), [])


def find_beats(*shapes: list[int]) -> list[float]:
    """Dynamic programming, after Ellis (2007): the row of moments that are both loud beginnings and evenly spaced."""
    count = min(map(len, shapes))
    if count < 4 * PER_SECOND:
        return []
    onset = [0.0] * count
    for shape in shapes:
        rise = [max(0, shape[i] - max(shape[max(0, i - 3):i] or [0])) for i in range(count)]
        top = sum(rise) / count or 1
        onset = [o + r / top for o, r in zip(onset, rise)]
    around = PER_SECOND // 2          # how much each moment stands out from what's near it
    total, sums = 0.0, [0.0]
    for o in onset:
        total += o
        sums.append(total)
    onset = [max(0.0, o - (sums[min(count, i + around)] - sums[max(0, i - around)]) / (2 * around)) for i, o in enumerate(onset)]
    onset = [(onset[max(0, i - 1)] + 2 * onset[i] + onset[min(count - 1, i + 1)]) / 4 for i in range(count)]

    part = onset[:120 * PER_SECOND]   # enough to hear the tempo
    if not any(part):
        return []

    def fits(lag: int) -> float:
        return sum(map(mul, part, part[lag:])) / (len(part) - lag)
    best = max(range(30, 101), key=lambda lag: (fits(lag) + 0.5 * fits(2 * lag)) * math.exp(-0.5 * (math.log2(lag / 50) / 0.9) ** 2))

    score, back, tight = onset[:], [-1] * count, 60.0
    ways = [(gap, -tight * math.log(gap / best) ** 2) for gap in range(best // 2, 2 * best + 1)]
    spread = (sum(o * o for o in onset) / count) ** 0.5 or 1
    onset = [o / spread for o in onset]
    score = onset[:]
    for i in range(count):
        top, where = 0.0, -1
        for gap, cost in ways:
            if gap > i:
                break
            if (value := score[i - gap] + cost) > top:
                top, where = value, i - gap
        score[i], back[i] = onset[i] + top, where
    at = max(range(max(0, count - 2 * best), count), key=score.__getitem__)
    found = []
    while at >= 0:
        found.append(at)
        at = back[at]
    loud = sum(onset[i] for i in found) / len(found)
    found = [i for i in reversed(found)]
    while found and max(onset[max(0, found[0] - 3):found[0] + 4]) < loud * 0.15:       # not in the quiet before it starts
        found.pop(0)
    while found and max(onset[max(0, found[-1] - 3):found[-1] + 4]) < loud * 0.15:
        found.pop()
    return [round(i / PER_SECOND, 3) for i in found]


def silences(path: Path, at_least: float = 0.5, quieter: float = 0.035) -> list[list[float]]:
    """Where nothing is heard, as [from, to]."""
    shape, found, begun = peaks(path), [], None
    limit = max(4, quieter * sorted(shape)[int(len(shape) * 0.95)] if shape else 0)
    for i, loud in enumerate([*shape, 255]):
        if loud <= limit and i < len(shape):
            begun = i if begun is None else begun
        elif begun is not None:
            if i - begun >= at_least * PER_SECOND:
                found.append([begun / PER_SECOND, i / PER_SECOND])
            begun = None
    return found


# ---------------------------------------------------------------- making files

CHIPS = {   # the computer's own video chip, many times faster. What to ask of each kind:
    "darwin": [["h264_videotoolbox", "-q:v", "65"]],
    "win32": [["h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0"], ["h264_qsv", "-global_quality", "20"],
              ["h264_amf", "-rc", "cqp", "-qp_i", "19", "-qp_p", "21", "-qp_b", "21"]],
}.get(sys.platform, [])


@cache
def chip() -> list[str]:
    """How to use this computer's video chip, or nothing if it has none that works. Tried out once, on a tiny clip."""
    for name, *how in CHIPS:
        args = ["-c:v", name, *how, "-pix_fmt", "nv12"]
        try:
            subprocess.run([tool(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=0.2",
                            *args, "-f", "null", "-"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True, **NO_WINDOW)
            return args
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def video_args(good: bool = True) -> list[str]:
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18" if good else "28", "-pix_fmt", "yuv420p"]


def fit_size(source: Path, target: Path, limit: int, progress: Callable[[float, str], None], cancel: threading.Event) -> None:
    """Makes a video come out just under `limit` bytes, looking as good as that allows."""
    media = probe(source)
    if not media.video or media.duration < 0.05:
        raise Problem("This isn't a video, or it's damaged.")
    aim = limit * 0.965
    for attempt in range(4):
        total = aim * 8 / media.duration
        if total < 40_000:
            raise Problem(f"It's too long to fit in that size. Cut it to under {limit * 8 / 40_000 / 60:.0f} minutes, or allow more.")
        sound = min(160_000, max(24_000, total * 0.12)) if media.audio else 0
        picture = total - sound - 2_000
        # Fewer, better pixels: about this many bits for each one of each picture, or it turns to mush.
        fps = media.fps if picture > 2_500_000 else min(media.fps, 30)
        pixels = picture / max(fps, 1) / 0.055
        short = min(media.width, media.height)
        height = next((h for h in (2160, 1440, 1080, 720, 540, 480, 360, 240) if h <= short and h * h * media.width * media.height / short ** 2 <= pixels), min(short, 240))
        scale = (f"scale=w='if(gte(iw,ih),-2,{height})':h='if(gte(iw,ih),{height},-2)':flags=lanczos,"
                 if height < short else "scale=trunc(iw/2)*2:trunc(ih/2)*2,") + "setsar=1,format=yuv420p" + (f",fps={fps:.3f}" if fps < media.fps else "")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            both = ["-i", str(source), "-map", "0:v:0", "-vf", scale, "-c:v", "libx264", "-preset", "medium",
                    "-b:v", f"{picture:.0f}", "-maxrate", f"{picture * 2:.0f}", "-bufsize", f"{picture * 3:.0f}",
                    "-passlogfile", str(Path(tmp, "pass"))]
            run([*both, "-pass", "1", "-an", "-f", "null", "-"], media.duration, lambda f: progress(f * 0.4, "Measuring"), cancel)
            heard = ["-map", "0:a:0", "-c:a", "aac", "-b:a", f"{sound:.0f}", "-ac", "1" if sound < 48_000 else "2"] if sound else ["-an"]
            run([*both, "-pass", "2", *heard, "-movflags", "+faststart", "-map_metadata", "-1", str(target)], media.duration,
                lambda f: progress(0.4 + f * 0.6, "Shrinking"), cancel)
        size = target.stat().st_size
        if size <= limit:
            return
        aim *= limit / size * 0.96
    raise Problem("Couldn't get it that small. Try a shorter clip.")
