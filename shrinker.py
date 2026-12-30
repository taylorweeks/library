"""Shrinker: a video in, one small enough to send out. The work is in media.py, the window in shell.py."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import media
import shell
from shell import kind, size_text

MB = 1_000_000                       # a site's "20 MB" is sometimes counted this way, so the smaller one is always safe
SIZES = {"Discord": 20, "Discord, older limit": 10, "Discord Nitro Basic": 50, "Text message": 3, "Email": 18, "WhatsApp": 16}


@dataclass
class Item:
    id: int
    source: Path
    state: str = "waiting"           # waiting, working, done, failed
    text: str = ""
    fraction: float | None = None
    saved: Path | None = None


class Shrinker(shell.App):
    OPENS = {"video"}
    DEFAULTS = {"target": "Discord", "own": 25, "folder": ""}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Videos") / "Shrunk")
        self.items: list[Item] = []
        self.next_id, self.cancel = 1, threading.Event()
        self.thread: threading.Thread | None = None

    def functions(self) -> list[Any]:
        return [*super().functions(), self.go, self.remove, self.again]

    def limit(self) -> int:
        return int(SIZES.get(self.options["target"], max(1, self.options["own"])) * MB)

    def view(self) -> dict[str, Any]:
        return {"items": [{"id": i.id, "title": i.source.name, "state": i.state, "text": i.text, "fraction": i.fraction,
                           "saved": str(i.saved) if i.saved and shell.link(i.saved) else ""} for i in self.items],
                "sizes": SIZES, "folder_name": Path(self.options["folder"]).name, "running": self.thread is not None,
                "stopping": self.thread is not None and self.cancel.is_set()}

    def set(self, item: Item, **changes: Any) -> None:
        with self.lock:
            for name, value in changes.items():
                setattr(item, name, value)
            self.change()

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        with self.lock:
            new, others = [], 0
            for path in map(Path, paths):
                inside = sorted(path.iterdir()) if path.is_dir() else [path]
                for one in inside:
                    if kind(one) != "video":
                        others += not path.is_dir()
                    elif not any(i.source == one and i.state in {"waiting", "working"} for i in self.items):
                        size = one.stat().st_size if one.exists() else 0
                        new.append(Item(self.next_id, one, text=f"{size_text(size)} now"))
                        self.next_id += 1
            self.items = new + self.items
            self.notice = "Only videos can be shrunk, so the rest was left out." if others else ""
            self.change()
        if (extra or {}).get("go"):
            self.go()

    def remove(self, id: int) -> None:
        with self.lock:
            self.items = [i for i in self.items if i.id != id or i.state == "working"]
            self.change()

    def again(self, id: int) -> None:
        for item in self.items:
            if item.id == id and item.state in {"done", "failed"}:
                size = item.source.stat().st_size if item.source.exists() else 0
                self.set(item, state="waiting", text=f"{size_text(size)} now", saved=None, fraction=None)

    def go(self) -> None:
        with self.lock:
            if self.thread:
                self.cancel.set()
            elif any(i.state == "waiting" for i in self.items):
                self.cancel.clear()
                self.busy(True)
                self.thread = threading.Thread(target=self.work, args=(self.limit(), Path(self.options["folder"])), daemon=True)
                self.thread.start()
            self.change()

    def work(self, limit: int, folder: Path) -> None:
        while not self.cancel.is_set() and (item := next((i for i in reversed(self.items) if i.state == "waiting"), None)):
            target = None
            self.set(item, state="working", fraction=None, text="Starting")
            try:
                if not item.source.is_file():
                    raise shell.Problem("That file isn't there any more. It may have been moved or deleted.")
                before = item.source.stat().st_size
                if before <= limit and item.source.suffix.lower() == ".mp4":
                    self.set(item, state="done", text=f"Already small enough: {size_text(before)}", saved=item.source)
                    continue
                target = shell.free_name(folder, item.source.stem, "mp4")
                media.fit_size(item.source, target, limit, lambda f, text: self.set(item, fraction=f, text=text), self.cancel)
                self.set(item, state="done", saved=target, text=f"{size_text(before)} to {size_text(target.stat().st_size)}")
            except media.Cancelled:
                self.set(item, state="waiting", text="Stopped", fraction=None)
            except Exception as error:
                self.set(item, state="failed", text=str(error) if isinstance(error, shell.Problem) else f"Something unexpected went wrong. {error}")
            if item.state != "done" and target:
                target.unlink(missing_ok=True)
        with self.lock:
            self.thread = None
            self.busy(False)
            self.change()

    def close(self) -> None:
        self.cancel.set()
        super().close()
        if thread := self.thread:
            thread.join(5)


def make(folder: Path | None) -> dict[str, shell.App]:
    return {"": Shrinker(folder)}


def check(app: Shrinker, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app shrinks a real video in its window."""
    big = folder / "<b>big.mp4" if not shell.WINDOWS else folder / "&lt;b&gt;big.mp4"
    media.run(["-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6", "-f", "lavfi", "-i", "sine=d=6", "-c:v", "libx264", "-preset", "ultrafast",
               "-crf", "1", "-pix_fmt", "yuv420p", str(big)])
    app.options |= {"target": "own", "own": 1}
    app.arrive([str(big)])
    wait("document.querySelectorAll('.item').length === 1", "show a new item")
    app.window.evaluate_js("document.getElementById('go').click()")
    wait("document.querySelector('.item').dataset.state === 'done'", "finish")
    wait("!document.querySelector('.item b')", "treat names as plain text", 3)
    if not 0 < app.items[0].saved.stat().st_size <= MB:
        raise RuntimeError("it isn't small enough")
    lines.append(f"OK  shrinks: {app.items[0].text}")


if __name__ == "__main__":
    shell.main(make, check)
