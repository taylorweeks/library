"""Keeps everything current by itself, while the app is open.

Two things go out of date at different speeds:
- yt-dlp, which reads the websites. They change often, and it releases a fix each time. Its newest release comes straight
  from PyPI, a few MB, and is used from the next start.
- The app. Each build published on GitHub is downloaded, checked, tried out, and put in place as the app closes.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import io
import json
import os
import plistlib
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
import zlib
from collections.abc import Callable
from functools import cache
from importlib import metadata
from pathlib import Path
from types import ModuleType
from typing import Any

ABOUT = json.loads(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent), "about.json").read_text("utf-8"))
NAME = ABOUT["name"]
KEPT = ABOUT.get("kept", NAME)         # what its files and folders are called: the name it had first, so nothing of anyone's has to move
IDENTIFIER = f"local.{ABOUT['id']}"   # as in App.spec
APPLICATIONS = [Path("/Applications"), Path.home() / "Applications"]   # the second when the first is locked
RELEASES = f"https://github.com/taylorweeks/{ABOUT.get('repo', ABOUT['id'])}/releases/latest"
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
NO_WINDOW = {"creationflags": 0x08000000} if WINDOWS else {}


def data_folder() -> Path:
    if MAC:
        return Path.home() / "Library" / "Application Support" / KEPT
    return Path.home() / ("AppData/Local" if WINDOWS else ".local/share") / KEPT


_unpacking = threading.Lock()


def kept_tool(name: str) -> str | None:
    """One of the big programs inside the Windows app. They're unpacked once and stay, so that the app doesn't write 200 MB each time it starts, and
    Windows doesn't look through a program it has never seen each time. What older versions used goes in tidy()."""
    if not (WINDOWS and getattr(sys, "frozen", False) and name in _stamp()):
        return None
    mark, size = _stamp()[name]
    with _unpacking:
        for folder in (data_folder() / "tools", Path(tempfile.gettempdir()) / "studio-tools"):
            path = folder / f"{name}-{mark}.exe"
            with contextlib.suppress(OSError):               # there's no room, or it isn't allowed: then the other folder
                if not (path.is_file() and path.stat().st_size == size):
                    folder.mkdir(parents=True, exist_ok=True)
                    fresh = folder / f".new {os.getpid()} {path.name}"
                    fresh.write_bytes(zlib.decompress(_inside(name.upper())))
                    _into_place(fresh, path)
                return str(path)
    return None


@cache
def seldom() -> None:
    """Puts what's seldom needed (for captions, removing a background and iPhones' pictures) where Python looks for it. On Windows it's packed like the
    tools above, as the app would write all of it at each start. Another name for the same file costs nothing."""
    if not (WINDOWS and getattr(sys, "frozen", False) and "seldom" in _stamp()):
        return
    folder = data_folder() / "tools" / f"seldom-{_stamp()['seldom'][0]}"
    with _unpacking:
        if not folder.is_dir():
            fresh = folder.with_name(f".new {os.getpid()} {folder.name}")
            with zipfile.ZipFile(io.BytesIO(bytes(_inside("SELDOM")))) as packed:
                packed.extractall(fresh)
            _into_place(fresh, folder)
        for file in folder.rglob("*"):
            there = Path(getattr(sys, "_MEIPASS", "")) / file.relative_to(folder)
            if file.is_file() and not there.exists():
                there.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(file, there)
                except OSError:                  # on another disk
                    shutil.copy2(file, there)
    importlib.invalidate_caches()


def _into_place(fresh: Path, path: Path) -> None:
    for again in range(20):
        try:
            fresh.replace(path)
            return
        except OSError:                      # a virus scanner is looking at it, or another copy of the app was faster and uses it
            if path.exists():
                return _remove(fresh)
            if again == 19:
                _remove(fresh)
                raise
            time.sleep(0.25)


