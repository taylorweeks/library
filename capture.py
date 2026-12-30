"""Keeps the last minutes of the screen and its sound, and saves the end of them when asked. Nothing in this file knows about the window.

The picture goes straight from the screen into the video chip, in pieces of a second, so a game barely notices. The sound is kept
beside it. Both are marked with the computer's own clock, which is how they're put together again.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import media
from shell import Problem, free_name
from updater import MAC, NAME, NO_WINDOW, WINDOWS


@dataclass
class Piece:
    path: Path
    start: float        # by the computer's clock
    end: float
    run: int


class Ears:
    """One source of sound: what the computer plays, or the microphone."""

    def __init__(self, which: str, keep: float):
        self.which, self.keep = which, keep
        self.heard: deque[tuple[float, bytes]] = deque()
        self.rate, self.channels, self.lock, self.on = 48000, 2, threading.Lock(), True
        self.problem = ""
        threading.Thread(target=self.listen, daemon=True).start()

    def add(self, data: bytes, now: float) -> None:
        begun = now - len(data) / 2 / self.channels / self.rate
        with self.lock:
            self.heard.append((begun, data))
            while self.heard and self.heard[0][0] < now - self.keep:
                self.heard.popleft()

    def listen(self) -> None:
        """Starts again by itself when headphones are plugged in, say, and the computer plays through something else."""
        if not WINDOWS:
            return
        import pyaudiowpatch as pyaudio
        while self.on:
            audio = pyaudio.PyAudio()
            stream = None
            try:
                device = audio.get_default_wasapi_loopback() if self.which == "computer" else audio.get_default_wasapi_device(d_in=True)
                self.rate, self.channels = int(device["defaultSampleRate"]), max(1, min(2, int(device["maxInputChannels"])))
                if self.which == "computer":
                    self.channels = max(1, int(device["maxInputChannels"]))

                def hear(data: bytes, *_: Any) -> tuple[None, int]:
                    self.add(data, time.time())
                    return None, pyaudio.paContinue
                stream = audio.open(format=pyaudio.paInt16, channels=self.channels, rate=self.rate, input=True,
                                    input_device_index=device["index"], frames_per_buffer=self.rate // 20, stream_callback=hear)
                self.problem, first = "", self.current(self.which)
                while self.on and stream.is_active():
                    time.sleep(2)
                    if self.current(self.which) not in {"", first}:
                        break
            except Exception as error:
                self.problem = str(error)
                time.sleep(3)
            finally:
                if stream:
                    stream.close()
                audio.terminate()

    @staticmethod
    def current(which: str) -> str:
        """What the computer plays through now, or listens with. Windows is asked that and nothing else: this is asked every other second,
        and going through all the devices each time takes far more work."""
        import ctypes
        import uuid
        from ctypes import POINTER, byref, c_void_p, wintypes

        def call(thing: c_void_p, number: int, *kinds: Any) -> Any:
            table = ctypes.cast(ctypes.cast(thing, POINTER(c_void_p))[0], POINTER(c_void_p))
            return lambda *given: ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *kinds)(table[number])(thing, *given)

        def id_of(text: str) -> Any:
            return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)
        ole, finder, device, name = ctypes.OleDLL("ole32"), c_void_p(), c_void_p(), c_void_p()
        try:
            ctypes.WinDLL("ole32").CoInitializeEx(None, 0)
            ole.CoCreateInstance(byref(id_of("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 1, byref(id_of("A95664D2-9614-4F35-A746-DE8DB63617E6")), byref(finder))
            call(finder, 4, wintypes.DWORD, wintypes.DWORD, POINTER(c_void_p))(0 if which == "computer" else 1, 0, byref(device))   # GetDefaultAudioEndpoint
            call(device, 5, POINTER(c_void_p))(byref(name))                                                                         # GetId
            return ctypes.wstring_at(name.value)
        except OSError:
            return ""                          # there's none
        finally:
            ctypes.WinDLL("ole32").CoTaskMemFree(name)
            for thing in (device, finder):
                if thing.value:
                    call(thing, 2)()           # Release

    def write(self, target: Path, begin: float, end: float) -> bool:
        """What was heard between two moments, exactly that long, quiet where there was nothing."""
        size = 2 * self.channels
        with self.lock:
            heard = list(self.heard)
        whole = bytearray(round((end - begin) * self.rate) * size)
        at: int | None = None
        for start, data in heard:
            place = round((start - begin) * self.rate)
            if at is not None and abs(place - at) < 0.09 * self.rate:
                place = at                     # the next bit of the same sound: joined on, whatever the clock's jitter
            at = place + len(data) // size
            if at <= 0 or place * size >= len(whole):
                continue
            skip = max(0, -place)
            part = data[skip * size:]
            place = (place + skip) * size
            part = part[:len(whole) - place]
            whole[place:place + len(part)] = part
        with wave.open(str(target), "wb") as file:
            file.setnchannels(self.channels)
            file.setsampwidth(2)
            file.setframerate(self.rate)
            file.writeframes(bytes(whole))
        return bool(heard)

    def how(self, target: Path) -> list[str]:
        """What tells ffmpeg to read what was written."""
        return ["-i", str(target)]

    def close(self) -> None:
        """Nothing is kept outside of memory."""


class LongEars(Ears):
    """For recordings of any length: what's heard goes to the disk, and comes back a bit at a time."""

    def __init__(self, which: str, folder: Path):
        self.file = open(folder / f"{which}.sound", "w+b")  # noqa: SIM115  (it's closed when it stops listening)
        self.bits: list[tuple[float, int, int]] = []
        super().__init__(which, 0)

    def add(self, data: bytes, now: float) -> None:
        with self.lock:
            if self.file.closed:
                return
            self.file.seek(0, 2)
            self.bits.append((now - len(data) / 2 / self.channels / self.rate, self.file.tell(), len(data)))
            self.file.write(data)

    def write(self, target: Path, begin: float, end: float) -> bool:
        size, quiet = 2 * self.channels, bytes(1 << 16)
        whole, at, last = round((end - begin) * self.rate), 0, None
        with self.lock:
            bits = list(self.bits)
        with open(target, "wb") as out:
            def hush(count: int) -> None:
                left = count * size
                while left > 0:
                    left -= out.write(quiet[:min(left, len(quiet))])
            for start, where, long in bits:
                place = round((start - begin) * self.rate)
                if last is not None and abs(place - last) < 0.09 * self.rate:
                    place = last               # the next bit of the same sound, as in Ears
                count = long // size
                last = place + count
                skip = max(0, at - place)
                if skip >= count or place + skip >= whole:
                    continue
                with self.lock:
                    self.file.seek(where + skip * size)
                    data = self.file.read((min(count, whole - place) - skip) * size)
                hush(place + skip - at)
                at = place + skip + out.write(data) // size
            hush(whole - at)
        return bool(bits)

    def how(self, target: Path) -> list[str]:
        return ["-f", "s16le", "-ar", str(self.rate), "-ac", str(self.channels), "-i", str(target)]

    def close(self) -> None:
        with self.lock:
            self.file.close()


