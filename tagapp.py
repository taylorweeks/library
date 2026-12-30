"""The Tag Editor: a list of songs, and what each one says about itself. Every change is saved as it's made, and can be undone."""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import shell
import tagging
from shell import Problem


@dataclass
class Song:
    id: int
    path: Path
    tags: dict = field(default_factory=lambda: dict.fromkeys(tagging.FIELDS, ""))
    length: float = 0
    cover: bytes | None = None
    problem: str = ""
    ready: bool = False


class TagEditor(shell.App):
    SCREEN = "tags.html"
    OPENS = {"sound"}
    SIZE, SMALLEST = (980, 640), (720, 460)
    DEFAULTS = {"names": "artist-title"}

    def __init__(self, folder: Path | None):
        super().__init__(folder)
        self.songs: list[Song] = []
        self.next_id = 1
        self.past: list[list[tuple]] = []       # what each change replaced: (song, tags, cover or False, path)
        self.writing = threading.RLock()        # one change at a time, in the order they were made

    def functions(self) -> list[Any]:
        return [*super().functions(), self.write, self.set_cover, self.remove, self.undo, self.rename, self.clean, self.from_names,
                self.number, self.cover_of, self.listen_to]

    def menu(self) -> list[Any]:
        return [("Choose songs", self.choose_files), ("Undo", self.undo)]

    def view(self) -> dict[str, Any]:
        return {"songs": [{"id": s.id, "path": str(s.path), "name": s.path.name, "tags": s.tags, "length": shell.clock(s.length) if s.length else "",
                           "cover": hashlib.sha1(s.cover).hexdigest()[:12] if s.cover else "", "problem": s.problem, "ready": s.ready}
                          for s in self.songs if shell.link(s.path)],
                "can_undo": bool(self.past), "picture": self.pasted, "picture_link": shell.link(self.pasted) if self.pasted else "", "offered": self.offered}

    # ---- the list

    def arrive(self, paths: list[str], extra: dict | None = None) -> None:
        pictures = [Path(p) for p in paths if shell.kind(p) == "picture"]
        if pictures:   # a picture dropped or pasted here is a cover, and the page knows for which songs
            shell.link(pictures[0])
            self.pasted = str(pictures[0])
            return self.offer_cover()
        found: list[Path] = []
        for path in map(Path, paths):
            inside = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
            found += [p for p in inside if shell.kind(p) == "sound" or p.suffix.lower() == ".mp4" and not path.is_dir()]
        self.refuse([p.name for p in map(Path, paths) if p.is_file() and p not in found])
        with self.lock:
            here = {s.path for s in self.songs}
            new = [Song(self.next_id + i, p) for i, p in enumerate(dict.fromkeys(p for p in found if p not in here))]
            self.next_id += len(new)
            self.songs += new
            self.change()
        threading.Thread(target=self.load, args=(new,), daemon=True).start()

    pasted, offered = "", 0

    def offer_cover(self) -> None:
        self.offered += 1
        self.change()

    def load(self, songs: list[Song]) -> None:
        for count, song in enumerate(songs, 1):
            self.reread(song)
            if count % 40 == 0:
                self.change()
        self.change()

    def reread(self, song: Song) -> None:
        try:
            got = tagging.read(song.path)
            song.length, song.cover, song.problem = got.pop("length"), got.pop("cover"), ""
            song.tags = got
        except Problem as problem:
            song.problem = str(problem)
        except Exception as error:
            song.problem = f"Couldn't read it. {error}"
        song.ready = True

    def find(self, ids: list[int]) -> list[Song]:
        wanted = set(ids)
        return [s for s in self.songs if s.id in wanted and s.ready and not s.problem]

    def remove(self, ids: list[int]) -> None:
        with self.lock:
            self.songs = [s for s in self.songs if s.id not in set(ids)]
            self.change()

    # ---- changes

    def apply(self, changes: list[tuple[Song, dict, bytes | None | bool]]) -> None:
        """Saves each song's changes. What went wrong with some doesn't stop the others."""
        before, problems = [], []
        with self.writing:
            for song, tags, cover in changes:
                tags = {k: str(v).strip() for k, v in tags.items() if k in tagging.FIELDS and str(v).strip() != song.tags[k]}
                if not tags and (cover is False or cover == song.cover):
                    continue
                try:
                    tagging.write(song.path, tags, cover)
                    before.append((song, {k: song.tags[k] for k in tags}, song.cover if cover is not False else False, song.path))
                    self.reread(song)
                except Problem as problem:
                    problems.append(f"{song.path.name}: {problem}")
            self.remember(before)
        self.change()
        if problems:
            raise Problem(problems[0] + (f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""))

    def remember(self, before: list[tuple]) -> None:
        if before:
            self.past = [*self.past[-49:], before]

    def write(self, ids: list[int], changes: dict) -> None:
        self.apply([(s, changes, False) for s in self.find(ids)])

    def set_cover(self, ids: list[int], path: str | None) -> None:
        """A picture's file becomes the cover. The page has already made it square, if that was wanted."""
        data = self.file_of(path).read_bytes() if path else None
        self.apply([(s, {}, data) for s in self.find(ids)])

    def cover_of(self, id: int) -> str:
        """Where the page can see a song's cover."""
        song = next((s for s in self.songs if s.id == id), None)
        if not song or not song.cover:
            return ""
        folder = shell.shared() / "cache"
        folder.mkdir(exist_ok=True)
        kept = folder / f"cover-{hashlib.sha1(song.cover).hexdigest()}.{'png' if song.cover[:4] == b'\x89PNG' else 'jpg'}"
        if not kept.exists():
            kept.write_bytes(song.cover)
        return shell.link(kept)

    def listen_to(self, id: int) -> str:
        song = next((s for s in self.songs if s.id == id), None)
        if not song or not song.path.is_file():
            raise Problem("That file isn't there any more. It may have been moved or deleted.")
        return shell.link(song.path)

    def undo(self) -> None:
        with self.writing:
            if not self.past:
                return
            for song, tags, cover, path in self.past.pop():
                if song.path != path and song.path.exists() and not path.exists():
                    song.path.rename(path)
                    song.path = path
                elif tags or cover is not False:
                    tagging.write(song.path, tags, cover)
                self.reread(song)
        self.change()

    def clean(self, ids: list[int]) -> None:
        new = []
        for song in self.find(ids):
            named = {} if song.tags["title"] else tagging.from_name(song.path.stem)   # (a name's number isn't part of its title)
            whole = song.tags["title"] or " - ".join(filter(None, [named.get("artist"), named["title"]]))
            title, artist = tagging.clean(whole, song.tags["artist"])
            new.append((song, {"title": title, "artist": artist}, False))
        self.apply(new)

    def from_names(self, ids: list[int]) -> None:
        self.apply([(s, tagging.from_name(s.path.stem), False) for s in self.find(ids)])

    def number(self, ids: list[int]) -> None:
        """Track numbers in the order the page has them."""
        songs = {s.id: s for s in self.find(ids)}
        self.apply([(songs[i], {"track": f"{n}/{len(songs)}"}, False) for n, i in enumerate((i for i in ids if i in songs), 1)])

    def rename(self, ids: list[int], pattern: str) -> None:
        if pattern not in tagging.NAMES:
            return
        self.options["names"] = pattern
        before, missing = [], 0
        with self.writing:
            for song in self.find(ids):
                name = tagging.name_for(song.tags, tagging.NAMES[pattern])
                if not name:
                    missing += 1
                    continue
                name = shell.safe_name(name)
                if name == song.path.stem:
                    continue
                target, count = song.path.with_name(name + song.path.suffix), 1
                while target.exists() and not target.samefile(song.path):
                    count += 1
                    target = song.path.with_name(f"{name} ({count}){song.path.suffix}")
                try:
                    old, song.path = song.path, song.path.rename(target)
                except OSError as error:
                    raise Problem(f"Couldn't rename {song.path.name}. It may be playing somewhere. {error.strerror}") from error
                before.append((song, {}, False, old))
            self.remember(before)
        self.keep()
        if missing:
            raise Problem(f"{missing} {'has' if missing == 1 else 'have'} an empty tag that the name needs, so {'it' if missing == 1 else 'they'} kept {'its' if missing == 1 else 'their'} name.")
