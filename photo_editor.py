"""Photo Editor: pictures in layers. What you see is drawn by screen.html; this keeps the files."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import media
import parts
import shell

ENDINGS = media.PICTURES


class PhotoEditor(shell.Projects):
    OPENS, MAKES = {"picture"}, "picture"
    SIZE, SMALLEST = (1180, 760), (860, 560)
    DEFAULTS = {"folder": "", "shortcuts": {}, "format": "PNG", "color": "#e0322b", "size": 12, "font": "Arial"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Pictures") / "Edits")

    def functions(self) -> list[Any]:
        return [*super().functions(), self.save, self.shown, self.part, self.get_part, self.cut_out]

    def view(self) -> dict[str, Any]:
        return super().view() | {"types": list(ENDINGS), "endings": ENDINGS, "folder_name": Path(self.options["folder"]).name}

    def shown(self, path: str) -> str:
        """Where the page finds a picture, as a kind it can show."""
        return shell.link(media.showable(self.file_of(path), True))

    @staticmethod
    def part(name: str) -> int:
        """How many megabytes are still to be downloaded before this can be used."""
        return 0 if parts.have(name) else parts.size(name)

    def get_part(self, name: str) -> None:
        def progress(f: float) -> None:
            if (text := f"Downloading, {f:.0%}") != self.notice:
                self.say(text)
        try:
            parts.get(name, progress)
        finally:
            self.say("")

    def cut_out(self, made: str) -> dict[str, str]:
        """A picture without its background, as a new file. The one it came from stays as it is."""
        source = self.file_of(made)
        folder = self.projects.parent / "made"
        folder.mkdir(parents=True, exist_ok=True)
        target = shell.free_name(folder, "Cut out", "png")
        self.say("Finding what to keep")
        try:
            parts.cut_out(source, target)
        finally:
            self.say("")
        return {"path": str(target), "link": shell.link(target)}

    def save(self, made: str, title: str, format: str, over: str = "", how: dict | None = None) -> str:
        """Puts a finished picture in the folder. `over`: a video project's own copy, which it takes the place of."""
        source = self.file_of(made)
        if over:
            target = self.file_of(over)
            if target.parent.parent.name != "Video Editor pictures":
                raise shell.Problem("That picture isn't one that can be replaced.")
        else:
            target = shell.free_name(self.folder_for(how or {}), title, ENDINGS.get(format, "png"))
        try:
            fresh = target.with_name(f".new {target.name}")
            steps = min(2, max(0, int((how or {}).get("steps") or 0)))
            if (source.suffix == target.suffix and not steps) or over:
                fresh.write_bytes(source.read_bytes())
            else:
                media.save_picture(source, fresh, format, steps)
            shell.patiently(os.replace, fresh, target)
        except OSError as error:
            raise shell.Problem(f"Couldn't save to {target.parent}. {error.strerror or error}") from error
        shell.link(target)
        self.say(f"Saved as {target.name} · {shell.size_text(target.stat().st_size)}")
        return str(target)


def make(folder: Path | None) -> dict[str, shell.App]:
    return {"": PhotoEditor(folder)}


def check(app: PhotoEditor, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app opens a picture in its window, writes on it and saves it."""
    picture = folder / "picture.png"
    media.run(["-f", "lavfi", "-i", "color=red:s=400x300", "-frames:v", "1", str(picture)])
    app.arrive([str(picture)])
    wait("window.doc && doc.layers.length === 1 && doc.w === 400", "open a picture")
    app.window.evaluate_js("addText()")
    wait("doc.layers.length === 2", "add text")
    app.window.evaluate_js("['go', 'out-go'].forEach((id) => document.getElementById(id).click())")
    wait("document.getElementById('notice').textContent.startsWith('Saved as')", "save")
    made = next(Path(app.options["folder"]).glob("*.png"))
    if (about := media.probe(made)).width != 400:
        raise RuntimeError(f"it was saved wrong ({about})")
    lines.append("OK  opens, writes and saves")


if __name__ == "__main__":
    shell.main(make, check)
