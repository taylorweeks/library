"""Reading, measuring and making sound and video with ffmpeg. Nothing in this file knows about the window."""
from __future__ import annotations

import hashlib
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
from array import array
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache
from operator import mul
from pathlib import Path

from shell import Problem, kind, read_json, shared, write_json
from updater import NO_WINDOW, WINDOWS, kept_tool, seldom

EXE = ".exe" if WINDOWS else ""


class Cancelled(Exception):
    pass


@cache
def tool() -> str:
    """Path to ffmpeg: the copy inside the built app, or the installed one."""
    if kept := kept_tool("ffmpeg"):
        return kept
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

_calm = threading.local()         # whether this is preparing something in the background: games and everything else come first then


@contextmanager
def calmly() -> Iterator[None]:
    before, _calm.on = getattr(_calm, "on", False), True
    try:
        yield
    finally:
        _calm.on = before


def run(args: list[str], duration: float | None = None, progress: Callable[[float], None] | None = None,
        cancel: threading.Event | None = None, frames: int = 0) -> None:
    """`frames`: how many pictures there will be. What's done is then counted in pictures, as the sound can be written long before them."""
    calm = getattr(_calm, "on", False)
    command = [*(["nice", "-n", "15"] if calm and not WINDOWS else []), tool(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *args]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                   **({"creationflags": NO_WINDOW["creationflags"] | (0x4000 if calm else 0)} if WINDOWS else {}))
        try:
            for raw in process.stdout:
                if cancel and cancel.is_set():
                    raise Cancelled
                key, _, value = raw.decode("ascii", "replace").strip().partition("=")
                if frames and key == "frame" and progress and value.strip().isdigit():
                    progress(min(int(value) / frames, 1.0))
                if not frames and key == "out_time_us" and progress and duration and value.lstrip("-").isdigit():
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

MATRIX = {"bt601": "smpte170m", "bt709": "bt709"}      # what ffmpeg calls them


@dataclass
class Media:
    duration: float = 0
    width: int = 0
    height: int = 0
    fps: float = 0
    video: bool = False
    audio: bool = False
    sounds: int = 0       # how many there are, side by side
    matrix: str = ""      # how its colors were turned into a video's: bt601 or bt709, where it says so
    codec: str = ""
    sound_codec: str = ""
    cover: bool = False
    hdr: bool = False                # brighter colors than an ordinary screen has
    tags: dict = field(default_factory=dict)

    @property
    def colors(self) -> str:
        """How its colors were turned into a video's. Where it doesn't say, it goes by the size, as players do."""
        return self.matrix or ("bt709" if self.height >= 720 else "bt601")


def probe(path: Path | str) -> Media:
    """Read from ffmpeg's own summary, so ffprobe isn't needed."""
    done = subprocess.run([tool(), "-hide_banner", "-i", str(path)], stdin=subprocess.DEVNULL, capture_output=True, **NO_WINDOW)
    text = done.stderr.decode("utf-8", "replace")
    media = Media()
    if m := re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", text):
        media.duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for m in re.finditer(r"^\s*Stream #0:\d+[^\n]*?: (Video|Audio): (\w+)([^\n]*)((?:\n(?!\s*Stream)[^\n]*)*)", text, re.M):
        if m[1] == "Audio":
            media.audio, media.sound_codec, media.sounds = True, media.sound_codec or m[2], media.sounds + 1
        elif "attached pic" in m[3]:
            media.cover = True
        elif not media.video:
            size, rate = re.search(r"\b(\d{1,5})x(\d{1,5})\b", m[3]), re.search(r"([\d.]+)(k?) (?:fps|tbr)", m[3])
            media.video, media.codec = True, m[2]
            media.hdr = bool(re.search(r"smpte2084|arib-std-b67", m[3]))
            if colors := re.search(r"\((?:tv, |pc, )?(bt709|smpte170m|bt470bg)\b", m[3]):
                media.matrix = "bt709" if colors[1] == "bt709" else "bt601"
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
                with _few, calmly():
                    make(fresh)
                fresh.replace(target)
            finally:
                fresh.unlink(missing_ok=True)
        elif target.stat().st_mtime < time.time() - 86400:
            os.utime(target)                 # it's still wanted: what isn't for a month goes (shell.sweep)
    return target


