"""For apps that stay on out of sight, on Windows: a key that works everywhere, a small icon by the clock, and opening with the computer."""
from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from typing import Any

from shell import bundled
from updater import KEPT, NAME, WINDOWS

MODIFIERS = {"Alt": 1, "Ctrl": 2, "Shift": 4, "Win": 8}


def parts(keys: str) -> tuple[int, int]:
    """ "Alt+F10" as Windows wants it: which of Alt, Ctrl, Shift and Win, and the key's own number."""
    *held, key = keys.split("+")
    held_down = sum(MODIFIERS[h] for h in held)
    if len(key) > 1 and key[0] == "F" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return held_down, 0x6F + int(key[1:])
    named = {"Space": 0x20, "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22, "Pause": 0x13}
    if key in named:
        return held_down, named[key]
    if len(key) == 1 and (key.isdigit() or "A" <= key <= "Z"):
        return held_down, ord(key)
    raise ValueError(keys)


class Hotkey:
    """One key for the whole computer. `failed` hears about it when another app has that key already."""

    def __init__(self, pressed: Callable[[], None], failed: Callable[[str], None]):
        self.pressed, self.failed, self.thread_id, self.turn = pressed, failed, 0, 0

    def set(self, keys: str) -> None:
        self.stop()
        self.turn += 1
        if WINDOWS and keys:
            threading.Thread(target=self.listen, args=(keys, self.turn), daemon=True).start()

    def stop(self) -> None:
        if WINDOWS and self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)   # WM_QUIT
            self.thread_id = 0

    def listen(self, keys: str, turn: int) -> None:
        import ctypes
        import time
        from ctypes import wintypes
        user = ctypes.windll.user32
        held, key = parts(keys)
        for _attempt in range(10):    # the one before may be letting go of it still
            if user.RegisterHotKey(None, 1, held | 0x4000, key):   # 0x4000: once for each press, however long it's held
                break
            time.sleep(0.1)
        else:
            self.failed(keys)
            return
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if turn == self.turn:
            message = wintypes.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == 0x0312:   # WM_HOTKEY
                    threading.Thread(target=self.pressed, daemon=True).start()
        user.UnregisterHotKey(None, 1)


class Tray:
    """The icon by the clock."""

    def __init__(self, entries: list[tuple[str, Callable[[], None]]]):
        self.icon: Any = None
        if not WINDOWS:
            return
        import pystray
        from PIL import Image

        def item(text: str, what: Callable[[], None], first: bool) -> Any:
            return pystray.MenuItem(text, lambda *_: threading.Thread(target=what, daemon=True).start(), default=first)
        self.icon = pystray.Icon(NAME, Image.open(bundled("icon.png")), NAME, pystray.Menu(*(item(t, w, i == 0) for i, (t, w) in enumerate(entries))))
        self.icon.run_detached()

    def say(self, text: str) -> None:
        if self.icon:
            self.icon.title = text

    def stop(self) -> None:
        if self.icon:
            self.icon.stop()


RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def opens_with_computer(on: bool) -> None:
    if not WINDOWS or not getattr(sys, "frozen", False):
        return
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:      # (on a new computer it isn't there yet)
        if on:
            winreg.SetValueEx(key, KEPT, 0, winreg.REG_SZ, f'"{sys.executable}" --hidden')
        else:
            try:
                winreg.DeleteValue(key, KEPT)
            except FileNotFoundError:
                pass
