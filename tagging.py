"""Reading and writing what a sound file says about itself, whatever kind it is. Nothing in this file knows about the window."""
from __future__ import annotations

import base64
import re
from pathlib import Path

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK, ID3NoHeaderError
from mutagen.mp4 import MP4, MP4Cover

from shell import Problem

FIELDS = ["title", "artist", "album", "albumartist", "year", "genre", "track", "disc", "comment"]
KINDS = {"mp3", "wav", "aiff", "aif", "m4a", "mp4", "flac", "ogg", "oga", "opus"}
FRAMES = {"title": TIT2, "artist": TPE1, "album": TALB, "albumartist": TPE2, "year": TDRC, "genre": TCON, "track": TRCK, "disc": TPOS}
ATOMS = {"title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART", "year": "\xa9day", "genre": "\xa9gen", "comment": "\xa9cmt"}
PAIRS = {"track": "trkn", "disc": "disk"}
WORDS = {"title": "title", "artist": "artist", "album": "album", "albumartist": "albumartist", "year": "date", "genre": "genre",
         "track": "tracknumber", "disc": "discnumber", "comment": "comment"}


def _open(path: Path):
    if path.suffix.lower().lstrip(".") not in KINDS:
        raise Problem("This kind of file can't hold tags. Convert it to MP3, M4A or FLAC first.")
    try:
        file = mutagen.File(path)
    except (mutagen.MutagenError, OSError) as error:
        raise Problem(f"Couldn't read it. {error}") from error
    if file is None:
        raise Problem("This doesn't look like a sound file.")
    return file


def _sort(file) -> str:
    if isinstance(file, MP4):
        return "mp4"
    if isinstance(file.tags, ID3) or type(file).__name__ in {"MP3", "WAVE", "AIFF"}:
        return "id3"
    return "vorbis"


def read(path: Path) -> dict:
    """Every field as text, how long it is, and its cover."""
    file = _open(path)
    tags, sort = file.tags or {}, _sort(file)
    found, cover = dict.fromkeys(FIELDS, ""), None
    if sort == "id3":
        for name, frame in FRAMES.items():
            if frame.__name__ in tags:
                one = tags[frame.__name__]
                found[name] = ", ".join(one.genres) if name == "genre" else ", ".join(map(str, one.text))
        if notes := [f for key, f in tags.items() if key.startswith("COMM") and not f.desc.startswith("iTun")]:
            found["comment"] = ", ".join(map(str, notes[0].text))
        if pictures := [f for key, f in tags.items() if key.startswith("APIC")]:
            cover = min(pictures, key=lambda p: p.type != 3).data
    elif sort == "mp4":
        for name, atom in ATOMS.items():
            found[name] = ", ".join(map(str, tags.get(atom, [])))
        for name, atom in PAIRS.items():
            if (pair := (tags.get(atom) or [(0, 0)])[0]) and pair[0]:
                found[name] = f"{pair[0]}/{pair[1]}" if pair[1] else str(pair[0])
        if tags.get("covr"):
            cover = bytes(tags["covr"][0])
    else:
        for name, word in WORDS.items():
            found[name] = ", ".join(tags.get(word, []) or (tags.get("description", []) if name == "comment" else []))
        pictures = list(getattr(file, "pictures", []))
        for coded in tags.get("metadata_block_picture", []):
            try:
                pictures.append(Picture(base64.b64decode(coded)))
            except (ValueError, mutagen.MutagenError):
                pass
        if pictures:
            cover = min(pictures, key=lambda p: p.type != 3).data
    return found | {"length": getattr(file.info, "length", 0) or 0, "cover": cover}


