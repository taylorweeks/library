"""Keeps the last minutes of the screen and its sound, and saves the end of them when asked. Nothing in this file knows about the window.

The picture goes straight from the screen into the video chip, in pieces of a second, so a game barely notices. The sound is kept
beside it. Both are marked with the computer's own clock, which is how they're put together again.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import ffmpeg
import media
import parts
from shell import Problem, free_name, read_json, shared, size_text, write_json
from updater import MAC, NAME, NO_WINDOW, WINDOWS


@dataclass
class Piece:
    path: Path
    start: float        # by the computer's clock
    end: float
    run: int


_sounds = threading.Lock()         # PortAudio brings the whole app down when two threads begin or end with it at once, as the computer's sound and the microphone do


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
            audio = stream = None

            def hear(data: bytes, *_: Any) -> tuple[None, int]:
                self.add(data, time.time())
                return None, pyaudio.paContinue
            try:
                with _sounds:
                    audio = pyaudio.PyAudio()
                    device = audio.get_default_wasapi_loopback() if self.which == "computer" else audio.get_default_wasapi_device(d_in=True)
                    self.rate, self.channels = int(device["defaultSampleRate"]), max(1, min(2, int(device["maxInputChannels"])))
                    if self.which == "computer":
                        self.channels = max(1, int(device["maxInputChannels"]))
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
                with _sounds:
                    if stream:
                        stream.close()
                    if audio:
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


# ---------------------------------------------------------------- the monitors

@dataclass(frozen=True)
class Monitor:
    id: str               # stays the same from day to day
    name: str
    x: int
    y: int
    width: int
    height: int
    main: bool
    handle: int = 0       # what Windows calls it now
    card: int = -1        # the graphics card it hangs on, and which one it is there. -1: not known
    output: int = -1
    rate: int = 60        # how many pictures a second it shows


def outputs() -> dict[int, tuple[int, int]]:
    """Windows' handle of each monitor: which graphics card it hangs on, and which one it is there."""
    import ctypes
    import uuid
    from ctypes import POINTER, byref, c_void_p, wintypes

    class About(ctypes.Structure):           # DXGI_OUTPUT_DESC
        _fields_ = [("name", wintypes.WCHAR * 32), ("place", wintypes.RECT), ("attached", wintypes.BOOL), ("turned", wintypes.UINT), ("monitor", c_void_p)]

    def call(thing: c_void_p, number: int, *kinds: Any) -> Any:
        table = ctypes.cast(ctypes.cast(thing, POINTER(c_void_p))[0], POINTER(c_void_p))
        return lambda *given: ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *kinds)(table[number])(thing, *given)

    def each(thing: c_void_p, number: int) -> Any:
        for i in range(16):
            one = c_void_p()
            try:
                call(thing, number, wintypes.UINT, POINTER(c_void_p))(i, byref(one))
            except OSError:
                return                       # that was the last
            try:
                yield i, one
            finally:
                call(one, 2)()               # Release
    found: dict[int, tuple[int, int]] = {}
    factory = c_void_p()
    try:
        ctypes.OleDLL("dxgi").CreateDXGIFactory1((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le), byref(factory))
        for card, adapter in each(factory, 12):
            for number, output in each(adapter, 7):
                about = About()
                call(output, 7, POINTER(About))(byref(about))
                found[int(about.monitor or 0)] = (card, number)
    except OSError:
        pass
    finally:
        if factory.value:
            call(factory, 2)()
    return found


def monitors() -> list[Monitor]:
    """From left to right."""
    if MAC:
        import mac
        return mac.monitors()
    if not WINDOWS:                            # for the tests
        return [Monitor(f"test-{i}", f"Monitor {i + 1}", i * 1280, 0, *((1280, 720) if not i else (1600, 1000)), not i) for i in range(int(os.environ.get("SUITE_TEST_MONITORS", "1")))]
    import ctypes
    from ctypes import wintypes

    class About(ctypes.Structure):           # MONITORINFOEXW
        _fields_ = [("size", wintypes.DWORD), ("place", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD), ("device", wintypes.WCHAR * 32)]

    class Device(ctypes.Structure):          # DISPLAY_DEVICEW
        _fields_ = [("size", wintypes.DWORD), ("name", wintypes.WCHAR * 32), ("text", wintypes.WCHAR * 128), ("flags", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("key", wintypes.WCHAR * 128)]
    user = ctypes.WinDLL("user32")
    handles: list[int] = []
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ssize_t)(lambda h, *_: bool(handles.append(h) or True))
    user.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, type(each), ctypes.c_ssize_t]
    user.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user.EnumDisplayMonitors(None, None, each, 0)
    cards, found = outputs(), []
    for handle in handles:
        about, device = About(), Device()
        about.size, device.size = ctypes.sizeof(About), ctypes.sizeof(Device)
        if not user.GetMonitorInfoW(handle, ctypes.byref(about)):
            continue
        user.EnumDisplayDevicesW(about.device, 0, ctypes.byref(device), 1)
        place, (card, number) = about.place, cards.get(handle, (-1, -1))
        mode = ctypes.create_string_buffer(220)          # DEVMODEW: its size is at 68, and how many pictures a second at 184
        mode[68:70] = (220).to_bytes(2, "little")
        rate = int.from_bytes(mode[184:188], "little") if user.EnumDisplaySettingsW(about.device, -1, mode) else 0
        found.append((device.id or about.device, place.left, place.top, place.right - place.left, place.bottom - place.top, bool(about.flags & 1), handle, card, number, rate if rate > 1 else 60))
    found.sort(key=lambda m: (m[1], m[2]))
    return [Monitor(id, f"Monitor {i}", *rest) for i, (id, *rest) in enumerate(found, 1)]


