"""Where Studio keeps things: one folder, with a place in it for everything.

    Studio
      Clips             a folder for each game
      Recordings        a folder for each game, and what else you recorded
      Downloaded        Video, Audio
      WIP Projects      Videos, Pictures
      Finished Projects Videos, Pictures
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

import shell

ROOT: Path | None = None             # when it was put somewhere else
SAVES_IN = {"clip-recorder": ("Clips",), "recorder": ("Recordings",), "video-editor": ("Finished Projects", "Videos"), "photo-editor": ("Finished Projects", "Pictures"),
            "media-converter": ("Downloaded", "Video"), "shrinker": ("Shrunk",)}
WORKS_IN = {"video-editor": ("WIP Projects", "Videos"), "photo-editor": ("WIP Projects", "Pictures")}
ALWAYS = [("Clips",), ("Recordings",), ("Downloaded", "Video"), ("Downloaded", "Audio"), ("WIP Projects", "Videos"), ("WIP Projects", "Pictures"),
          ("Finished Projects", "Videos"), ("Finished Projects", "Pictures")]


def root() -> Path:
    return ROOT or shell.known_folder("Videos") / "Studio"


def folder(*parts: str) -> Path:
    return root().joinpath(*parts)


def downloaded(sound: bool) -> Path:
    return folder("Downloaded", "Audio" if sound else "Video")


def set_up() -> None:
    for parts in ALWAYS:
        try:
            folder(*parts).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass                     # its drive isn't there, say: it's said when something is saved


def inside(where: Path) -> list[dict[str, str]]:
    try:
        return [{"name": p.name, "path": str(p)} for p in sorted(where.iterdir(), key=lambda p: p.name.lower()) if p.is_dir() and not p.name.startswith(".")]
    except OSError:
        return []


def tree(more: list[str]) -> list[dict[str, Any]]:
    """The folders as the Library shows them, with what's in each, and the ones you added."""
    names = ["Clips", "Recordings", "Downloaded", "WIP Projects", "Finished Projects"]
    names += [n for n in ("Shrunk",) if folder(n).is_dir() and any(folder(n).iterdir())]
    return [{"name": n, "path": str(folder(n)), "subs": inside(folder(n)), "yours": False} for n in names] + [
        {"name": Path(p).name or p, "path": p, "subs": [], "yours": True} for p in more]


def app_of(project: str | Path) -> str:
    """Which editor a project belongs to."""
    return "photo-editor" if shell.read_json(Path(project), {}).get("kind") == "picture" else "video-editor"


# ---------------------------------------------------------------- what was there before

SINCE = 1798351200                   # December 27, 2026, before the first of the apps was made: what's older was someone's own
STAMP = re.compile(r" \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d")


def left_behind() -> list[Path]:
    """Folders of before that still have something in them. They stay where they are, and in the Library."""
    videos, pictures = shell.known_folder("Videos"), shell.known_folder("Pictures")
    def any_in(where: Path) -> bool:
        return where.is_dir() and any(p.is_file() and shell.kind(p) for p in where.rglob("*"))
    return [p for p in (videos / "Clips", videos / "Recordings", videos / "From links", videos / "Edits", videos / "Shrunk", pictures / "Edits") if any_in(p)]


def gather(projects: list[Path]) -> dict[str, str]:
    """Moves what the separate apps saved into its new place, and tells the projects. Only out of folders that those apps made."""
    videos, pictures = shell.known_folder("Videos"), shell.known_folder("Pictures")
    moved: dict[str, str] = {}

    def files(where: Path) -> list[Path]:
        return [p for p in where.iterdir() if p.is_file() and shell.kind(p) and p.stat().st_mtime > SINCE] if where.is_dir() else []

    def move(found: list[Path], target: Path) -> None:
        for one in found:
            try:
                target.mkdir(parents=True, exist_ok=True)
                there, n = target / one.name, 1
                while there.exists():
                    n += 1
                    there = target / f"{one.stem} ({n}){one.suffix}"
                shutil.move(one, there)
                moved[str(one)] = str(there)
            except OSError:
                pass                 # it's open somewhere: it stays, and is still found where it was
    if (videos / "Clips").is_dir():
        for game in [p for p in (videos / "Clips").iterdir() if p.is_dir()]:
            found = files(game)
            if any(STAMP.search(p.stem) for p in found):            # a folder of someone's own is left alone
                move(found, folder("Clips", game.name))
    if any(p.stem.startswith("Recording ") and STAMP.search(p.stem) for p in files(videos / "Recordings")):
        move(files(videos / "Recordings"), folder("Recordings"))
    for one in files(videos / "From links"):
        move([one], downloaded(shell.kind(one) == "sound"))
    for one in files(videos / "Edits"):
        move([one], folder("Finished Projects", "Audio" if shell.kind(one) == "sound" else "Videos"))
    move(files(pictures / "Edits"), folder("Finished Projects", "Pictures"))
    move(files(videos / "Shrunk"), folder("Shrunk"))
    for old in [*(videos / "Clips").glob("*/"), videos / "Clips", videos / "Recordings", videos / "From links", videos / "Edits", pictures / "Edits", videos / "Shrunk"]:
        try:
            old.rmdir()              # only if there's nothing left in it
        except OSError:
            pass

    def follow(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: follow(v) for k, v in value.items()}
        if isinstance(value, list):
            return [follow(v) for v in value]
        return moved.get(value, value) if isinstance(value, str) else value
    if moved:
        for project in projects:
            try:
                kept, at = json.loads(project.read_text("utf-8")), project.stat().st_mtime
                if (now := follow(kept)) != kept:
                    shell.write_json(project, now)
                    os.utime(project, (at, at))
            except (OSError, ValueError):
                pass
    return moved