def length(path: Path) -> float:
    """How many seconds it lasts. Measured once, and remembered."""
    kept = cached(path, "length", "txt", lambda target: target.write_text(str(probe(path).duration), "ascii") and None)
    return float(kept.read_text("ascii"))


def thumbnail(path: Path, width: int = 320) -> Path:
    """A small picture of it: a moment from a video, a song's cover, or the picture itself."""
    def make(target: Path) -> None:
        nonlocal path
        if kind(path) == "picture":
            path = showable(path)
        out = ["-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-c:v", "png", "-update", "1", str(target)]
        media = probe(path)
        if kind(path) == "video" and media.duration > 1:
            run(["-ss", f"{min(media.duration * 0.25, 20):.2f}", "-i", str(path), *out])
        if not target.exists() or not target.stat().st_size:
            run(["-i", str(path), "-map", "0:v:0", *out])
        if not target.exists():
            raise Problem("There's no picture in this file.")
    return cached(path, f"thumb {width}", "png", make)


PICTURES = {"PNG": "png", "JPG": "jpg", "WEBP": "webp", "AVIF": "avif", "GIF": "gif", "BMP": "bmp", "TIFF": "tiff", "ICO": "ico", "PDF": "pdf"}
SHOWS = {"png", "apng", "svg", "jif", "jfi", "pjpeg", "pjp", "jpg", "jpeg", "jfif", "jpe", "webp", "gif", "bmp", "avif", "ico"}      # what the window can show by itself


def _by_pillow(path: Path, target: Path) -> None:
    try:
        from PIL import Image, ImageOps
        try:
            seldom()
            import pillow_heif                   # how iPhones save photos
            pillow_heif.register_heif_opener()
        except (ImportError, OSError):
            pass
        with Image.open(path) as picture:
            picture = ImageOps.exif_transpose(picture)
            (picture if picture.mode in {"RGB", "RGBA", "L", "LA", "P"} else picture.convert("RGB")).save(target, "PNG", compress_level=1)
    except (ImportError, OSError, ValueError, SyntaxError) as error:
        raise Problem(f"{path.name} can't be opened. It may be damaged.") from error


def _by_ffmpeg(path: Path, target: Path) -> None:
    light = ["-vf", f"{TO_SDR},format=rgb24"] if path.suffix.lower() in {".exr", ".hdr"} and tone_maps() else []
    run(["-i", str(path), *light, "-frames:v", "1", "-c:v", "png", "-update", "1", str(target)])
    if not target.is_file() or not target.stat().st_size:
        raise Problem(f"{path.name} can't be opened. It may be damaged.")


def showable(path: Path, sure: bool = False) -> Path:
    """A picture as a kind that every part of the app can use: itself, or a copy made once. `sure`: a copy whatever it's called, because
    its name may be wrong, or it lies on its side."""
    if path.suffix.lower().lstrip(".") in SHOWS and not sure:
        return path

    def make(target: Path) -> None:
        ways = [_by_pillow, _by_ffmpeg] if sure or path.suffix.lower() in {".heic", ".heif", ".hif"} else [_by_ffmpeg, _by_pillow]
        try:
            ways[0](path, target)
        except Problem:
            ways[1](path, target)
    return cached(path, "shown", "png", make)


def flat(path: Path) -> Path:
    """A picture for ffmpeg to repeat for as long as it's wanted, the right way up."""
    if path.suffix.lower() in {".png", ".bmp", ".webp"}:
        return path
    if path.suffix.lower() in {".jpg", ".jpeg", ".jfif", ".jpe"}:
        with path.open("rb") as file:
            if b"Exif" not in file.read(4096):
                return path
    return showable(path, True)


