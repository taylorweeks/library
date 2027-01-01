"""Media Converter as it is, as one of Studio's screens, with two more buttons: to edit what it saved, and to change its tags."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import converter
import engine
import places
import shell
from shell import Problem


class RoomWindow:
    """The window, for a screen that thinks it has it to itself: what it says about closing is Studio's to weigh."""

    def __init__(self, room: ConverterRoom, window: Any):
        self.__dict__.update(room=room, window=window)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.__dict__["window"], name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "confirm_close":
            self.room.home.room_busy(self.room.id, value)
        else:
            setattr(self.window, name, value)


class ConverterRoom:
    SCREEN, PAGE_FILES = "converter.html", set()
    id, home, theme = "media-converter", None, ""

    def __init__(self, folder: Path | None):
        self.app = converter.App(folder and folder / "settings.json")
        if not folder:
            self.app.options["folder"] = str(shell.known_folder("Downloads"))

    @property
    def options(self) -> dict[str, Any]:
        return self.app.options

    @property
    def window(self) -> Any:
        return self.app.window

    @window.setter
    def window(self, window: Any) -> None:
        self.app.window = window and RoomWindow(self, window)

    def functions(self) -> list[Any]:
        return [*(f for f in converter.page_functions(self.app) if f.__name__ not in {"set_option", "go", "choose_folder"}), self.go, self.edit, self.tags, self.set_option, self.arrive]

    def set_option(self, name: str, value: str) -> None:
        if name == "theme":
            return self.home.set_theme(value)
        self.app.set_option(name, value)

    def go(self) -> None:
        if not self.app.thread:
            self.app.options["folder"] = str(places.downloaded(not self.app.is_video))
        self.app.go()

    def saved(self, id: int) -> list[str]:
        item = self.app.find(id)
        if not item or not item.saved or not item.saved.is_file():
            raise Problem("That file isn't there any more. It may have been moved or deleted.")
        return [str(item.saved)]

    def edit(self, id: int) -> None:
        self.home.bring("video-editor", self.saved(id), {})

    def tags(self, id: int) -> None:
        self.home.bring("tag-editor", self.saved(id), {})

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        known = [p for p in paths if Path(p).is_dir() or self.fits(p)]
        self.app.add_paths(known)
        if cannot := [Path(p).name for p in paths if p not in known]:
            self.app.notice = f"File type not supported: {', '.join(cannot[:3])}"
            self.app.change()

    @staticmethod
    def fits(path: str) -> bool:
        return Path(path).suffix.lower().lstrip(".") in engine.MEDIA_FILES or shell.look_into(path) in {"video", "sound"}

    def choose_files(self) -> None:
        self.app.choose_files()

    def change(self) -> None:
        self.app.change()

    def close(self) -> None:
        self.app.close()

    def dress(self, html: str) -> str:
        """The page is Media Converter's own. Only what's different here is changed."""
        def swap(old: str, new: str) -> None:
            nonlocal html
            if old not in html:
                raise RuntimeError(f"converter.html has changed: {old!r} isn't in it")
            html = html.replace(old, new, 1)
        swap('<script>\n"use strict";', '''<script>
"use strict";
let shown = !window.frameElement?.hidden, wake = null, waiting = null;
function setShown(on) { if (on === shown) return; shown = on; if (on) { wake?.(); wake = null; } else waiting?.abort(); }
window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...given) => {
  if (name === "poll" && !shown) await new Promise((r) => { wake = r; });
  const stop = new AbortController(); if (name === "poll") waiting = stop;
  const got = await (await fetch(`./do/${name}`, { method: "POST", body: JSON.stringify(given), signal: stop.signal })).json();
  if ("problem" in got) { hint(got.problem); throw new Error(got.problem); }
  return got.value;
} }) };
addEventListener("dragenter", (e) => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); parent.catchDrop(); } });
addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && /^[1-9]$/.test(e.key)) { e.preventDefault(); parent.goRoom(+e.key - 1); } });''')
        swap("const ICONS = {", 'const ICONS = {\n  edit: ["Edit", \'<path d="M12 3.5v17M8.5 7.5h-3A1.5 1.5 0 0 0 4 9v6a1.5 1.5 0 0 0 1.5 1.5h3M15.5 7.5h3A1.5 1.5 0 0 1 20 9v6a1.500 1.500 0 0 1-1.500 1.500h-3"/>\'],\n'
             '  tags: ["Tags", \'<path d="M12 4H5.500A1.500 1.500 0 0 0 4 5.500V12l8 8 8-8Z"/><circle cx="8" cy="8" r="1"/>\'],')
        swap('part("show").hidden = item.state !== "done";', 'part("show").hidden = part("edit").hidden = item.state !== "done";\n'
             '    part("tags").hidden = item.state !== "done" || item.several || !/\\.(mp3|wav|m4a|flac|aiff|ogg|opus)( |$)/.test(item.text);')
        swap('<div id="empty">or drop files here</div>', '<button type="button" id="empty" data-do="choose_files" title="Click to choose files, or drop them here" aria-label="Choose files"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg></button>')
        swap("  #empty { margin: auto; color: var(--muted); }", """  #empty { flex: 1 0 auto; display: grid; place-items: center; width: 100%; min-height: 56px; border: 0; border-radius: 12px; background: none; color: var(--muted); cursor: pointer; } #empty:hover { background: var(--soft); color: var(--ink); }
  #empty svg { width: 34px; height: 34px; fill: none; stroke: currentColor; stroke-width: 1.1; stroke-linecap: round; opacity: 0.75; } #where, #theme { display: none !important; }""")
        swap('addEventListener("dragenter"', 'window.zoneAt = () => document.getElementById("list");\naddEventListener("dragenter"')
        swap("theme = v.theme; paint();", "theme = parent.document.documentElement.dataset.theme; paint();")
        return html