def monitor(id: Any) -> Monitor:
    """The one that was chosen, or the main one if that isn't there now."""
    all_ = monitors()
    return next((m for m in all_ if m.id == id), None) or next((m for m in all_ if m.main), None) or (all_[0] if all_ else Monitor("", "Monitor 1", 0, 0, 1920, 1080, True, card=0, output=0))


def grabs(screen: Monitor, fps: int) -> list[tuple[str, list[str], str]]:
    """The ways to take the picture off a monitor: what it's called, what ffmpeg has to be told first, and the filter. On Windows both leave it on
    the graphics card that the monitor hangs on, where that card's own video chip can take it from."""
    if not WINDOWS:                            # for the tests: a screen that's drawn
        size = os.environ.get("SUITE_TEST_SCREEN") or f"{'testsrc2' if screen.main else 'smptebars'}=s={screen.width}x{screen.height}"
        return [("drawn", [], f"{size}:r={fps},realtime")]
    card = ["-init_hw_device", f"d3d11va=card:{max(0, screen.card)}", "-filter_hw_device", "card"]
    first = [("copied", card, f"ddagrab=output_idx={screen.output}:framerate={fps}:draw_mouse=1")] if screen.output >= 0 else []
    which = f"hmonitor={screen.handle}" if screen.handle else "monitor_idx=0"
    return [*first, ("captured", card, f"gfxcapture={which}:max_framerate={fps}:capture_cursor=1:display_border=0")]


def gdi(screen: Monitor) -> list[str]:
    return ["-offset_x", str(screen.x), "-offset_y", str(screen.y), "-video_size", f"{screen.width // 2 * 2}x{screen.height // 2 * 2}"]


def picture_of(screen: Monitor) -> bytes:
    """What's on a monitor now, small, to choose it by."""
    if MAC:
        import mac
        return mac.picture_of(screen)
    if WINDOWS:
        import io

        from PIL import ImageGrab
        try:
            seen = ImageGrab.grab((screen.x, screen.y, screen.x + screen.width, screen.y + screen.height), all_screens=True)
        except OSError:
            return b""
        seen.thumbnail((480, 480))
        kept = io.BytesIO()
        seen.convert("RGB").save(kept, "JPEG", quality=80)
        return kept.getvalue()
    source = f"{'testsrc2' if screen.main else 'smptebars'}=s={screen.width}x{screen.height}"
    return subprocess.run([ffmpeg.tool(), "-loglevel", "error", "-f", "lavfi", "-i", source, "-vf", "scale=480:-2", "-frames:v", "1", "-c:v", "mjpeg", "-f", "image2pipe", "-"], capture_output=True).stdout


def as_link(picture: bytes) -> str:
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(picture).decode() if picture else ""


def to_choose() -> list[dict[str, Any]]:
    """The monitors with a picture of each, for the page."""
    return [{"id": m.id, "name": m.name, "text": f"{m.width} × {m.height}{', main' if m.main else ''}", "main": m.main, "src": as_link(picture_of(m))} for m in monitors()]


_listed: tuple[float, list[dict[str, Any]]] = (-99.0, [])


def listed() -> list[dict[str, Any]]:
    """The same without pictures, and not looked up anew for a few seconds."""
    global _listed
    if time.monotonic() - _listed[0] > 5:
        _listed = (time.monotonic(), [{"id": m.id, "name": m.name, "main": m.main, "w": m.width, "h": m.height, "rate": m.rate} for m in monitors()])
    return _listed[1]


def showing(chosen: str) -> dict[str, Any]:
    """The chosen monitor in that list, or the main one."""
    all_ = listed()
    return next((m for m in all_ if m["id"] == chosen), None) or next((m for m in all_ if m["main"]), None) or {"w": 1920, "h": 1080, "rate": 60}


