"""On Windows: the app puts itself where apps belong, the first time it's opened from a download. That's your own programs folder,
with shortcuts and a way to uninstall it. It then opens from there. (On a Mac, updater.py does this.) Taken from Doubles."""
from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import updater
from updater import ABOUT, KEPT, NAME, NO_WINDOW, WINDOWS

MOVED, UNINSTALL = "--moved-from", "--uninstall"
KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{KEPT}"
WORK = {"projects", "made", "pasted"}      # what you made stays, also when the app goes


def _here() -> Path | None:
    return Path(sys.executable).resolve() if WINDOWS and getattr(sys, "frozen", False) else None


def belongs() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local").resolve() / "Programs" / KEPT / f"{KEPT}.exe"


def was() -> Path | None:
    """Where the app is under the name it had before, if it had another. It moves from there as it does from a download."""
    return belongs().parents[1] / ABOUT["was"] / f"{ABOUT['was']}.exe" if ABOUT.get("was") else None


def _just_downloaded(it: Path) -> bool:
    """Only a fresh download moves: an app that someone has put somewhere themselves stays there."""
    import shell
    folders = [Path.home() / "Downloads", shell.known_folder("Downloads"), Path(os.environ.get("TEMP", "C:/none"))]
    return any(it.is_relative_to(folder.resolve()) for folder in folders)


def _environment() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("_PYI")} | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _installed() -> int:
    """Which build is in place already. -1 for none."""
    import winreg
    if not belongs().is_file():
        return -1
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return int(str(winreg.QueryValueEx(key, "DisplayVersion")[0]).rpartition(".")[2])
    except (OSError, ValueError):
        return 0


def is_newer() -> bool:
    """Whether this is a fresh download of a newer version than the one that's in place."""
    it = _here()
    return it is not None and it != belongs() and _just_downloaded(it) and updater.build_number() > _installed() >= 0


def move_in(files: list[str]) -> bool:
    """True if it has moved, and the one in place has been opened instead of this one. Whatever goes wrong, it opens where it is."""
    it, there = _here(), belongs()
    if it is None or not updater.build_number() or it == there or not (_just_downloaded(it) or it == was()):
        return False
    fresh, old = there.with_name(f".{there.name}.new"), there.with_name(f".{there.name}.old")
    try:
        if _installed() < updater.build_number():
            there.parent.mkdir(parents=True, exist_ok=True)
            fresh.unlink(missing_ok=True)
            shutil.copyfile(it, fresh)       # only what's in it: not the mark that it was downloaded, which you've agreed to already
            old.unlink(missing_ok=True)
            if there.exists():
                there.rename(old)
            try:
                fresh.rename(there)
            except OSError:
                if old.exists():
                    old.rename(there)
                raise
            old.unlink(missing_ok=True)
        _tell_windows(there)
        subprocess.Popen([str(there), MOVED, str(it), *(["--hidden"] if "--hidden" in sys.argv else []), *files], env=_environment(), close_fds=True)
        return True
    except (OSError, subprocess.SubprocessError):
        with contextlib.suppress(OSError):
            fresh.unlink(missing_ok=True)
        return False


def settled(download: str | None) -> None:
    """In place: the list of apps gets the right version, and the download it came from is cleared away."""
    if _here() != belongs():
        return
    for link in _shortcuts() if KEPT != NAME else []:       # they take on the new name; one that someone deleted stays gone
        with contextlib.suppress(OSError):
            os.replace(link.with_name(f"{KEPT}.lnk"), link)
    with contextlib.suppress(OSError):
        newer = _installed() != updater.build_number()
        _list_it(belongs())
        if newer:                            # Windows remembers icons: it looks at them again
            import ctypes
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    if not download:
        return
    it = Path(download)
    if it == was():
        return _forget(it)
    if it.suffix.lower() != ".exe" or it == belongs() or not _just_downloaded(it):
        return
    for _ in range(40):                      # the one that was opened from it is still ending
        with contextlib.suppress(OSError):
            it.unlink(missing_ok=True)
            return
        time.sleep(0.5)


def _forget(it: Path) -> None:
    """What the app left under its old name goes: the program, its shortcuts, and its place in the list of apps. Its settings have been taken over."""
    import winreg

    import shell
    name = ABOUT["was"]
    for link in _shortcuts():
        with contextlib.suppress(OSError):
            link.with_name(f"{name}.lnk").unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY.removesuffix(KEPT) + name)
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
        winreg.DeleteValue(key, name)
    (shell.shared() / "apps" / f"{name.lower().replace(' ', '-')}.json").unlink(missing_ok=True)
    for _ in range(60):                      # the one that was opened from there is still ending
        shutil.rmtree(it.parent, ignore_errors=True)
        if not it.parent.exists():
            break
        time.sleep(0.5)
    taken = updater.data_folder() / name.lower().replace(" ", "-")
    for _ in range(60):
        if taken.exists():
            updater._remove(updater.data_folder().with_name(name))
            break
        time.sleep(0.5)


def _shortcuts() -> list[Path]:
    import ctypes
    found = []
    for folder in (0x02, 0x10):              # the Start menu's programs, and the desktop, wherever OneDrive has put it
        room = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, folder, None, 0, room) == 0:
            found.append(Path(room.value) / f"{NAME}.lnk")
    return found


def _list_it(there: Path) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        for name, value in {"DisplayName": NAME, "DisplayIcon": str(there), "Publisher": "Taylor Weeks", "DisplayVersion": f"1.{updater.build_number()}",
                            "InstallLocation": str(there.parent), "URLInfoAbout": f"https://github.com/taylorweeks/{ABOUT.get('repo', ABOUT['id'])}",
                            "UninstallString": f'"{there}" {UNINSTALL}'}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def _tell_windows(there: Path) -> None:
    make = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SUITE_LINK);$s.TargetPath=$env:SUITE_APP;$s.WorkingDirectory=$env:SUITE_IN;$s.Save()"
    for link in _shortcuts():
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", make], check=False, timeout=60, capture_output=True, **NO_WINDOW,
                       env=_environment() | {"SUITE_LINK": str(link), "SUITE_APP": str(there), "SUITE_IN": str(there.parent)})
    _list_it(there)


def uninstall() -> None:
    """From Windows' own list of apps. The program, its shortcuts and its settings go. Projects and everything you saved stay."""
    import winreg

    import shell
    card = shell.read_json(shell.shared() / "apps" / f"{ABOUT['id']}.json", {})
    if card.get("address") and shell._ask(card["address"], "leave"):
        time.sleep(3)
    for link in _shortcuts():
        with contextlib.suppress(OSError):
            link.unlink(missing_ok=True)
            link.with_name(f"{KEPT}.lnk").unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
        winreg.DeleteValue(key, KEPT)
    (shell.shared() / "apps" / f"{ABOUT['id']}.json").unlink(missing_ok=True)
    data = updater.data_folder()
    for one in data.iterdir() if data.is_dir() else []:
        if one.name not in WORK:
            with contextlib.suppress(OSError):       # one that's open somewhere doesn't keep the rest from going
                updater._remove(one)
    with contextlib.suppress(OSError):
        data.rmdir()                         # only when nothing of yours is in it
    there = belongs()
    if _here() == there:                     # a program can't delete itself while it runs
        again = f'ping -n 4 127.0.0.1 >nul & rmdir /s /q "{there.parent}" & (if not exist "{there.parent}" exit)'     # once is enough: it may be installed again by the next time
        subprocess.Popen(f"cmd /c {again} & {again} & {again}", cwd=os.environ["SystemRoot"], **NO_WINDOW)