def save_picture(source: Path, target: Path, what: str, steps: int = 0) -> None:
    """A picture as another type of file. What can't be see-through gets white behind it. `steps`: 1 or 2 for a smaller file."""
    source = showable(source)
    if what in {"JPG", "WEBP", "AVIF"}:
        try:
            from PIL import Image, features
            if what == "AVIF" and not features.check("avif"):
                raise ImportError
            with Image.open(source) as picture:
                picture.load()
                if what == "JPG":                    # every pixel keeps its own color, and next to nothing is lost
                    if picture.mode in {"RGBA", "LA", "PA"} or "transparency" in picture.info:
                        picture = picture.convert("RGBA")
                        back = Image.new("RGB", picture.size, "white")
                        back.paste(picture, mask=picture.getchannel("A"))
                        picture = back
                    picture.convert("RGB").save(target, "JPEG", quality=(97, 88, 72)[steps], subsampling=0 if steps < 2 else 2, optimize=True)
                else:
                    kept = {"WEBP": {"quality": (96, 86, 70)[steps], "method": 5}, "AVIF": {"quality": (90, 75, 55)[steps], "speed": 6, "subsampling": "4:4:4"}}[what]
                    (picture if picture.mode in {"RGB", "RGBA"} else picture.convert("RGBA")).save(target, what, **kept)
            return
        except ImportError:
            pass                                     # then ffmpeg does it
    one, white = ["-frames:v", "1", "-update", "1", str(target)], "[0:v]format=rgba,split[a][b];[a]drawbox=c=white:replace=1:t=fill[w];[w][b]overlay=format=rgb"
    if what == "PNG":
        run(["-i", str(source), "-c:v", "png", *one])
    elif what in {"JPG", "BMP"}:
        run(["-i", str(source), "-filter_complex", white + (",format=yuvj444p" if what == "JPG" else ",format=bgr24"), *(["-c:v", "mjpeg", "-q:v", "1", "-qmin", "1"] if what == "JPG" else ["-c:v", "bmp"]), *one])
    elif what == "WEBP":
        run(["-i", str(source), "-c:v", "libwebp", "-quality", "96", *one])
    elif what == "TIFF":
        run(["-i", str(source), "-c:v", "tiff", "-compression_algo", "deflate", "-pix_fmt", "rgba", *one])
    elif what == "GIF":
        run(["-i", str(source), "-filter_complex", "[0:v]format=rgba,split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=dither=sierra2_4a:alpha_threshold=128", *one[:2], str(target)])
    elif what == "AVIF":
        even = "scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos"
        run(["-i", str(source), "-filter_complex", f"[0:v]{even},format=rgba,split[a][b];[a]format=yuv444p[v];[b]alphaextract,format=gray[m]", "-map", "[v]", "-map", "[m]",
             "-c:v", "libaom-av1", "-still-picture", "1", "-crf", "14", "-cpu-used", "6", "-frames:v", "1", str(target)])
    elif what == "ICO":
        _save_icon(source, target)
    elif what == "PDF":
        _save_pdf(source, target, white)
    else:
        raise Problem("It can't be saved as that.")


def _save_icon(source: Path, target: Path) -> None:
    """The sizes that Windows asks for, in a square."""
    parts = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        fit = f"format=rgba,scale={size}:{size}:force_original_aspect_ratio=decrease:flags=lanczos,pad={size}:{size}:-1:-1:color=black@0"
        parts.append((size, output(["-i", str(source), "-vf", fit, "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "-"])))
    head, body = struct.pack("<HHH", 0, 1, len(parts)), b""
    for size, data in parts:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), 6 + 16 * len(parts) + len(body))
        body += data
    target.write_bytes(head + body)


def _save_pdf(source: Path, target: Path, white: str) -> None:
    """One page, as large as the picture is on a screen."""
    about = probe(source)
    data = output(["-i", str(source), "-filter_complex", white + ",format=yuvj444p", "-frames:v", "1", "-c:v", "mjpeg", "-q:v", "1", "-qmin", "1", "-f", "image2pipe", "-"])
    w, h = about.width * 0.75, about.height * 0.75
    draw = f"q {w:.2f} 0 0 {h:.2f} 0 0 cm /P Do Q".encode()
    parts = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.2f} {h:.2f}] /Resources << /XObject << /P 4 0 R >> >> /Contents 5 0 R >>".encode(),
             f"<< /Type /XObject /Subtype /Image /Width {about.width} /Height {about.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream",
             f"<< /Length {len(draw)} >>\nstream\n".encode() + draw + b"\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, part in enumerate(parts, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n".encode() + part + b"\nendobj\n"
    table = len(out)
    out += f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at)
    target.write_bytes(out + f"trailer\n<< /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n".encode())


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


def apart(path: Path) -> list[Path]:
    """The game and the voice of something recorded with both, each as a file of its own."""
    return [cached(path, f"sound {i}", "m4a", lambda target, i=i: run(["-i", str(path), "-map", f"0:a:{i}", "-c", "copy", str(target)])) for i in (1, 2)] if probe(path).sounds == 3 else []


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
    found = list(reversed(found))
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