def window_on() -> int:
    """The monitor that this app's window is on."""
    if not WINDOWS:
        return 0
    import ctypes
    from ctypes import wintypes
    user, best = ctypes.WinDLL("user32"), (0, 0)
    user.MonitorFromWindow.restype = ctypes.c_void_p
    user.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]

    def one(window: int, _: int) -> bool:
        nonlocal best
        whose, place = wintypes.DWORD(), wintypes.RECT()
        user.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(whose))
        if whose.value == os.getpid() and user.IsWindowVisible(ctypes.c_void_p(window)) and user.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(place)):
            size = (place.right - place.left) * (place.bottom - place.top)
            if size > best[0]:
                best = (size, user.MonitorFromWindow(window, 2) or 0)
        return True
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_ssize_t)(one)
    user.EnumWindows(each, 0)
    return best[1]


class Glimpse:
    """A small live picture of a monitor, for as long as someone keeps asking for it."""

    RATE, WIDE = 10, 1120

    def __init__(self) -> None:
        self.lock, self.last, self.asked, self.screen, self.turn = threading.Lock(), b"", 0.0, "", 0
        self.alive, self.process, self.tied = False, None, None

    def see(self, screen: Any) -> bytes:
        with self.lock:
            self.asked = time.monotonic()
            if not self.alive or screen != self.screen:
                self.end()
                self.screen, self.alive, self.last = screen, True, b""
                self.turn += 1
                threading.Thread(target=self.watch, args=(self.turn, monitor(screen)), daemon=True).start()
            return self.last

    def end(self) -> None:
        self.turn += 1
        self.alive = False
        if process := self.process:
            process.kill()

    def ways(self, screen: Monitor) -> list[list[str]]:
        wide = min(self.WIDE, screen.width // 2 * 2)
        tall = max(2, round(wide * screen.height / screen.width / 2) * 2)
        after = f"scale={wide}:{tall}:flags=fast_bilinear,format=yuvj420p"
        ways = []
        for _, first, grab in grabs(screen, self.RATE):
            if WINDOWS:
                ways.append([*first, "-filter_complex", f"{grab},scale_d3d11=width={wide}:height={tall}:format=nv12,hwdownload,format=nv12,format=yuvj420p"])
                grab += ",hwdownload,format=bgra"
            ways.append([*first, "-filter_complex", f"{grab},{after}"])
        return [*ways, *([["-f", "gdigrab", "-framerate", "10", *gdi(screen), "-i", "desktop", "-vf", after]] if WINDOWS else [])]

    def watch(self, turn: int, screen: Monitor) -> None:
        if MAC:
            while turn == self.turn and time.monotonic() - self.asked < 3:
                import mac
                self.last = mac.picture_of(screen, self.WIDE) or self.last
                time.sleep(0.25)
        else:
            for way in self.ways(screen):
                if turn != self.turn or self.film(turn, way):
                    break
        with self.lock:
            if turn == self.turn:
                self.alive = False

    def film(self, turn: int, way: list[str]) -> bool:
        """Whether it gave a picture."""
        process = subprocess.Popen([ffmpeg.tool(), "-hide_banner", "-nostdin", "-loglevel", "quiet", *way, "-an", "-c:v", "mjpeg", "-q:v", "5", "-f", "image2pipe", "-flush_packets", "1", "-"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, creationflags=(NO_WINDOW.get("creationflags", 0) | 0x4000 if WINDOWS else 0))   # 0x4000: below normal
        self.process, tied, came, kept = process, tie(process), False, b""
        stop = threading.Timer(8, lambda: None if came else process.kill())       # one that gives nothing isn't waited for
        stop.daemon = True
        stop.start()
        while turn == self.turn and time.monotonic() - self.asked < 3 and (data := process.stdout.read(1 << 18)):
            kept += data
            end = kept.rfind(b"\xff\xd9")
            if end >= 0 and (start := kept.rfind(b"\xff\xd8\xff", 0, end)) >= 0:
                self.last, came, kept = kept[start:end + 2], True, kept[end + 2:]
        process.kill()
        process.wait(5)
        stop.cancel()
        del tied
        return came


# ---------------------------------------------------------------- the picture

@dataclass(frozen=True)
class Way:
    """One way to film a monitor."""
    grab: str           # how the picture is taken off the screen
    path: str           # how it gets to what makes the video of it: "straight", or by way of the memory ("small": the card makes it smaller first)
    chip: str           # and what that is
    args: list[str]
    tool: str = ""      # another ffmpeg than the usual one

    @property
    def name(self) -> tuple[str, str, str, str]:
        return self.grab, self.path, self.chip, self.tool

    @property
    def weight(self) -> int:
        """0: the graphics card does all of it. 1: each picture goes by way of the memory. 2: the processor makes the video."""
        return 2 if not self.light else 0 if self.path == "straight" else 1

    @property
    def light(self) -> bool:
        """Whether a video chip does the work."""
        return self.chip != "libx264"

    def __str__(self) -> str:
        chip = {"h264_nvenc": "Nvidia chip", "h264_amf": "AMD chip", "h264_qsv": "Intel chip", "h264_mf": "video chip"}.get(self.chip, "processor")
        return f"{chip}, {'straight from the screen' if self.path == 'straight' else 'by way of memory'}{', for an older driver' if self.tool else ''}" if self.light else chip


# Hardly a difference to be seen. Bits are what a video chip gives away for nothing. What would also need the rest of the graphics card, which
# the game needs, is left out: looking ahead, a second pass.
CHIP = {
    "h264_nvenc": ["-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-maxrate", "250M", "-bufsize", "250M", "-multipass", "disabled", "-bf", "0", "-forced-idr", "1", "-profile:v", "high"],
    "h264_amf": ["-quality", "balanced", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20", "-forced_idr", "1"],
    "h264_qsv": ["-global_quality", "18", "-bf", "0", "-forced_idr", "1"],                                 # Intel
    "h264_mf": ["-hw_encoding", "1", "-rate_control", "quality", "-quality", "90"],                      # any that Windows knows
    "libx264": ["-preset", "ultrafast", "-crf", "22", "-threads", "4"]}                                 # none: the processor does it


# Marks each picture with the moment it was taken, by the computer's clock. What takes it knows when, but counts from its own beginning: how far
# that's off is the least that a picture has been late here. (Looked at anew all the time, as the two clocks drift apart over the hours.)
CLOCK = "settb=1/1000000,setpts='st(0,if(eq(N,0),RTCTIME-PTS,min(ld(0)+1,RTCTIME-PTS)));PTS+ld(0)'"


# Each second can be cut off by itself, by the clock: counted in pictures, a game that draws 60 of the 240 a second that were asked for made
# pieces of four seconds, and a clip of 30 seconds 38 long. (`-g` is for a chip that doesn't listen.)
SECONDS = ["-force_key_frames", "expr:if(isnan(prev_forced_t),1,gte(t,prev_forced_t+1))"]


RATES = 30, 60, 120, 144, 165, 240, 360, 480
QUALITIES = "Best", "Good", "Small"
SMALLER = 0.5 if MAC else 0.6             # what each takes of the one before it, about


def weight(screen: dict[str, Any], fps: int, steps: int) -> float:
    """About how many bits a second of film takes. That depends on what's in the picture: this is a guess for games. With more pictures a second,
    there's less that's new in each."""
    often = fps if MAC else 60 * (fps / 60) ** 0.75
    return min(screen["w"] * screen["h"] * often * (0.2 if MAC else 0.32) * SMALLER ** steps, 120e6 if MAC else 250e6)


def rates(chosen: str) -> list[list[Any]]:
    """How many pictures a second there can be. A screen can only be filmed as often as it changes, so it says which is the monitor's own."""
    own = showing(chosen)["rate"]
    near = next((r for r in RATES if abs(r - own) < 2), own)         # some say 143, or 59
    return [[r, f"{r} fps" + (", your monitor" if r == near else ", beyond your monitor" if r > near else "")] for r in sorted({*RATES, near})]


def learned() -> list[float]:
    """For each quality, how films turned out next to the guess. 0: none yet. Clips and Record film the same way, so they share it."""
    known = read_json(shared() / "sizes.json", [])
    return known if len(known) == len(QUALITIES) else [0.0] * len(QUALITIES)


def learn(made: Path, screen: dict[str, Any], fps: int, steps: int) -> None:
    """Goes by a finished film from now on, the newest counting for half. Not when hardly anything moved in it: that says nothing about a game."""
    ratio = (made.stat().st_size * 8 / max(0.1, media.probe(made).duration) - 320e3) / weight(screen, fps, steps)
    if ratio < 0.15:
        return
    known = learned()
    known[steps] = round((known[steps] + ratio) / 2 if known[steps] else ratio, 4)
    try:
        write_json(shared() / "sizes.json", known)
    except OSError:
        pass                                 # the next film is another chance


def sizes(chosen: str, fps: int, seconds: float, after: str = "") -> list[str]:
    """Each quality with about what it takes, to choose from. One that hasn't been used yet goes by the others."""
    found = learned()
    known = [r for r in found if r]

    def said(steps: int) -> str:
        ratio = found[steps] or (sum(known) / len(known) if known else 1)
        number, unit = size_text((weight(showing(chosen), fps, steps) * ratio + 320e3) / 8 * seconds).split(" ", 1)
        value = float(number)
        close = 10 ** max(0, len(str(int(value))) - 2)
        return f"{round(value / close) * close if value >= 10 else round(value, 1):g} {unit}"
    return [f"{name}, about {said(steps)}{after}" for steps, name in enumerate(QUALITIES)]


def ways(screen: Monitor, fps: int, steps: int = 0) -> list[Way]:
    """How to film a monitor, the lightest way first."""
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2:out_color_matrix=bt709:out_range=tv,format=yuv420p"
    marked = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"

    work = screen.width * screen.height * fps
    swift = {"h264_nvenc": {"p5": "p3" if work < 1e9 else "p1"}, "h264_amf": {"balanced": "speed"}}      # a video chip has its limits, too

    def way(grab: str, path: str, chip: str, before: list[str], graph: str, tool: str = "") -> Way:
        return Way(grab, path, chip, tool=tool, args=[*before, "-filter_complex", f"{graph},{CLOCK}[v]", "-map", "[v]", *media.smaller(["-c:v", chip, *(swift.get(chip, {}).get(x, x) if work > 5e8 else x for x in CHIP[chip])], steps)])
    taken = grabs(screen, fps)
    if not WINDOWS:
        return [way(name, "memory", "libx264", first, f"{grab},{even}") for name, first, grab in taken]
    on_card = "scale_d3d11=format=nv12,setparams=range=tv:colorspace=smpte170m:color_primaries=bt709:color_trc=bt709"      # the card's own way to turn colors into a video's
    found, older = [], parts.older_ffmpeg()
    for name, first, grab in taken:
        found.append(way(name, "straight", "h264_nvenc", first, grab))                                     # these turn the colors into a video's by themselves
        if older and name == "copied":                                                                     # (it can't do the other)
            found.append(way(name, "straight", "h264_nvenc", first, grab, str(older)))
        found.append(way(name, "straight", "h264_amf", first, grab))
        found.append(way(name, "straight", "h264_mf", first, f"{grab},{on_card}"))                         # also what works with an older Nvidia driver
    # When the screen hangs on one card and the video chip is on another, as in many laptops, the picture goes by way of the memory.
    # The card makes it a video's colors first: that's less than half as much to carry over, and nothing is left to work out.
    for name, first, grab in taken:
        found += [way(name, "small", chip, first, f"{grab},{on_card},hwdownload,format=nv12") for chip in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_mf")]
    for name, first, grab in taken:
        found += [way(name, "memory", chip, first, f"{grab},hwdownload,format=bgra") for chip in ("h264_nvenc", "h264_amf")]
    for name, first, grab in taken:
        found += [way(name, "memory", chip, first, f"{grab},hwdownload,format=bgra,{even},format=nv12,{marked}") for chip in ("h264_qsv", "h264_mf")]
    for name, first, grab in grabs(screen, min(fps, 30)):                                                  # 30 a second is all that's left to ask of a processor, next to a game
        found += [way(name, "small", "libx264", first, f"{grab},{on_card},hwdownload,format=nv12,{even}"), way(name, "memory", "libx264", first, f"{grab},hwdownload,format=bgra,{even}")]
    # The oldest way, which needs no graphics card at all.
    found.append(way("drawn", "memory", "libx264", ["-f", "gdigrab", "-framerate", str(min(fps, 30)), *gdi(screen), "-i", "desktop"], f"[0:v]{even}"))
    return found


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


def hurry(process: subprocess.Popen) -> None:
    """Gives it its turn on the graphics card, also while a game keeps that full: otherwise pictures go missing. It only needs it for a blink."""
    if WINDOWS:
        import ctypes
        ctypes.windll.gdi32.D3DKMTSetProcessSchedulingPriorityClass(ctypes.c_void_p(int(process._handle)), 4)      # 4: high. (5, realtime, can hang Nvidia's chip)


_fetching = threading.Lock()


class Recorder:
    PATIENCE = 20, 120, 600             # when it looks for a lighter way to film, in seconds, and from then on each hour

    def __init__(self, changed: Callable[[], None]):
        self.changed = changed
        self.lock = threading.Condition()
        self.pieces: deque[Piece] = deque()
        self.process: subprocess.Popen | None = None
        self.tied: Any = None
        self.on, self.running, self.problem, self.turn = False, False, "", 0
        self.keep, self.how, self.route, self.note = 60.0, "", "", ""
        self.films = ("", 0, 0)         # which monitor, how many pictures a second, and how good
        self.guests: list[LongRecorder] = []       # recordings of the same screen, which get what this films
        self.best: tuple | None = None  # the name of the way that the graphics card does by itself, once one has worked
        self.promised, self.fooled = None, set()       # a lighter way that worked beside it, and those that then didn't work after all
        self.tried: dict[str, str] = {}                # what didn't work, and why
        self.spent = (0.0, 0.0, 0)      # when, how much work until then, and by which process
        self.ears: list[Ears] = []
        self.folder: Path | None = None
        self.saving = threading.Lock()

    def start(self, keep: float, fps: int, screen: str, microphone: bool, steps: int = 0) -> None:
        self.stop()
        self.on, self.keep, self.problem, self.note = True, keep, "", ""
        self.best, self.tried = None, {}
        self.films = (monitor(screen).id, fps, steps)
        self.turn += 1
        self.folder = Path(tempfile.mkdtemp(prefix="clip-recorder-"))
        self.ears = self.listeners(microphone)
        threading.Thread(target=self.film, args=(self.turn, self.folder, screen, fps, steps), daemon=True).start()

    def listeners(self, microphone: bool) -> list[Ears]:
        return [Ears("computer", self.keep + 15)] + ([Ears("microphone", self.keep + 15)] if microphone else [])

    def stop(self) -> None:
        self.on = self.running = False
        self.turn += 1
        self.guests.clear()             # they go on by themselves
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

    def film(self, turn: int, folder: Path, screen: str, fps: int, steps: int) -> None:
        """Runs ffmpeg for as long as it's on. It ends when a game changes the screen, say, or the computer is locked, and is then started again.
        What has worked is what's tried again: a way that takes more work is only for a computer where no lighter one ever did."""
        worked_once, failures = False, 0
        run = max((p.run for p in self.pieces), default=0)
        while self.on and turn == self.turn:
            choices = [w for w in ways(monitor(screen), fps, steps) if w.light or not self.best]      # looked up each time: monitors come and go
            again = 12 if self.best else 0
            at = failures % (again + len(choices))
            way = next((w for w in choices if w.name == self.best), choices[0]) if at < again else choices[at - again]
            run += 1
            begun, came = time.time(), 0
            command = [way.tool or ffmpeg.tool(), "-hide_banner", "-nostdin", "-loglevel", "error", *way.args, *SECONDS, "-g", str(2 * fps), "-an", "-copyts",
                       "-output_ts_offset", f"{-begun:.6f}", "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts",
                       "-segment_list", "pipe:1", "-segment_list_type", "csv", str(folder / f"{run}-%06d.ts")]
            with tempfile.TemporaryFile() as errors:
                # Just above normal, so that a game doesn't starve it. Not when the processor has to do it all: then the game comes first.
                self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                                creationflags=(NO_WINDOW.get("creationflags", 0) | (0x8000 if way.light else 0x4000) if WINDOWS else 0))
                self.tied = tie(self.process)
                for raw in self.process.stdout:
                    name, start, end = raw.decode("utf-8", "replace").strip().rsplit(",", 2)
                    came += 1
                    if came == 1:
                        hurry(self.process)
                        if way.weight:
                            threading.Thread(target=self.look_for_lighter, args=(turn, self.process, way, screen, fps, steps), daemon=True).start()
                    path, since, until = folder / Path(name.strip('"')).name, begun + float(start), begun + float(end)
                    if came == 1:                # it says that the first one begins right away, before there was a picture
                        since = until - round(media.probe(path).duration * fps) / fps
                    self.take(Piece(path, since, until, run), way)
                self.process.wait()
                errors.seek(0)
                said = errors.read().decode("utf-8", "replace").strip()
            if not self.on or turn != self.turn:
                return
            self.running = False
            if came:
                worked_once, failures = True, 0
                if not way.weight:
                    self.best, self.promised = way.name, None
            else:
                failures += 1
                if way.name == self.promised:
                    self.fooled.add(way.name)
                    self.best = self.promised = None
                print(f"filming didn't work: {way} ({way.grab}): {' '.join(said.split())[-300:]}", file=sys.stderr)
                self.tried[f"{way} ({way.grab})"] = said.rpartition("\n")[2]
                if old := re.search(r"minimum required Nvidia driver for nvenc is ([\d.]+)", said):
                    if way.tool:
                        self.note = f"Recording is lighter on this computer with a newer Nvidia driver: {old[1]} or later."
                    elif not parts.older_ffmpeg() and not _fetching.locked():
                        threading.Thread(target=self.fetch_older, args=(turn,), daemon=True).start()
                if not worked_once and failures >= 3 * len(choices):
                    self.on, self.problem = False, "Couldn't film the screen. " + said.rpartition("\n")[2]
            self.changed()
            time.sleep(1 if came else min(failures, 10) if self.best else 0.05 if failures % len(choices) else 2)

    def look_for_lighter(self, turn: int, process: subprocess.Popen, now: Way, screen: str, fps: int, steps: int) -> None:
        """It films in a way that takes more work than it should. That can be for good, as in some laptops, or because the computer was just starting, or
        locked, when this began. So the lighter ways are tried beside it now and then, and it changes over when one works."""
        for wait in (*self.PATIENCE, *[3600] * 1000):
            end = time.monotonic() + wait
            while time.monotonic() < end:
                time.sleep(min(1, wait))
                if turn != self.turn or process.poll() is not None:
                    return
            for way in ways(monitor(screen), fps, steps):
                if way.weight < now.weight and way.name not in self.fooled and self.works(way):
                    if turn == self.turn:
                        self.best = self.promised = way.name
                        process.kill()           # and it begins again, with this one
                    return

    def works(self, way: Way) -> bool:
        try:
            done = subprocess.run([way.tool or ffmpeg.tool(), "-hide_banner", "-nostdin", "-loglevel", "error", *way.args, "-an", "-frames:v", "10", "-f", "null", "-"], stdin=subprocess.DEVNULL, capture_output=True, timeout=15, **NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as error:
            self.tried[f"{way} ({way.grab})"] = type(error).__name__
            return False
        if done.returncode:
            self.tried[f"{way} ({way.grab})"] = done.stderr.decode("utf-8", "replace").strip().rpartition("\n")[2]
        return not done.returncode

    def fetch_older(self, turn: int) -> None:
        """For a driver that's too old for the ffmpeg that comes with the app: another one, once."""
        with _fetching:
            try:
                parts.older_ffmpeg(True)
            except (Problem, OSError) as error:
                self.tried["older ffmpeg"] = str(error)
                return
        if turn == self.turn and self.process:
            self.best = None
            self.process.kill()                  # begin again, with it

    def report(self) -> str:
        """How it films and what didn't work, to send along when something's wrong."""
        cost = self.cost() if self.running else None
        return "\n".join([f"{self.route or self.how or 'Not filming'}{'' if cost is None else f', {cost:.1f}% CPU'}", f"{(m := showing(self.films[0]))['w']}x{m['h']} at {m['rate']} Hz, filmed at {self.films[1]} fps, {QUALITIES[self.films[2]].lower()} quality", *(f"Didn't work: {way}: {why[:200]}" for way, why in self.tried.items())])

    def take(self, piece: Piece, way: Way) -> None:
        """Another second is there."""
        for guest in list(self.guests):
            guest.borrow(piece, way)
        with self.lock:
            self.pieces.append(piece)
            while self.pieces and self.pieces[0].end < time.time() - self.keep - 6:
                self.pieces.popleft().path.unlink(missing_ok=True)
            self.lock.notify_all()
        if not self.running and self.on:
            self.running, self.how, self.route, self.problem = True, way.chip, str(way), ""
            print(f"filming: {way}")
            if way.chip == "h264_nvenc":
                self.note = ""
            self.cost()                          # counted from here
            self.changed()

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
            return self.join(pieces, folder, title, now)

    def join(self, pieces: list[Piece], folder: Path, title: str, until: float) -> Path:
        """One video of pieces that follow each other, with what was heard meanwhile, and not longer than until then."""
        begin, end = pieces[0].start, min(pieces[-1].end, until)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            listed = Path(tmp, "pieces.txt")
            listed.write_text("ffconcat version 1.0\n" + "".join(
                f"file '{p.path.as_posix()}'\nduration {max(0.02, after - p.start):.6f}\n" for p, after in zip(pieces, [*(p.start for p in pieces[1:]), end])), "utf-8")      # until the next begins: where it missed something, the picture waits for the sound
            sounds = [f for i, ear in enumerate(self.ears) if (f := Path(tmp, f"{i}.wav")) and ear.write(f, begin, end)]
            ear_of = {Path(tmp, f"{i}.wav"): ear for i, ear in enumerate(self.ears)}
            inputs = [x for f in sounds for x in ear_of[f].how(f)]
            mix = mixed(range(1, len(sounds) + 1))
            target = free_name(folder, title, "mp4")
            try:
                media.run(["-f", "concat", "-safe", "0", "-i", str(listed), *inputs, "-map", "0:v:0", *mix, "-c:v", "copy",
                           "-t", f"{end - begin:.3f}", "-movflags", "+faststart", str(target)])
            except BaseException:
                target.unlink(missing_ok=True)
                raise
        return target


APART = "Game", "Voice"                   # after the two together, which is what plays everywhere, each is there by itself


def mixed(streams: Iterable[int], levels: tuple[float, float] = (1, 1), tracks: bool = False) -> list[str]:
    """What tells ffmpeg to put sounds together, and to keep each by itself as well when there's more than one. `streams`: its inputs, or its first
    input's tracks."""
    streams = list(streams)
    if not streams:
        return []
    many = len(streams) > 1
    each = "".join(f"[{f'0:a:{s}' if tracks else f'{s}:a'}]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo{',asplit' if many else ''}[s{i}]{f'[t{i}]' if many else ''};" for i, s in enumerate(streams))
    loud = "".join(f"[s{i}]volume={levels[i] if many else 1}[l{i}];" for i in range(len(streams)))
    whole = "".join(f"[l{i}]" for i in range(len(streams))) + f"amix=inputs={len(streams)}:normalize=0,alimiter=limit=0.98:level=disabled[a]"
    apart = [x for i in range(len(streams)) for x in ("-map", f"[t{i}]", f"-metadata:s:a:{i + 1}", f"title={APART[i]}", f"-disposition:a:{i + 1}", "0")] if many else []
    return ["-filter_complex", each + loud + whole, "-map", "[a]", *apart, "-c:a", "aac", "-b:a", "192k", "-b:a:0", "320k", "-disposition:a:0", "default"]


class LongRecorder(Recorder):
    """From when it's started until it's stopped, however long that is."""

    def __init__(self, changed: Callable[[], None]):
        super().__init__(changed)
        self.sound = True                    # what the computer plays
        self.host: Recorder | None = None    # Clips, which may be filming the same screen already

    def listeners(self, microphone: bool) -> list[Ears]:
        return [LongEars(which, self.folder) for which, wanted in (("computer", self.sound), ("microphone", microphone)) if wanted]

    def film(self, turn: int, folder: Path, screen: str, fps: int, steps: int) -> None:
        """What Clips films is used for this as well, when it's the same screen and quality: filming it twice would be twice the work."""
        host = self.host
        if host and host.running and host.films == self.films:
            host.guests.append(self)
            while self.on and turn == self.turn and self in host.guests:
                time.sleep(0.2)
            if self in host.guests:
                host.guests.remove(self)
        super().film(turn, folder, screen, fps, steps)

    def borrow(self, piece: Piece, way: Way) -> None:
        mine = self.folder / f"clips-{piece.path.name}" if self.folder else None
        try:
            if mine:
                os.link(piece.path, mine)        # another name for the same file, so it costs nothing, and stays when Clips lets go of it
        except OSError:
            shutil.copyfile(piece.path, mine)
        if mine:
            self.take(Piece(mine, piece.start, piece.end, piece.run), way)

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
        return [(self.join(part, folder, title if len(parts) == 1 else f"{title}, part {i}", end), part[0].start) for i, part in enumerate(parts, 1)]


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
    window, whose = user.GetForegroundWindow(), wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(whose))
    if not window or whose.value == os.getpid() or not user.GetWindowRect(window, ctypes.byref(place)):
        return False
    user.GetClassNameW(window, name, 80)
    return name.value not in {"Progman", "WorkerW"} and fills_monitor(window)


def fills_monitor(window: int) -> bool:
    """Whether a window is as big as the monitor it's on."""
    import ctypes
    from ctypes import wintypes

    class About(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("place", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    user, about, place = ctypes.WinDLL("user32"), About(), wintypes.RECT()
    user.MonitorFromWindow.restype = ctypes.c_void_p
    user.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    user.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    about.size = ctypes.sizeof(About)
    if not user.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(place)) or not user.GetMonitorInfoW(user.MonitorFromWindow(window, 2), ctypes.byref(about)):
        return False
    whole = about.place
    return place.left <= whole.left and place.top <= whole.top and place.right >= whole.right and place.bottom >= whole.bottom


def in_front() -> str:
    """The game or app that's in front, by a name fit for a folder."""
    if MAC:
        import mac
        return mac.in_front()
    if not WINDOWS:
        return os.environ.get("SUITE_TEST_GAME", "Desktop")
    import ctypes
    from ctypes import wintypes
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    window = user.GetForegroundWindow()
    if not window:
        return "Desktop"
    text = ctypes.create_unicode_buffer(300)
    user.GetWindowTextW(window, text, 300)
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
    name = name_of(path.value, text.value, description(path.value), fills_monitor(window))
    return "Desktop" if name == NAME else name


def name_of(path: str, title: str, described: str, fills: bool) -> str:
    """One name for a program, so that a game has one folder. Many games call themselves something like "Unreal Engine", so the title of the
    window says it better while it fills the screen. But titles change: the first one is remembered."""
    names, key = read_json(shared() / "games.json", {}), path.lower()
    if key in names:
        return names[key]
    title = re.sub(r"\s*[\(\[].*?[\)\]]", "", title.replace("\u200b", "")).strip()
    if described and described.lower() in title.lower():      # "A video - YouTube - Google Chrome"
        title = described
    title = title.split(" - ")[0].strip()                     # "Minecraft 1.21 - Multiplayer"
    if not (fills and title and len(title) < 60):
        return described or title or Path(path).stem
    try:
        write_json(shared() / "games.json", names | {key: title})
    except OSError:
        pass                                 # not remembered, then
    return title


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