def _inside(name: str) -> Any:
    """What was packed into the app's own file."""
    import ctypes
    kernel, pointer = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_void_p
    for function in (kernel.FindResourceW, kernel.LoadResource, kernel.LockResource):
        function.restype = pointer
    found = kernel.FindResourceW(None, name, pointer(10))
    if not found:
        raise OSError(f"{name} isn't in the app")
    size = kernel.SizeofResource(None, pointer(found))
    return (ctypes.c_ubyte * size).from_address(kernel.LockResource(pointer(kernel.LoadResource(None, pointer(found)))))


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _open(url: str, start: int = 0):
    import certifi
    context = ssl.create_default_context()              # what this computer trusts,
    context.load_verify_locations(certifi.where())      # and the usual public list
    headers = {"User-Agent": ABOUT["id"]} | ({"Range": f"bytes={start}-"} if start else {})
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30, context=context)


def _read(url: str) -> bytes:
    with _open(url) as reply:
        return reply.read()


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


# ---------------------------------------------------------------- how many copies of the app are open

def hold() -> None:
    """Says that this copy is open, for as long as it is."""
    global _held
    folder = data_folder() / "open"
    folder.mkdir(parents=True, exist_ok=True)
    _held = open(folder / str(os.getpid()), "w")  # noqa: SIM115  (Windows won't delete a file that's open)


def alone() -> bool:
    for other in (data_folder() / "open").glob("*"):
        if other.name == str(os.getpid()):
            continue
        try:
            if not WINDOWS:
                os.kill(int(other.name), 0)
                return False
            other.unlink()
        except ProcessLookupError:
            other.unlink(missing_ok=True)
        except (OSError, ValueError):
            return False
    return True


# ---------------------------------------------------------------- yt-dlp

_loading = threading.Lock()


def _downloaded() -> list[Path]:
    """The releases fetched so far, newest first."""
    found = [p for p in (data_folder() / "downloader").glob("*") if (p / "yt_dlp").is_dir() and p.name[0].isdigit()]
    return sorted(found, key=lambda p: _number(p.name), reverse=True)


def _built_in() -> str:
    try:
        return metadata.version("yt-dlp")
    except metadata.PackageNotFoundError:
        return ""


def yt_dlp() -> ModuleType:
    """The newest yt-dlp there is on this computer. One that doesn't work never stops the app: the next is used."""
    with _loading:
        if "yt_dlp" not in sys.modules:
            for folder in _downloaded():
                if _number(folder.name) <= _number(_built_in()):
                    break
                sys.path.insert(0, str(folder))
                try:
                    import yt_dlp
                    import yt_dlp_ejs  # noqa: F401
                    return yt_dlp
                except Exception:
                    sys.path.remove(str(folder))
                    for name in [n for n in sys.modules if n.split(".")[0] in {"yt_dlp", "yt_dlp_ejs"}]:
                        del sys.modules[name]
        import yt_dlp
        return yt_dlp


def update_downloader() -> str | None:
    """Fetches yt-dlp's newest release. Returns its version, or None if it's here already."""
    release = json.loads(_read("https://pypi.org/pypi/yt-dlp/json"))
    newest, needs = release["info"]["version"], release["info"].get("requires_python") or ""
    if _number(newest) <= max(map(_number, [_built_in(), *(p.name for p in _downloaded())])):
        return None
    if (m := re.search(r">=\s*3\.(\d+)", needs)) and sys.version_info < (3, int(m[1])):
        return None   # the app's next build brings a newer Python, and this with it
    solver = next(m[1] for r in release["info"]["requires_dist"] if (m := re.match(r"yt-dlp-ejs==([\w.]+)", r)))
    folder = data_folder() / "downloader"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix="new-", ignore_cleanup_errors=True) as fresh:
        for found in (release, json.loads(_read(f"https://pypi.org/pypi/yt-dlp-ejs/{solver}/json"))):
            wheel = next(f for f in found["urls"] if f["filename"].endswith("-py3-none-any.whl"))
            content = _read(wheel["url"])
            if hashlib.sha256(content).hexdigest() != wheel["digests"]["sha256"]:
                raise OSError("the download arrived damaged")
            zipfile.ZipFile(io.BytesIO(content)).extractall(Path(fresh, "all"))
        Path(fresh, "all").rename(folder / newest)
    return newest


# ---------------------------------------------------------------- the app