CHIPS = {   # the computer's own video chip, many times faster. What to ask of each kind when it's for keeps, best first:
    "darwin": [["h264_videotoolbox", "-q:v", "78", "-profile:v", "high"], ["h264_videotoolbox", "-q:v", "70"]],
    "win32": [["h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0", "-maxrate", "200M", "-bufsize", "400M", "-spatial-aq", "1",
               "-temporal-aq", "1", "-rc-lookahead", "32", "-bf", "3", "-b_ref_mode", "middle", "-profile:v", "high"],
              ["h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0", "-spatial-aq", "1", "-profile:v", "high"],
              ["h264_qsv", "-preset", "slower", "-global_quality", "17", "-look_ahead", "1", "-profile:v", "high"], ["h264_qsv", "-global_quality", "18"],
              ["h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "16", "-qp_p", "18", "-qp_b", "20", "-profile:v", "high"], ["h264_amf", "-rc", "cqp", "-qp_i", "17", "-qp_p", "19"]],
}.get(sys.platform, [])
QUICK = {"h264_nvenc": ["-preset", "p2", "-rc", "vbr", "-cq", "24", "-b:v", "0"], "h264_qsv": ["-preset", "veryfast", "-global_quality", "24"],
         "h264_amf": ["-quality", "speed", "-rc", "cqp", "-qp_i", "22", "-qp_p", "24"], "h264_videotoolbox": ["-q:v", "55"]}


@cache
def chip() -> list[str]:
    """How to use this computer's video chip, or nothing if it has none that works. Tried out once, on a tiny clip."""
    for name, *how in CHIPS:
        args = ["-c:v", name, *how, "-pix_fmt", "nv12"]
        try:
            subprocess.run([tool(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=0.4",
                            *args, "-f", "null", "-"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True, **NO_WINDOW)
            return args
        except (OSError, subprocess.SubprocessError):
            pass
    return []


def smaller(codec: list[str], steps: int) -> list[str]:
    """The same way of making a video, for a smaller file: 0 is the best there is, 1 is good, 2 is small."""
    if not steps:
        return codec
    more = {"-cq": 6, "-crf": 5, "-global_quality": 6, "-qp_i": 6, "-qp_p": 6, "-qp_b": 6, "-q:v": -15, "-quality": -12}
    return [str(int(value) + more[before] * steps) if before in more and value.isdigit() else value for before, value in zip(["", *codec], codec)]


def brisk() -> list[str]:
    """For recordings, which can be long: next to no loss, and much sooner done."""
    return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0", "-pix_fmt", "nv12"] if "h264_nvenc" in chip() else chip() or \
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high", "-pix_fmt", "yuv420p"]


LIGHT = {"h264_nvenc": ["-preset", "p1", "-rc", "vbr", "-cq", "30", "-b:v", "0", "-bf", "0"], "h264_qsv": ["-preset", "veryfast", "-global_quality", "30", "-bf", "0"],
         "h264_amf": ["-quality", "speed", "-rc", "cqp", "-qp_i", "28", "-qp_p", "30"], "h264_videotoolbox": ["-q:v", "45"]}


def quick() -> list[str]:
    """For copies that are only there to play smoothly while you edit."""
    name = chip()[1] if chip() else ""
    return ["-c:v", name, *QUICK[name], "-pix_fmt", "nv12"] if name else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p"]


def video_args(good: bool = True) -> list[str]:
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-profile:v", "high", "-pix_fmt", "yuv420p"] if good else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p"]


TO_SDR = "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0:peak=5,zscale=t=bt709:m=bt709:r=tv"      # what an HDR phone films, as an ordinary screen shows it


@cache
def tone_maps() -> bool:
    return b" zscale " in subprocess.run([tool(), "-hide_banner", "-filters"], stdin=subprocess.DEVNULL, capture_output=True, **NO_WINDOW).stdout


def fit_size(source: Path, target: Path, limit: int, progress: Callable[[float, str], None], cancel: threading.Event) -> None:
    """Makes a video come out just under `limit` bytes, looking as good as that allows."""
    media = probe(source)
    if not media.video or media.duration < 0.05:
        raise Problem("This isn't a video, or it's damaged.")
    aim = limit * 0.965
    for _attempt in range(4):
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