# ---------------------------------------------------------------- the picture

def ways(screen: int, fps: int) -> list[list[str]]:
    """How to film the screen, the lightest way first."""
    clock = ["-use_wallclock_as_timestamps", "1", "-thread_queue_size", "64", "-f"]
    if not WINDOWS:                            # for the tests: a screen that's drawn
        size = os.environ.get("SUITE_TEST_SCREEN", "testsrc2=s=1280x720")
        return [[*clock, "lavfi", "-i", f"{size}:r={fps},realtime", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-crf", "23"]]
    # Two ways to take the picture off the screen. Both keep it on the graphics card, where its own video chip can take it from.
    grabs = [[*clock, "lavfi", "-i", f"ddagrab=output_idx={screen}:framerate={fps}:draw_mouse=1"],
             [*clock, "lavfi", "-i", f"gfxcapture=monitor_idx={screen}:max_framerate={fps}:capture_cursor=1:display_border=0"]]
    as_is = ["-vf", "hwdownload,format=bgra"]                                    # these chips turn the colors into video's own by themselves
    ready = ["-vf", "scale_d3d11=format=nv12,hwdownload,format=nv12"]            # the graphics card does it first: less to carry, too
    down = ["-vf", "hwdownload,format=bgra,format=nv12"]                         # the processor does it, which is by far the most work
    nvidia = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "22", "-b:v", "0", "-maxrate", "80M", "-bufsize", "80M", "-bf", "0", "-forced-idr", "1"]
    amd = ["-c:v", "h264_amf", "-quality", "balanced", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23"]
    found = [[*grab, *chip] for grab in grabs for chip in (nvidia, amd)]
    # When the screen hangs on one card and the video chip is on another, as in many laptops, the picture goes by way of the memory.
    found += [[*grab, *as_is, *chip] for grab in grabs for chip in (nvidia, amd)]
    found += [[*grab, *way, *chip] for way in (ready, down) for grab in grabs for chip in (
        ["-c:v", "h264_qsv", "-global_quality", "22", "-bf", "0"],                          # Intel
        ["-c:v", "h264_mf", "-hw_encoding", "1", "-rate_control", "quality", "-quality", "80"],          # any other that Windows knows
        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "4"])]                     # none: the processor does it
    # The oldest way, which needs no graphics card at all.
    found.append([*clock, "gdigrab", "-framerate", str(min(fps, 30)), "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
                  "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"])
    return found


def route(way: list[str]) -> str:
    """The way that works on this computer, in a few words."""
    chip = {"h264_nvenc": "Nvidia chip", "h264_amf": "AMD chip", "h264_qsv": "Intel chip", "h264_mf": "video chip"}.get(way[way.index("-c:v") + 1], "processor")
    filters = way[way.index("-vf") + 1] if "-vf" in way else ""
    return chip if chip == "processor" else f"{chip}, {'by way of memory' if 'hwdownload' in filters else 'straight from the screen'}"


def worked(process: subprocess.Popen) -> float:
    """How many seconds of work a process has done."""
    if not WINDOWS:
        fields = Path(f"/proc/{process.pid}/stat").read_text().rpartition(")")[2].split() if Path("/proc").is_dir() else ["0"] * 13
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
    import ctypes
    from ctypes import wintypes
    times = [wintypes.FILETIME() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(process._handle)), *map(ctypes.byref, times)):
        return 0.0
    return sum((t.dwHighDateTime << 32) + t.dwLowDateTime for t in times[2:]) / 1e7