def _stamp() -> dict[str, Any]:
    """What App.spec wrote down about this build."""
    try:
        return json.loads(Path(getattr(sys, "_MEIPASS", ""), "build.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def build_number() -> int:
    """Which published build this is; 0 for one made by hand, which is left as it is."""
    return _stamp().get("build", 0)


def place() -> Path | None:
    """Where the app is, if it can be replaced there. (Not while it's still inside the .dmg, say.)"""
    if not getattr(sys, "frozen", False) or not (MAC or WINDOWS):
        return None
    where = Path(sys.executable).resolve()
    if MAC:
        where = where.parents[2]
        if where.suffix != ".app" or "/AppTranslocation/" in str(where):
            return None
    return where if os.access(where.parent, os.W_OK) else None


def _about(app: Path) -> tuple[str, tuple[int, ...]]:
    """A Mac app's identifier and version."""
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
        return info["CFBundleIdentifier"], _number(info["CFBundleShortVersionString"])
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException):
        return "", ()


def move_in() -> bool:
    """On a Mac, opened from the .dmg or the Downloads folder: puts the app in Applications and opens it there.
    True when it did, and this copy is to end. Whatever goes wrong, the app just opens where it is."""
    if not MAC or not build_number():
        return False
    here = Path(sys.executable).resolve().parents[2]
    if here.suffix != ".app" or any(folder.resolve() in here.parents for folder in APPLICATIONS):
        return False
    target = APPLICATIONS[0 if os.access(APPLICATIONS[0], os.W_OK) else 1] / f"{KEPT}.app"
    near, old = target.with_name(f".{target.name}.new"), target.with_name(f".{target.name}.old")
    try:
        if target.exists() and _about(target)[0] != IDENTIFIER:
            return False   # someone else's app of the same name
        if not target.exists() or (_about(target)[1] < _about(here)[1] and alone()):
            target.parent.mkdir(exist_ok=True)
            _remove(near)
            subprocess.run(["/usr/bin/ditto", str(here), str(near)], check=True, capture_output=True, timeout=300)
            # You've already told the Mac that you trust this app; its copy needn't ask again.
            subprocess.run(["/usr/bin/xattr", "-dr", "com.apple.quarantine", str(near)], capture_output=True, timeout=60)
            _remove(old)
            if target.exists():
                os.replace(target, old)
            try:
                os.replace(near, target)
            except OSError:
                if old.exists():
                    os.replace(old, target)
                raise
            _remove(old)
        clean = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
        subprocess.run(["/usr/bin/open", "-n", str(target)], check=True, capture_output=True, timeout=60, env=clean)
    except (OSError, subprocess.SubprocessError):
        _remove(near)
        return False
    volume = Path("/Volumes") / NAME
    if _about(volume / f"{KEPT}.app")[0] == IDENTIFIER:   # the .dmg has done its job
        subprocess.Popen(["/bin/sh", "-c", 'sleep 3; /usr/bin/hdiutil detach "$1" -quiet', "sh", str(volume)],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    return True


def _program(app: Path) -> Path:
    return app / "Contents" / "MacOS" / KEPT if app.suffix == ".app" else app


def _builds() -> list[Path]:
    found = [p for p in (data_folder() / "app").glob("*") if p.name.isdigit()]
    return sorted(found, key=lambda p: int(p.name), reverse=True)


def _ready() -> Path | None:
    """A newer build, downloaded and tried out."""
    newest = next((b for b in _builds() if int(b.name) > build_number() and (b / "ready").exists()), None)
    return next((p for p in newest.iterdir() if p.suffix in {".app", ".exe"}), None) if newest else None


def waiting() -> bool:
    """Whether a newer build could go in right now, if the app closed."""
    return bool(_ready() and place() and alone())


def fetch(url: str, target: Path, size: int, digest: str, pause: Callable[[], None]) -> None:
    """Downloads a file, going on from where an earlier try stopped, and checks that it's the right one."""
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have < size:
        with _open(url, have) as reply, open(part, "ab" if reply.status == 206 else "wb") as file:
            while block := reply.read(1 << 18):
                file.write(block)
                pause()
    if part.stat().st_size < size:
        raise OSError("the download was cut short")   # and goes on from here next time
    with open(part, "rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != digest:
        part.unlink()
        raise OSError("the download arrived damaged")
    part.replace(target)


def _unpack(dmg: Path) -> Path:
    app = dmg.with_name(f"{KEPT}.app")
    _remove(app)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as at:
        subprocess.run(["/usr/bin/hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-quiet", "-mountpoint", at],
                       check=True, capture_output=True, timeout=120)
        try:
            subprocess.run(["/usr/bin/ditto", f"{at}/{app.name}", str(app)], check=True, capture_output=True, timeout=300)
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", at, "-force", "-quiet"], capture_output=True, timeout=60)
    dmg.unlink()
    return app


def _works(app: Path, seconds: float = 120) -> bool:
    """Whether a build starts here. One that hangs is ended, with whatever it started."""
    process = subprocess.Popen([str(_program(app)), "--check"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, env=os.environ | {"PYINSTALLER_RESET_ENVIRONMENT": "1"},
                               **({"creationflags": NO_WINDOW["creationflags"] | 0x4000} if WINDOWS else {}))      # 0x4000: below everything that's in use
    try:
        return process.wait(seconds) == 0
    except subprocess.TimeoutExpired:
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **NO_WINDOW)
        process.kill()
        process.wait()
        return False


def prepare(pause: Callable[[], None] = lambda: None, source: str = f"{RELEASES}/download") -> str:
    """Gets a newer build ready to put in place, if there is one. Returns what to tell the person, if anything."""
    if not (number := build_number()):
        return ""
    newest = json.loads(_read(f"{source}/update.json"))
    if newest["build"] <= number:
        return ""
    if not place():
        return f"A new version is out. Move the app to {'Applications' if MAC else 'another folder'} and it updates itself."
    folder = data_folder() / "app" / str(newest["build"])
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "bad").exists():
        return f"A new version is out: {RELEASES.removeprefix('https://')}"
    if not (folder / "ready").exists():
        file = newest["mac" if MAC else "windows"]
        app = folder / file["name"]
        fetch(f"{source}/{file['name']}", app, file["size"], file["sha256"], pause)
        if MAC:
            app = _unpack(app)
        # It has to start on this computer before it may replace a version that does.
        works = _works(app)
        (folder / ("ready" if works else "bad")).touch()
        if not works:
            _remove(app)
            return ""
    return "A new version is ready."


def install() -> bool:
    """Puts a build that's ready in place of this one. The very last thing the app does: its own files move."""
    fresh, where = _ready(), place()
    if not fresh or not where or not alone():
        return False
    build, old = fresh.parent, data_folder() / "app" / "old"
    try:
        if fresh.stat().st_dev != where.parent.stat().st_dev:   # another drive: a copy goes next to it first
            near = where.with_name(f".{where.name}.new")
            _remove(near)
            shutil.copytree(fresh, near, symlinks=True) if fresh.is_dir() else shutil.copy2(fresh, near)
            fresh, old = near, where.with_name(f".{where.name}.old")
        _remove(old)
        os.replace(where, old)
        for attempt in range(20):
            try:
                os.replace(fresh, where)
                return True
            except OSError:   # a virus scanner looking at it, usually
                if attempt == 19:
                    os.replace(old, where)
                    raise
                time.sleep(0.25)
    except OSError:
        (build / "ready").unlink(missing_ok=True)
        (build / "bad").touch()   # not tried over and over: prepare() says where to get it instead
    return False


def tidy() -> None:
    """Clears away what earlier updates left behind."""
    if not alone():
        return
    for build in _builds():
        if int(build.name) <= build_number():
            _remove(build)
    _remove(data_folder() / "app" / "old")
    wanted = {f"{name}-{about[0]}{'' if name == 'seldom' else '.exe'}" for name, about in _stamp().items() if name != "build"}
    for tool in (data_folder() / "tools").glob("*"):
        with contextlib.suppress(OSError):
            if tool.name not in wanted and tool.stat().st_mtime < time.time() - 86400:
                _remove(tool)
    if where := place():
        _remove(where.with_name(f".{where.name}.old"))
        _remove(where.with_name(f".{where.name}.new"))
    keep = [p for p in _downloaded() if _number(p.name) > _number(_built_in())][:1]
    for path in (data_folder() / "downloader").glob("*"):
        if path not in keep:
            _remove(path)
