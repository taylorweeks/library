"""Photo Editor: pictures in layers. What you see is drawn by screen.html; this keeps the files."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import media
import shell

ENDINGS = {"PNG": "png", "JPG": "jpg", "WEBP": "webp"}


class PhotoEditor(shell.Projects):
    OPENS = {"picture"}
    SIZE, SMALLEST = (1180, 760), (860, 560)
    DEFAULTS = {"folder": "", "format": "PNG", "color": "#e0322b", "size": 12, "font": "Arial"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.options["folder"] = self.options["folder"] or str(shell.known_folder("Pictures") / "Edits")

    def functions(self) -> list[Any]:
        return [*super().functions(), self.save]

    def view(self) -> dict[str, Any]:
        return super().view() | {"folder_name": Path(self.options["folder"]).name}

    def save(self, made: str, title: str, format: str, over: str = "") -> str:
        """Puts a finished picture in the folder. `over`: a video project's own copy, which it takes the place of."""
        source = self.file_of(made)
        if over:
            target = self.file_of(over)
            if target.parent.parent.name != "Video Editor pictures":
                raise shell.Problem("That picture isn't one that can be replaced.")
        else:
            target = shell.free_name(Path(self.options["folder"]), title, ENDINGS.get(format, "png"))
        try:
            fresh = target.with_name(f".{target.name}.new")
            fresh.write_bytes(source.read_bytes())
            os.replace(fresh, target)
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
    app.window.evaluate_js("document.getElementById('go').click()")
    wait("document.getElementById('notice').textContent.startsWith('Saved as')", "save")
    made = next(Path(app.options["folder"]).glob("*.png"))
    if (about := media.probe(made)).width != 400:
        raise RuntimeError(f"it was saved wrong ({about})")
    lines.append("OK  opens, writes and saves")


if __name__ == "__main__":
    shell.main(make, check)