def _picture_type(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    raise Problem("The cover has to be a JPG or PNG picture.")


def _pair(text: str) -> tuple[int, int]:
    numbers = [min(int(n), 65535) for n in re.findall(r"\d+", text)][:2]
    return (*numbers, 0, 0)[:2]


def write(path: Path, changes: dict, cover: bytes | None | bool = False) -> None:
    """Writes only what's given. An empty field is taken out. `cover`: its data, None to remove it, False to leave it."""
    file = _open(path)
    sort = _sort(file)
    kind_of = _picture_type(cover) if cover else ""
    if file.tags is None:
        file.add_tags()
    tags = file.tags
    if sort == "id3":
        for name, text in changes.items():
            if name == "comment":
                for key in [k for k, f in tags.items() if k.startswith("COMM") and not f.desc.startswith("iTun")]:
                    del tags[key]
                if text:
                    tags.add(COMM(encoding=1, lang="eng", desc="", text=[text]))
            else:
                tags.delall(FRAMES[name].__name__)
                if text:
                    tags.add(FRAMES[name](encoding=1, text=[text]))
        if cover is not False:
            tags.delall("APIC")
            if cover:
                tags.add(APIC(encoding=0, mime=kind_of, type=3, desc="", data=cover))
    elif sort == "mp4":
        for name, text in changes.items():
            if name in PAIRS:
                tags.pop(PAIRS[name], None)
                if any(_pair(text)):
                    tags[PAIRS[name]] = [_pair(text)]
            else:
                tags.pop(ATOMS[name], None)
                if text:
                    tags[ATOMS[name]] = [text]
        if cover is not False:
            tags.pop("covr", None)
            if cover:
                tags["covr"] = [MP4Cover(cover, MP4Cover.FORMAT_PNG if kind_of.endswith("png") else MP4Cover.FORMAT_JPEG)]
    else:
        for name, text in changes.items():
            for word in {WORDS[name], *(["description"] if name == "comment" else [])}:
                if word in tags:
                    del tags[word]
            if text:
                tags[WORDS[name]] = [text]
        if cover is not False:
            picture = Picture()
            if cover:
                picture.data, picture.mime, picture.type = cover, kind_of, 3
            if isinstance(file, FLAC):
                file.clear_pictures()
                if cover:
                    file.add_picture(picture)
            else:
                if "metadata_block_picture" in tags:
                    del tags["metadata_block_picture"]
                if cover:
                    tags["metadata_block_picture"] = [base64.b64encode(picture.write()).decode()]
    try:
        if sort == "id3":
            file.save(v2_version=3)      # the version that Windows itself reads
        else:
            file.save()
    except (mutagen.MutagenError, OSError) as error:
        raise Problem(f"Couldn't save it. It may be playing somewhere, or locked. {error}") from error


def copy_tags(source: Path, target: Path) -> bool:
    """Gives one file the tags and cover of another. False if either can't hold any."""
    try:
        had = read(source)
        write(target, {f: had[f] for f in FIELDS if had[f]}, had["cover"] if had["cover"] else False)
        return True
    except Problem:
        return False


# ---------------------------------------------------------------- working out tags from names, and names from tags

EXTRAS = r"official|lyrics?|audio|video|visuali[sz]er|clip|hd|hq|4k|mv|m/v|explicit|full song|with lyrics|color coded"


def clean(title: str, artist: str) -> tuple[str, str]:
    """"Someone - Song (Official Video) [HD]" by "SomeoneVEVO" is really Song, by Someone."""
    new = re.sub(rf"\s*[\(\[\{{|](?=[^\)\]\}}]*\b(?:{EXTRAS})\b)(?![^\)\]\}}]*\b(?:remix|edit|version|mix|cover|live|feat|ft)\b)[^\)\]\}}]*[\)\]\}}]?", "", title, flags=re.I).strip(" -|")
    new = re.sub(r"\s+", " ", new) or title
    who = re.sub(r"\s*-\s*Topic$|\s*VEVO$|\s+Official$", "", artist, flags=re.I).strip()
    if m := re.match(r"(.{1,80}?)\s+[-\u2013\u2014]\s+(.+)", new):
        left, right = m[1].strip(), m[2].strip().strip('"\u201c\u201d')
        return right, left
    return new.strip('"\u201c\u201d'), who


NAMES = {"artist-title": "{artist} - {title}", "title": "{title}", "track-title": "{track} {title}",
         "artist-album-track-title": "{artist} - {album} - {track} {title}"}


def name_for(tags: dict, pattern: str) -> str:
    """A file name made of its tags. Nothing when a part it needs is empty."""
    parts = {f: tags[f] for f in FIELDS}
    first = re.match(r"\d+", parts["track"])
    parts["track"] = f"{int(first[0]):02}" if first else ""
    needs = re.findall(r"\{(\w+)\}", pattern)
    if any(not parts.get(n) for n in needs):
        return ""
    return re.sub(r"\{(\w+)\}", lambda m: parts[m[1]], pattern)


def from_name(stem: str) -> dict:
    """Tags read from a file's name: "03 Artist - Title", "Artist - Title" or "03 - Title"."""
    found = {}
    if m := re.match(r"(\d{1,3})(?:\s*[-.\u2013]\s*|\s+)(?=\D)(.+)", stem):
        if len(m[1]) < 3 or m[1][0] == "0":
            found["track"], stem = str(int(m[1])), m[2]
    if m := re.match(r"(.+?)\s+[-\u2013\u2014]\s+(.+)", stem):
        return found | {"artist": m[1].strip(), "title": m[2].strip()}
    return found | {"title": stem.strip()}