def tie(process: subprocess.Popen) -> Any:
    """Makes Windows end it when this app ends, however that happens. The answer has to be kept for as long as it runs."""
    if not WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):          # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2), ("count", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, limits = kernel.CreateJobObjectW(None, None), Limits()
    limits.flags = 0x2000                    # end them all when the job is closed, as it is when this app is gone
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.AssignProcessToJobObject(job, int(process._handle))
    return job


class Recorder:
    def __init__(self, changed: Callable[[], None]):
        self.changed = changed
        self.lock = threading.Condition()
        self.pieces: deque[Piece] = deque()
        self.process: subprocess.Popen | None = None
        self.tied: Any = None
        self.on, self.running, self.problem, self.turn = False, False, "", 0
        self.keep, self.how, self.route = 60.0, "", ""
        self.spent = (0.0, 0.0, 0)      # when, how much work until then, and by which process
        self.ears: list[Ears] = []
        self.folder: Path | None = None
        self.saving = threading.Lock()

    def start(self, keep: float, fps: int, screen: int, microphone: bool) -> None:
        self.stop()
        self.on, self.keep, self.problem = True, keep, ""
        self.turn += 1
        self.folder = Path(tempfile.mkdtemp(prefix="clip-recorder-"))
        self.ears = self.listeners(microphone)
        threading.Thread(target=self.film, args=(self.turn, self.folder, screen, fps), daemon=True).start()

    def listeners(self, microphone: bool) -> list[Ears]:
        return [Ears("computer", self.keep + 15)] + ([Ears("microphone", self.keep + 15)] if microphone else [])

    def stop(self) -> None:
        self.on = self.running = False
        self.turn += 1
        for ear in self.ears:
            ear.on = False
            ear.close()
        if process := self.process:
            process.kill()
            process.wait(5)
        with self.lock:
            self.pieces.clear()
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None
        self.changed()

    def film(self, turn: int, folder: Path, screen: int, fps: int) -> None:
        """Runs ffmpeg for as long as it's on. It ends when the screen changes its size, for one, and is then started again."""
        way, failures, run = 0, 0, 0
        choices = ways(screen, fps)
        while self.on and turn == self.turn:
            run += 1
            begun, came = time.time(), 0
            command = [media.tool(), "-hide_banner", "-nostdin", "-loglevel", "error", *choices[way], "-g", str(fps), "-an", "-copyts",
                       "-output_ts_offset", f"{-begun:.6f}", "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts",
                       "-segment_list", "pipe:1", "-segment_list_type", "csv", str(folder / f"{run}-%06d.ts")]
            with tempfile.TemporaryFile() as errors:
                self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                                creationflags=(NO_WINDOW.get("creationflags", 0) | 0x8000 if WINDOWS else 0))   # 0x8000: just above normal, so games don't starve it
                self.tied = tie(self.process)
                for raw in self.process.stdout:
                    name, start, end = raw.decode("utf-8", "replace").strip().rsplit(",", 2)
                    came += 1
                    with self.lock:
                        self.pieces.append(Piece(folder / Path(name.strip('"')).name, begun + float(start), begun + float(end), run))
                        while self.pieces and self.pieces[0].end < time.time() - self.keep - 6:
                            self.pieces.popleft().path.unlink(missing_ok=True)
                        self.lock.notify_all()
                    if not self.running and turn == self.turn:
                        self.running, self.how, self.problem = True, choices[way][choices[way].index("-c:v") + 1], ""
                        self.route = route(choices[way])
                        self.cost()              # counted from here
                        self.changed()
                self.process.wait()
                errors.seek(0)
                said = errors.read().decode("utf-8", "replace").strip().splitlines()
            if not self.on or turn != self.turn:
                return
            self.running = False
            if came:
                failures = 0
            else:
                failures += 1
                if way + 1 < len(choices):
                    way += 1
                    failures = 0
                elif failures > 4:
                    self.on, self.problem = False, "Couldn't film the screen. " + (said[-1] if said else "")
            self.changed()
            time.sleep(1 if came or failures else 0.05)

    def cost(self) -> float | None:
        """How much of the whole processor it has used since this was last asked, in percent."""
        process = self.process
        if not process or process.poll() is not None:
            return None
        now, work, before = time.monotonic(), sum(os.times()[:2]) + worked(process), self.spent
        self.spent = (now, work, process.pid)
        return max(0.0, (work - before[1]) / (now - before[0]) / (os.cpu_count() or 1) * 100) if before[2] == process.pid and now > before[0] else None

    def save(self, seconds: float, folder: Path, title: str) -> Path:
        """The last so many seconds, as a video. The moment the key was pressed is its end."""
        now = time.time()
        if not self.on:
            raise Problem("It isn't recording. Turn it on first.")
        with self.saving:
            with self.lock:
                self.lock.wait_for(lambda: self.pieces and self.pieces[-1].end >= now or not self.on, timeout=5)
                pieces = [p for p in self.pieces if p.end > now - seconds]
                last = next((p for p in pieces if p.end >= now), None)
                pieces = pieces[:pieces.index(last) + 1] if last else pieces
            if not pieces:
                raise Problem("There's nothing recorded yet. Try again in a moment.")
            sizes = {run: (m.width, m.height) for run in {p.run for p in pieces} for m in [media.probe(next(p.path for p in pieces if p.run == run))]}
            pieces = [p for p in pieces if sizes[p.run] == sizes[pieces[-1].run]]      # the screen changed its size half-way
            return self.join(pieces, folder, title)

    def join(self, pieces: list[Piece], folder: Path, title: str) -> Path:
        """One video of pieces that follow each other, with what was heard meanwhile."""
        begin, end = pieces[0].start, pieces[-1].end
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            listed = Path(tmp, "pieces.txt")
            listed.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.path.as_posix()}'\nduration {p.end - p.start:.6f}\n" for p in pieces), "utf-8")
            sounds = [f for i, ear in enumerate(self.ears) if (f := Path(tmp, f"{i}.wav")) and ear.write(f, begin, end)]
            ear_of = {Path(tmp, f"{i}.wav"): ear for i, ear in enumerate(self.ears)}
            inputs = [x for f in sounds for x in ear_of[f].how(f)]
            mix = (["-filter_complex", "".join(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=stereo[s{i}];" for i in range(len(sounds)))
                    + "".join(f"[s{i}]" for i in range(len(sounds))) + f"amix=inputs={len(sounds)}:normalize=0,alimiter=limit=0.98:level=disabled[a]", "-map", "[a]", "-c:a", "aac", "-b:a", "224k"]
                   if sounds else [])
            target = free_name(folder, title, "mp4")
            try:
                media.run(["-f", "concat", "-safe", "0", "-i", str(listed), *inputs, "-map", "0:v:0", *mix, "-c:v", "copy",
                           "-t", f"{end - begin:.3f}", "-movflags", "+faststart", str(target)])
            except BaseException:
                target.unlink(missing_ok=True)
                raise
        return target


class LongRecorder(Recorder):
    """From when it's started until it's stopped, however long that is."""

    def __init__(self, changed: Callable[[], None]):
        super().__init__(changed)
        self.sound = True                    # what the computer plays

    def listeners(self, microphone: bool) -> list[Ears]:
        return [LongEars(which, self.folder) for which, wanted in (("computer", self.sound), ("microphone", microphone)) if wanted]

    def finish(self, begin: float, end: float, folder: Path, title: str) -> list[tuple[Path, float]]:
        """The recording, and when it begins. In two files or more if the screen changed its size on the way."""
        with self.lock:
            self.lock.wait_for(lambda: self.pieces and self.pieces[-1].end >= end or not self.on, timeout=6)
            pieces = [p for p in self.pieces if p.end > begin + 0.05 and p.start < end]
        if not pieces:
            raise Problem("Nothing was recorded." + (f" {self.problem}" if self.problem else ""))
        sizes: dict[int, tuple[int, int]] = {}
        parts: list[list[Piece]] = []
        for piece in pieces:
            if piece.run not in sizes:
                about = media.probe(piece.path)
                sizes[piece.run] = (about.width, about.height)
            if not parts or sizes[parts[-1][-1].run] != sizes[piece.run]:
                parts.append([])
            parts[-1].append(piece)
        return [(self.join(part, folder, title if len(parts) == 1 else f"{title}, part {i}"), part[0].start) for i, part in enumerate(parts, 1)]


# ---------------------------------------------------------------- what's being played

def game_on() -> bool:
    """Whether something fills the whole screen, as games do."""
    if MAC:
        return in_front() != "Desktop"
    if not WINDOWS:
        return False
    import ctypes
    from ctypes import wintypes
    user, place, name = ctypes.windll.user32, wintypes.RECT(), ctypes.create_unicode_buffer(80)
    window = user.GetForegroundWindow()
    if not window or not user.GetWindowRect(window, ctypes.byref(place)):
        return False
    user.GetClassNameW(window, name, 80)
    return name.value not in {"Progman", "WorkerW"} and place.right - place.left >= user.GetSystemMetrics(0) and place.bottom - place.top >= user.GetSystemMetrics(1)


def in_front() -> str:
    """The game or app that's in front, by a name fit for a folder."""
    if MAC:
        import mac
        return mac.in_front()
    if not WINDOWS:
        return os.environ.get("SUITE_TEST_GAME", "Desktop")
    import ctypes
    import re
    from ctypes import wintypes
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    window = user.GetForegroundWindow()
    if not window:
        return "Desktop"
    text = ctypes.create_unicode_buffer(300)
    user.GetWindowTextW(window, text, 300)
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", text.value).strip()
    number = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(number))
    kernel.OpenProcess.restype = wintypes.HANDLE
    process = kernel.OpenProcess(0x1000, False, number.value)
    path = ctypes.create_unicode_buffer(1024)
    size = wintypes.DWORD(1024)
    if process:
        kernel.QueryFullProcessImageNameW(wintypes.HANDLE(process), 0, path, ctypes.byref(size))
        kernel.CloseHandle(wintypes.HANDLE(process))
    if Path(path.value).name.lower() in {"explorer.exe", ""}:
        return "Desktop"
    place, screen = wintypes.RECT(), (user.GetSystemMetrics(0), user.GetSystemMetrics(1))
    user.GetWindowRect(window, ctypes.byref(place))
    fills = place.right - place.left >= screen[0] and place.bottom - place.top >= screen[1]
    described = description(path.value)
    name = (title if fills and title and len(title) < 60 else described or title or Path(path.value).stem) or "Desktop"
    return "Desktop" if name == NAME else name


def description(path: str) -> str:
    """What a program calls itself."""
    import ctypes
    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ""
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return ""
    where, count = ctypes.c_void_p(), ctypes.c_uint()
    if not version.VerQueryValueW(data, r"\VarFileInfo\Translation", ctypes.byref(where), ctypes.byref(count)) or count.value < 4:
        return ""
    language, page = ctypes.cast(where, ctypes.POINTER(ctypes.c_ushort))[0:2]
    for name in ("ProductName", "FileDescription"):
        if version.VerQueryValueW(data, rf"\StringFileInfo\{language:04x}{page:04x}\{name}", ctypes.byref(where), ctypes.byref(count)) and count.value > 1:
            if found := ctypes.wstring_at(where.value, count.value).strip("\0 "):
                return found
    return ""


def screens() -> int:
    if MAC:
        import mac
        return mac.screens()
    if not WINDOWS:
        return 1
    import ctypes
    return max(1, ctypes.windll.user32.GetSystemMetrics(80))
