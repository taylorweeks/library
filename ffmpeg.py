"""Running ffmpeg: where it is, how far it has got, and ending it when that's asked. Everything that starts it goes by this."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from functools import cache
from pathlib import Path

from updater import NO_WINDOW, WINDOWS, kept_tool


class Cancelled(Exception):
    pass


class Failed(Exception):
    """It didn't work. The text is the last thing it said."""


@cache
def tool(name: str = "ffmpeg") -> str:
    """Where ffmpeg or deno is: the one that comes with the app, or the installed one."""
    if kept := kept_tool(name):
        return kept
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "bin" / f"{name}{'.exe' if WINDOWS else ''}"
    if getattr(sys, "frozen", False) and bundled.is_file():
        return str(bundled)
    if name == "deno":
        import deno
        return deno.find_deno_bin()
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run(args: list[str], told: Callable[[str, str], None], cancel: threading.Event | None = None, calm: bool = False) -> None:
    """`told` hears how far it is, as ffmpeg says it: "frame", "120". `calm`: everything else on the computer comes first."""
    command = [*(["nice", "-n", "15"] if calm and not WINDOWS else []), tool(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", *args]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                                   **({"creationflags": NO_WINDOW["creationflags"] | (0x4000 if calm else 0)} if WINDOWS else {}))
        if cancel:                               # beside it: when it hangs, it doesn't say anything that could be waited for
            threading.Thread(target=_end_when, args=(cancel, process), daemon=True).start()
        try:
            for raw in process.stdout:
                key, _, value = raw.decode("ascii", "replace").strip().partition("=")
                told(key, value.strip())
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if cancel and cancel.is_set():
            raise Cancelled
        if process.returncode:
            errors.seek(0)
            lines = errors.read().decode("utf-8", "replace").strip().splitlines()
            raise Failed(lines[-1] if lines else "")


def _end_when(cancel: threading.Event, process: subprocess.Popen) -> None:
    while process.poll() is None:
        if cancel.is_set():
            return process.kill()
        try:
            process.wait(0.2)
        except subprocess.TimeoutExpired:
            pass


@cache
def works(*args: str) -> bool:
    """Whether this computer can make a video this way. Tried out once, on a tiny clip."""
    try:
        subprocess.run([tool(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=0.4", *args, "-f", "null", "-"],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    return True
