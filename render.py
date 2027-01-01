"""Turns a project into a finished file, with ffmpeg. The same sums as in screen.html, so what's saved is what was shown.

A project is {w, h, fps, clips}. Each clip has a row (0 is the main one, higher ones lie on top, lower ones are sound),
a start and a length in seconds, and where it is in the picture: x and y of its middle (0 to 1), s (1 fits the picture), r (degrees).
"""
from __future__ import annotations

import math
import os
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import media
from shell import Problem

TURNS = {"fade": "fade", "black": "fadeblack", "white": "fadewhite", "slide": "slideleft", "wipe": "wipeleft", "circle": "circleopen"}
FINE = "lanczos+accurate_rnd+full_chroma_int+full_chroma_inp"      # the most careful way to change a size
MANY = 8            # how many videos are open at once: with more, a project is made in parts
EDGE = 4            # see-through pixels around a moving clip, so its edges stay smooth


def number(x: float) -> str:
    return f"{x:.6f}".rstrip("0").rstrip(".") or "0"


def path_of(keys: list[dict], what: str, still: float, time: str) -> str:
    """A value that changes over time, for ffmpeg to work out: a straight or an eased line between each two keys."""
    if not keys:
        return number(still)

    def part(low: int, high: int) -> str:      # halves, so many keys don't nest deeply
        if high - low == 1:
            a, b = keys[low], keys[high]
            if abs(a[what] - b[what]) < 1e-9:
                return number(a[what])
            u = f"clip(({time}-{number(a['t'])})/{number(max(b['t'] - a['t'], 1e-6))},0,1)"
            if a.get("e"):
                u = f"({u}*{u}*(3-2*{u}))"
            return f"({number(a[what])}+({number(b[what] - a[what])})*{u})"
        middle = (low + high) // 2
        return f"if(lt({time},{number(keys[middle]['t'])}),{part(low, middle)},{part(middle, high)})"
    return part(0, len(keys) - 1) if len(keys) > 1 else number(keys[0][what])


def color_steps(look: dict) -> list[str]:
    """The colors, with the same sums as in the page (toneOf in look.js)."""
    part = lambda name: look.get(name, 0) / 100      # noqa: E731
    b, c, s = 1 + part("light"), 1 + part("contrast"), 1 + part("color")
    dark, bright, warm, tint, fade = (part(n) for n in ("shadows", "highlights", "warm", "tint", "fade"))
    steps = []
    if b != 1 or c != 1 or dark or bright or warm or tint or fade:
        def curve(gain: float) -> str:
            return (f"st(0,clip((clip(val*{number(b)},0,255)-127.5)*{number(c)}+127.5,0,255)/255);"
                    f"st(0,clip(ld(0)+{number(dark * 0.9)}*ld(0)*pow(1-ld(0),3)+{number(bright * 0.9)}*pow(ld(0),3)*(1-ld(0)),0,1));"
                    f"255*(clip(ld(0)*{number(gain)},0,1)*{number(1 - 0.25 * fade)}+{number(0.12 * fade)})")
        steps.append(f"lutrgb=r='{curve(1 + 0.18 * warm)}':g='{curve(1 - 0.12 * tint)}':b='{curve(1 - 0.18 * warm)}'")
    if s != 1:
        r, g, l = 0.213, 0.715, 0.072
        rows = [[r + (1 - r) * s, g - g * s, l - l * s], [r - r * s, g + (1 - g) * s, l - l * s], [r - r * s, g - g * s, l + (1 - l) * s]]
        steps.append("colorchannelmixer=" + ":".join(f"{o}{i}={number(v)}" for o, row in zip("rgb", rows) for i, v in zip("rgb", row)))
    return steps


def even(x: float) -> int:
    return max(2, round(x / 2) * 2)


class Graph:
    """The list of inputs and filters for one run of ffmpeg."""

    def __init__(self, project: dict, height: int, fps: float, begin: float, end: float, quick: bool = False, part: int = 0, rows: set[int] | None = None):
        self.quick, self.part, self.rows = quick, part, rows          # rows: see rows_of_lines
        self.project, self.fps = project, fps
        self.q = height / project["h"]
        self.w, self.h = even(project["w"] * self.q), even(height)
        self.begin, self.end = begin, end
        self.inputs: list[str] = []
        self.filters: list[str] = []
        self.count = 0
        self.known: dict[str, media.Media] = {}
        films = sum(c["kind"] == "video" for c in project["clips"])
        self.threads = max(2, (os.cpu_count() or 4) // max(1, min(films, 4)))

    def source(self, *args: str) -> int:
        self.inputs += args
        self.count += 1
        return self.count - 1

    def probe(self, path: str) -> media.Media:
        if path not in self.known:
            if not Path(path).is_file():
                raise Problem(f"{Path(path).name} isn't there any more. It may have been moved or deleted.")
            self.known[path] = media.probe(path)
        return self.known[path]

    def joins(self) -> dict[str, tuple[float, str]]:
        """Where one main clip turns into the next: the later one's id, how long that takes on each side of the cut, and how. As in the page."""
        main = sorted((c for c in self.project["clips"] if c["row"] == 0), key=lambda c: c["start"])
        found = {}
        for a, b in zip(main, main[1:]):
            turn = b.get("tr")
            if not self.begin and turn and turn.get("do") in TURNS:
                half = math.floor(min(turn["d"], a["len"], b["len"]) * self.fps / 2 + 1e-6)
                if half > 0:
                    found[b["id"]] = (half / self.fps, turn["do"])
        return found

    def longer(self, clip: dict, lead: float, tail: float) -> dict:
        """A clip with some more of it at both ends, to turn into its neighbors with."""
        if not lead and not tail:
            return clip
        moved = {what: [{**k, "t": k["t"] + lead} for k in clip.get(what) or []] for what in ("keys", "fx")}
        return clip | moved | {"start": clip["start"] - lead, "len": clip["len"] + lead + tail, "in": clip.get("in", 0) - lead * (clip.get("speed", 1) or 1), "lead": lead, "tail": tail}

    def frames(self, seconds: float) -> int:
        return round(seconds * self.fps)

    # ---- pictures

    def picture(self, clip: dict, texts: dict[str, str]) -> tuple[str, int, int, int, int, bool] | None:
        """One clip, drawn. Returns its label, where it goes, and its first and last frame."""
        first, last = self.frames(clip["start"] - self.begin), self.frames(clip["start"] + clip["len"] - self.begin)
        skipped = max(0, -first)                    # when only a part of the project is made
        first, last = max(0, first), min(last, self.frames(self.end - self.begin))
        count = last - first
        if count <= 0:
            return None
        kind, speed = clip["kind"], clip.get("speed", 1) or 1
        inside = skipped / self.fps                 # how far into the clip the first frame is
        q, w, h = self.q, self.w, self.h
        if kind == "text":
            path = texts.get(clip["id"])
            if not path:
                return None
        else:
            path = clip["src"] if clip["kind"] == "video" else str(media.flat(Path(clip["src"])))
        about = self.probe(path)
        if not about.width:
            raise Problem(f"There's no picture in {Path(path).name}.")
        steps: list[str] = []
        if kind == "video":
            heavy = self.quick and (about.height > 1500 or about.codec in {"hevc", "av1", "vp9"})      # the video chip reads those faster, too
            from_ = clip.get("in", 0) + inside * speed
            hold = round(max(0.0, -from_) / speed * self.fps)           # there's no more of it before this: its first picture waits
            n = self.source(*(["-hwaccel", "auto"] if heavy else []), "-threads", str(self.threads), "-ss", number(max(0.0, from_)), "-t", number(count / self.fps * speed + 0.2), "-i", path)
            matrix = about.colors
            steps += [f"setpts=PTS/{number(speed)}", f"fps={number(self.fps)}:start_time=0"]
            if hold:
                steps.append(f"tpad=start={hold}:start_mode=clone")
            if about.hdr and media.tone_maps():
                steps.append(f"{media.TO_SDR},format=yuv444p10le")
                matrix = "bt709"
        else:
            n = self.source("-f", "image2", "-pattern_type", "none", "-i", path)       # read once, and repeated only when it's ready
            matrix = ""
            steps.append("format=gbrap,premultiply=inplace=1")        # so what's see-through leaves no rim in its color

        cut = clip.get("crop") or {}
        cw, ch = about.width * (1 - cut.get("l", 0) - cut.get("r", 0)), about.height * (1 - cut.get("t", 0) - cut.get("b", 0))
        if about.video and any(cut.values()):
            steps.append(f"crop={max(2, round(cw))}:{max(2, round(ch))}:{round(about.width * cut.get('l', 0))}:{round(about.height * cut.get('t', 0))}")
        if kind == "text":                          # it was drawn for a picture of this size already
            fit = q * clip.get("drawn", 1)
        else:
            fit = min(self.project["w"] / cw, self.project["h"] / ch) * q
        bw, bh = cw * fit, ch * fit                 # its size at s = 1

        keys = list(clip.get("keys") or [])
        shakes = [f for f in clip.get("fx") or [] if f["do"] == "shake"]
        flashes = [f for f in clip.get("fx") or [] if f["do"] == "flash"]
        moves = bool(shakes) or len(keys) > 1
        still = keys[0] if keys else clip
        s_max = max([k["s"] for k in keys] or [clip["s"]])
        looks = color_steps(clip.get("look") or {})
        green = clip.get("green")
        see = kind != "video" or moves or bool(green) or still["r"] % 360 != 0 or clip.get("o", 1) < 1 or clip.get("fadeIn") or clip.get("fadeOut")
        see = bool(see) or about.codec in {"vp9", "vp8", "png", "gif", "prores"} and kind != "video"

        size = min(s_max, 1) if moves else s_max    # moving clips are drawn at most as big as the picture, then moved about
        sw, sh = max(2, round(bw * size)), max(2, round(bh * size))
        rgb = bool(looks or green)
        if matrix:                                  # (scale's own in_color_matrix gets some colors wrong)
            steps.append(f"setparams=colorspace={media.MATRIX[matrix]}")
        steps.append(f"scale={sw}:{sh}:flags={FINE}" + (":out_color_matrix=bt709" if matrix == "bt601" and not rgb else ""))
        if not matrix:
            steps.append("unpremultiply=inplace=1")
        if rgb:
            steps.append("format=gbrap" if see else "format=gbrp")
            if green:
                steps.append(f"colorkey=0x{green['color'].lstrip('#')}:{number(max(0.01, green['range']))}:{number(max(0.001, green.get('soft', 0.08)))}")
            steps += looks
        if soft := clip.get("blur", 0):
            steps.append(f"gblur=sigma={number(max(0.1, soft / 100 * 0.03 * min(self.project['w'], self.project['h']) * q))}:steps=2")
        if clip.get("flip"):
            steps.append("hflip")
        if see or moves:
            steps.append(f"scale=flags={FINE}:out_color_matrix=bt709,format=yuva444p" if rgb or not matrix else "format=yuva444p")
        elif rgb:
            steps.append(f"scale=flags={FINE}:out_color_matrix=bt709,format=yuv420p")

        if not matrix:
            steps.append(f"settb=1/90000,loop=-1:1:0,setpts=N/{number(self.fps)}/TB")
        if moves:
            ww, hh = w + 2 * EDGE, h + 2 * EDGE
            sw, sh = min(sw, w), min(sh, h)
            steps.append(f"pad={ww}:{hh}:(ow-iw)/2:(oh-ih)/2:color=black@0")
            t = f"((on+{skipped})/{number(self.fps)})"
            x, y = (f"{number(size_)}*{path_of(keys, k, clip[k], t)}" for size_, k in ((w, "x"), (h, "y")))
            for shake in shakes:
                a, d, n_ = number(shake["t"]), number(max(shake["d"], 0.01)), number(shake.get("n", 1) * 0.012 * h)
                on = f"between({t},{a},{a}+{d})*(1-({t}-{a})/{d})*{n_}"
                x += f"+{on}*sin(({t}-{a})*73)"
                y += f"+{on}*sin(({t}-{a})*91+1)"
            k = f"max(0.001,({path_of(keys, 's', clip['s'], t)})/{number(size)})"
            turn = path_of(keys, "r", clip["r"], t)
            corner = []
            straight = turn == number(0)
            for i, (u, v) in enumerate(((0, 0), (ww, 0), (0, hh), (ww, hh))):
                dx, dy = f"({u - EDGE}-({x}))", f"({v - EDGE}-({y}))"
                if straight:
                    sx, sy = f"{ww / 2}+{dx}/{k}", f"{hh / 2}+{dy}/{k}"
                else:
                    a = f"({turn})*PI/180"
                    sx = f"{ww / 2}+(cos({a})*{dx}+sin({a})*{dy})/{k}"
                    sy = f"{hh / 2}+(cos({a})*{dy}-sin({a})*{dx})/{k}"
                corner += [f"x{i}='{sx}'", f"y{i}='{sy}'"]
            steps.append(f"perspective={':'.join(corner)}:sense=source:eval=frame:interpolation=cubic")
            steps.append(f"crop={w}:{h}:{EDGE}:{EDGE}")
            left, top = 0, 0
        else:
            angle = still["r"] % 360
            if angle:
                a = math.radians(angle)
                rw, rh = even(abs(sw * math.cos(a)) + abs(sh * math.sin(a)) + 2), even(abs(sw * math.sin(a)) + abs(sh * math.cos(a)) + 2)
                steps.append(f"rotate={number(a)}:ow={rw}:oh={rh}:c=black@0")
                sw, sh = rw, rh
            left, top = round(still["x"] * w - sw / 2), round(still["y"] * h - sh / 2)
            if (left, top, sw, sh) != (0, 0, w, h) and (sw > w * 1.5 or sh > h * 1.5):   # don't carry around what can't be seen
                x1, y1 = max(0, -left), max(0, -top)
                x2, y2 = min(sw, w - left), min(sh, h - top)
                if x2 - x1 < 2 or y2 - y1 < 2:
                    return None
                steps.append(f"crop={x2 - x1}:{y2 - y1}:{x1}:{y1}")
                left, top, sw, sh = left + x1, top + y1, x2 - x1, y2 - y1
        for name, way in (("fadeIn", "in"), ("fadeOut", "out")):
            if long := clip.get(name):
                at = clip.get("lead", 0) if way == "in" else clip["len"] - clip.get("tail", 0) - long
                steps.append(f"fade=t={way}:st={number(at - inside)}:d={number(long)}:alpha=1")
        if clip.get("o", 1) < 1:
            steps.append(f"lut=c3=round(val*{number(clip['o'])})")       # (colorchannelmixer would take it to rgb and back)
        steps.append(f"tpad=stop=-1:stop_mode=clone,trim=end_frame={count}")
        steps.append(f"setpts=N/({number(self.fps)}*TB)+{first}/({number(self.fps)}*TB)")
        self.filters.append(f"[{n}:v:0]{','.join(steps)}[p{n}]")
        whole = not see and (left, top, sw, sh) == (0, 0, w, h)
        self.flashes = getattr(self, "flashes", []) + [(clip["start"] - self.begin + f["t"], f["d"]) for f in flashes]
        return f"p{n}", left, top, first, last, whole

    def captions(self, clips: list[dict], texts: dict[str, str], under: str, step: int) -> str:
        """Texts that follow each other, as one row of pictures. Each of them by itself would take as long as a video does."""
        from PIL import Image
        places, end = [], self.frames(self.end - self.begin)
        for clip in clips:
            with Image.open(texts[clip["id"]]) as opened:
                words = opened.convert("RGBA")
            k = self.q * clip.get("drawn", 1) * clip["s"]
            words = words.resize((max(1, round(words.width * k)), max(1, round(words.height * k))), Image.Resampling.LANCZOS) if abs(k - 1) > 1e-3 else words
            if clip.get("flip"):
                words = words.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            places.append((round(clip["x"] * self.w - words.width / 2), round(clip["y"] * self.h - words.height / 2), words, max(0, self.frames(clip["start"] - self.begin)), min(end, self.frames(clip["start"] + clip["len"] - self.begin))))
        left, top = max(0, min(p[0] for p in places)), max(0, min(p[1] for p in places))
        right, low = min(self.w, max(p[0] + p[2].width for p in places)), min(self.h, max(p[1] + p[2].height for p in places))
        size = max(2, right - left), max(2, low - top)
        folder = Path(next(iter(texts.values()))).parent
        blank = folder / f"none {self.part} {step}.png"
        Image.new("RGBA", size).save(blank)
        lines, at = ["ffconcat version 1.0"], 0

        def add(path: Path, count: int) -> None:
            lines.extend([f"file '{path.as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) * 2)}'", f"duration {count / self.fps:.6f}"])
        for i, (x, y, words, first, last) in enumerate(places):
            if last <= first:
                continue
            if first > at:
                add(blank, first - at)
            whole = Image.new("RGBA", size)
            whole.paste(words, (x - left, y - top))
            whole.save(line := folder / f"line {self.part} {step} {i}.png", compress_level=1)
            add(line, last - max(first, at))
            at = last
        add(blank, 1)
        lines.append(f"file '{blank.as_posix().replace(chr(39), chr(39) + chr(92) + chr(39) * 2)}'")
        listed = folder / f"lines {self.part} {step}.txt"
        listed.write_text("\n".join(lines), "utf-8")
        n = self.source("-f", "concat", "-safe", "0", "-i", str(listed))
        self.filters.append(f"[{n}:v:0]fps={number(self.fps)}:start_time=0,format=gbrap,scale=out_color_matrix=bt709,format=yuva444p[c{step}]")
        self.filters.append(f"[{under}][c{step}]overlay={left}:{top}:eof_action=pass[v{step}]")
        return f"v{step}"

    def pictures(self, texts: dict[str, str], back: str) -> str:
        """All of them, laid over each other."""
        fps, count = number(self.fps), self.frames(self.end - self.begin)
        seen = sorted((c for c in self.project["clips"] if c["row"] >= 0 and c["kind"] != "sound" and not c.get("hidden")), key=lambda c: (c["row"], c["start"]))
        main = [c for c in seen if c["row"] == 0]
        # The main row, one clip after the other, is joined end to end: much quicker than laying each over the last.
        parts, at, place, turns = [], 0, 0, self.joins()

        def halves(label: str, long: int, cut: int) -> tuple[list, list]:
            """One part as two. Only the pictures in a transition go through it: it works in other colors than a video has."""
            if not 0 < cut < long:
                return ([(label, long)], []) if cut else ([], [(label, long)])
            self.filters.append(f"[{label}]split[{label}a][{label}b];[{label}a]trim=end_frame={cut},setpts=N/({fps}*TB)[{label}c];[{label}b]trim=start_frame={cut},setpts=N/({fps}*TB)[{label}d]")
            return [(f"{label}c", cut)], [(f"{label}d", long - cut)]
        for i, clip in enumerate(main):
            half, how = turns.get(clip["id"], (0, ""))
            tail = turns.get(main[i + 1]["id"], (0, ""))[0] if i + 1 < len(main) else 0
            if not (one := self.picture(self.longer(clip, half, tail), texts)):
                if not half and not tail:
                    continue
                self.filters.append(f"color=c={back}:s={self.w}x{self.h}:r={fps},format=yuv420p[p_{place}]")        # out of sight, but its turn still counts
                one = f"p_{place}", 0, 0, self.frames(clip["start"] - half), self.frames(clip["start"] + clip["len"] + tail), True
            label, left, top, first, last, whole = one
            if first > at:
                self.filters.append(f"color=c={back}:s={self.w}x{self.h}:r={fps}:d={(first - at) / self.fps:.6f},format=yuv420p,trim=end_frame={first - at},setsar=1[g{place}]")
                parts.append((f"g{place}", first - at))
                place += 1
            if whole:
                self.filters.append(f"[{label}]setpts=PTS-STARTPTS,format=yuv420p,trim=end_frame={last - first},setsar=1[m{place}]")
            else:
                self.filters.append(f"[{label}]setpts=PTS-STARTPTS[l{place}]")
                self.filters.append(f"color=c={back}:s={self.w}x{self.h}:r={fps}:d={(last - first) / self.fps + 0.1:.6f},format=yuv420p[b{place}]")
                self.filters.append(f"[b{place}][l{place}]overlay={left}:{top}:shortest=0:eof_action=repeat,trim=end_frame={last - first},setsar=1[m{place}]")
            mine = [(f"m{place}", last - first)]
            if half and parts:
                both, before = at - first, parts.pop()
                kept, going = halves(*before, before[1] - both)
                coming, mine = halves(*mine[0], both)
                same = f"setpts=N/({fps}*TB),fps={fps},settb=1/90000"
                self.filters.append(f"[{going[0][0]}]{same}[xa{place}];[{coming[0][0]}]{same}[xb{place}];[xa{place}][xb{place}]xfade=transition={TURNS[how]}:duration={both / self.fps:.6f}:offset=0,trim=end_frame={both},format=yuv420p,setsar=1[x{place}]")
                parts += [*kept, (f"x{place}", both)]
            parts += mine
            place, at = place + 1, last
        if at < count:
            self.filters.append(f"color=c={back}:s={self.w}x{self.h}:r={fps}:d={(count - at) / self.fps:.6f},format=yuv420p,trim=end_frame={count - at},setsar=1[g{place}]")
            parts.append((f"g{place}", count - at))
        self.filters.append("".join(f"[{p}]" for p, _ in parts) + f"concat=n={len(parts)}:v=1:a=0,setpts=N/({fps}*TB)[v0]")
        now, step = "v0", 0
        above = [c for c in seen if c["row"] > 0]
        for row in sorted({c["row"] for c in above}):
            if row in (rows_of_lines(self.project, texts) if self.rows is None else self.rows):
                step += 1
                now = self.captions([c for c in above if c["row"] == row], texts, now, step)
                above = [c for c in above if c["row"] != row]
        for clip in above:
            if not (one := self.picture(clip, texts)):
                continue
            label, left, top, first, last, _ = one
            step += 1
            self.filters.append(f"[{now}][{label}]overlay={left}:{top}:eof_action=repeat:enable='between(t,{number((first - 0.5) / self.fps)},{number((last - 0.5) / self.fps)})'[v{step}]")
            now = f"v{step}"
        for start, long in getattr(self, "flashes", []):
            if start < 0 or start >= count / self.fps:
                continue
            step += 1
            self.filters.append(f"color=c=white:s={self.w}x{self.h}:r={fps}:d={number(long)},format=yuva420p,fade=t=out:st=0:d={number(long)}:alpha=1,setpts=PTS+{number(start)}/TB[f{step}]")
            self.filters.append(f"[{now}][f{step}]overlay=0:0:eof_action=pass[v{step}]")
            now = f"v{step}"
        self.filters.append(f"[{now}]trim=end_frame={count},setsar=1[picture]")
        return "picture"

    # ---- sound

    def sounds(self, treated: Callable[[str, list[str]], str]) -> str:
        """Every clip that can be heard, mixed. Nothing is made louder or quieter by how many there are."""
        labels, turns = [], self.joins()
        order = [c["id"] for c in sorted((c for c in self.project["clips"] if c["row"] == 0), key=lambda c: c["start"])]
        after = {a: turns[b][0] for a, b in zip(order, order[1:]) if b in turns}
        for clip in self.project["clips"]:
            volume = clip.get("vol", 1)
            if clip["kind"] not in {"video", "sound"} or clip.get("mute") or volume <= 0:
                continue
            about = self.probe(clip["src"])
            rate, into, out = clip.get("speed", 1) or 1, turns.get(clip["id"], (0, ""))[0], after.get(clip["id"], 0)
            lead = min(into, clip.get("in", 0) / rate)               # as much more as there is, to go over into its neighbor with
            tail = max(0.0, min(out, (about.duration - clip.get("in", 0)) / rate - clip["len"]))
            cut = clip["start"], clip["start"] + clip["len"]
            clip = self.longer(clip, lead, tail) if lead or tail else clip
            begin, end = max(clip["start"], self.begin), min(clip["start"] + clip["len"], self.end)
            if not about.audio or end - begin < 0.005:
                continue
            path = treated(clip["src"], clip.get("effects") or [])
            speed, inside, long = clip.get("speed", 1) or 1, begin - clip["start"], end - begin
            n = self.source("-ss", number(clip.get("in", 0) + inside * speed), "-t", number(long * speed), "-vn", "-i", path)
            steps = ["aresample=48000:async=1:first_pts=0", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
            if speed != 1:
                if clip.get("pitch"):               # the pitch goes along with the speed
                    steps += [f"asetrate={round(48000 * speed)}", "aresample=48000"]
                else:
                    left = speed
                    while left < 0.5:
                        steps.append("atempo=0.5")
                        left /= 0.5
                    while left > 2:
                        steps.append("atempo=2")
                        left /= 2
                    steps.append(f"atempo={number(left)}")
            if volume != 1:
                steps.append(f"volume={number(volume)}")
            if len(hush := clip.get("hush") or []) > 1:
                level = path_of([{"t": t, "v": v} for t, v in hush], "v", 1, f"(t+{number(inside)})")
                steps.append(f"asetnsamples=512:p=0,volume='{level}':eval=frame")
            short = min(0.004, long / 4)            # so a cut never clicks
            fade_in, fade_out = clip.get("soundIn", 0), clip.get("soundOut", 0)
            if into:
                gone = begin - (cut[0] - into)               # a fade can't begin before the sound does, so its volume is worked out instead
                steps.append(f"asetnsamples=256:p=0,volume='clip((t+{number(max(0.0, gone))})/{number(2 * into)},0,1)':eval=frame" if gone > 1e-4 else f"afade=t=in:st=0:d={number(2 * into)}")
            if out:
                steps.append(f"afade=t=out:st={number(max(0.0, cut[1] - out - begin))}:d={number(2 * out)}")
            steps.append(f"afade=t=in:st={number(clip.get('lead', 0) - inside)}:d={number(fade_in)}" if fade_in > inside else f"afade=t=in:st=0:d={number(short)}")
            steps.append(f"afade=t=out:st={number(clip['len'] - clip.get('tail', 0) - fade_out - inside)}:d={number(fade_out)}" if fade_out else f"afade=t=out:st={number(long - short)}:d={number(short)}")
            steps += [f"apad=whole_dur={number(long)}", f"atrim=end={number(long)}", "asetpts=N/SR/TB"]
            if (delay := round((begin - self.begin) * 48000)) > 0:
                steps.append(f"adelay={delay}S:all=1")
            self.filters.append(f"[{n}:a:0]{','.join(steps)}[a{n}]")
            labels.append(f"[a{n}]")
        whole = number(self.end - self.begin)
        if not labels:
            self.filters.append(f"anullsrc=r=48000:cl=stereo,atrim=end={whole}[sound]")
        else:
            mix = f"amix=inputs={len(labels)}:normalize=0:dropout_transition=0:duration=longest," if len(labels) > 1 else ""
            self.filters.append("".join(labels) + f"{mix}apad=whole_dur={whole},atrim=end={whole},alimiter=limit=0.98:level=disabled:latency=1[sound]")
        return "sound"


def length(project: dict) -> float:
    """Until the last picture. Music that runs on past it is cut off."""
    seen = [c for c in project["clips"] if c["row"] >= 0] or project["clips"]
    return max((c["start"] + c["len"] for c in seen), default=0)


def rows_of_lines(project: dict, texts: dict[str, str]) -> set[int]:
    """The rows with nothing but texts that stay as they are, such as captions."""
    rows: dict[int, list[bool]] = {}
    for c in project["clips"]:
        if c["row"] > 0 and c["kind"] != "sound" and not c.get("hidden"):
            rows.setdefault(c["row"], []).append(c["kind"] == "text" and not (c.get("keys") or c.get("fx") or c.get("fadeIn") or c.get("fadeOut") or c.get("blur")) and c.get("o", 1) == 1 and c["r"] % 360 == 0 and bool(texts.get(c["id"])))
    return {row for row, still in rows.items() if len(still) > 3 and all(still)}


def parts(project: dict, end: float) -> list[tuple[int, int]]:
    """Where a project with many clips can be taken apart, in pictures: at cuts where nothing goes on that would look any different. What's made of the
    parts is the same, picture for picture, but not every video is open from the beginning to the end."""
    fps = project["fps"]
    at = lambda t: round(t * fps)                                      # noqa: E731
    seen = [c for c in project["clips"] if c["row"] >= 0 and c["kind"] != "sound" and not c.get("hidden")]
    films = [at(c["start"]) for c in seen if c["kind"] == "video"]
    if len(films) <= MANY:
        return [(0, at(end))]

    def clean(cut: int) -> bool:
        for c in seen:
            first, last = at(c["start"]), at(c["start"] + c["len"])
            if (at(c["start"] - cut / fps), at(c["start"] + c["len"] - cut / fps)) != (first - cut, last - cut):
                return False
            if first < cut < last and (c["kind"] == "video" or c.get("fadeIn") or c.get("fadeOut")):
                return False
            if any(f["do"] == "flash" and at(c["start"] + f["t"]) - 1 < cut < at(c["start"] + f["t"] + f["d"]) + 1 for f in c.get("fx") or []):
                return False
        return True
    found, begun = [], 0
    for clip in sorted((c for c in seen if c["row"] == 0), key=lambda c: c["start"]):
        cut = at(clip["start"])
        if begun < cut < at(end) and sum(begun <= f < cut for f in films) >= MANY and not (clip.get("tr") or {}).get("do") in TURNS and clean(cut):
            found.append((begun, cut))
            begun = cut
    return [*found, (begun, at(end))]


def _run(graph: Graph, args: list[str], progress, cancel, frames: int = 0) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        script = Path(tmp, "graph.txt")             # too long for a command line, on Windows above all
        script.write_text(";\n".join(graph.filters), "utf-8")
        media.run([*graph.inputs, "-/filter_complex" if media.newer() else "-filter_complex_script", str(script), *args], graph.end - graph.begin, progress, cancel, frames)


def make_video(project: dict, target: Path, texts: dict[str, str], treated, height: int, progress=None,
               cancel: threading.Event | None = None, begin: float = 0, end: float | None = None, good: bool = True, steps: int = 0) -> None:
    end = length(project) if end is None else end
    if end - begin < 1 / project["fps"]:
        raise Problem("There's nothing on the timeline yet.")

    fps, back = project["fps"], project.get("back", "black").replace("#", "0x")
    pieces, rows = parts(project, end) if not begin else [], rows_of_lines(project, texts)
    sound_args = ["-c:a", "aac", "-b:a", ("320k", "192k", "128k")[steps]]
    colors = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]

    def go(codec: list[str]) -> None:
        quick = bool(chip) and codec is chip
        seen = [*media.smaller(codec, steps), *colors, "-r", number(fps)]
        if len(pieces) < 2:
            graph = Graph(project, height, fps, begin, end, quick)
            picture, sound = graph.pictures(texts, back), graph.sounds(treated)
            return _run(graph, ["-map", f"[{picture}]", "-map", f"[{sound}]", *seen, *sound_args, "-movflags", "+faststart", str(target)], progress, cancel, round((end - begin) * fps))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=target.parent, prefix=".t-studio-") as tmp:
            done, stop, known = [0.0] * len(pieces), threading.Event(), {}

            class Either:                       # told to stop, or another part went wrong
                is_set = staticmethod(lambda: stop.is_set() or bool(cancel and cancel.is_set()))

            def picture_of(i: int) -> None:
                first, last = pieces[i]
                from_, to = first / fps, last / fps
                clips = [{**c, "start": c["start"] - from_} for c in project["clips"] if c["kind"] != "sound" and c["start"] < to and c["start"] + c["len"] > from_]
                graph = Graph({**project, "clips": clips}, height, fps, 0, to - from_, quick, i, rows)
                graph.known = known

                def told(part: float) -> None:
                    done[i] = part * (last - first)
                    if progress:
                        progress(min(1.0, sum(done) / pieces[-1][1]))
                _run(graph, ["-map", f"[{graph.pictures(texts, back)}]", *seen, str(Path(tmp, f"{i}.mp4"))], told, Either, last - first)

            def sound_of() -> None:
                graph = Graph(project, height, fps, begin, end)
                graph.known = known
                _run(graph, ["-map", f"[{graph.sounds(treated)}]", *sound_args, str(Path(tmp, "sound.m4a"))], None, Either)

            def careful(what: Callable, *given) -> None:
                try:
                    what(*given)
                except BaseException:
                    stop.set()
                    raise
            # Two at once: a video chip has time left while the processor draws, and takes three at least, of which Clips may be using one.
            with ThreadPoolExecutor(2 if quick or (os.cpu_count() or 1) >= 8 else 1) as few, ThreadPoolExecutor(1) as beside:
                jobs = [beside.submit(careful, sound_of), *(few.submit(careful, picture_of, i) for i in range(len(pieces)))]
            failed = [e for job in jobs if (e := job.exception())]
            if failed:
                raise next((e for e in failed if not isinstance(e, media.Cancelled)), failed[0])
            listed = Path(tmp, "all.txt")
            listed.write_text("ffconcat version 1.0\n" + "".join(f"file {i}.mp4\nduration {(last - first) / fps:.9f}\n" for i, (first, last) in enumerate(pieces)), "utf-8")
            media.run(["-f", "concat", "-i", str(listed), "-i", str(Path(tmp, "sound.m4a")), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", *colors, "-movflags", "+faststart", str(target)], cancel=cancel)
    if chip := media.chip():
        try:
            return go(chip)
        except Problem:
            pass                                    # chips have limits: do it the usual way
    go(media.video_args(good))


def make_gif(project: dict, target: Path, texts, treated, height: int, progress=None, cancel=None) -> None:
    fps = min(20, project["fps"])
    graph = Graph(project, min(height, 480), project["fps"], 0, length(project))
    picture = graph.pictures(texts, project.get("back", "black").replace("#", "0x"))
    graph.filters.append(f"[{picture}]fps={fps},split[x][y]")
    graph.filters.append("[x]palettegen=stats_mode=diff[colors]")
    graph.filters.append("[y][colors]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle[out]")
    _run(graph, ["-map", "[out]", str(target)], progress, cancel)


SOUND_ARGS = {"mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"], "wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac", "-sample_fmt", "s16"],
              "m4a": ["-c:a", "aac", "-b:a", "320k"]}


def make_sound(project: dict, target: Path, treated, progress=None, cancel=None, steps: int = 0) -> None:
    graph = Graph(project, project["h"], project["fps"], 0, length(project))
    if graph.end <= 0:
        raise Problem("There's nothing on the timeline yet.")
    sound = graph.sounds(treated)
    _run(graph, ["-map", f"[{sound}]", *[("320k", "192k", "128k")[steps] if a == "320k" else a for a in SOUND_ARGS[target.suffix.lstrip(".")]], str(target)], progress, cancel)


def small_frames(project: dict, texts: dict[str, str], above: int, begin: float, end: float, width: int, fps: float) -> bytes:
    """What's under a clip, small and gray, for the page to follow something in."""
    under = {**project, "clips": [{**c, "tr": None} for c in project["clips"] if c["kind"] in {"video", "picture"} and 0 <= c["row"] < above]}
    graph = Graph(under, even(width * project["h"] / project["w"]), project["fps"], begin, end)
    picture = graph.pictures(texts, "black")
    graph.filters.append(f"[{picture}]fps={number(fps)},scale={width}:{even(width * project['h'] / project['w'])},format=gray[small]")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        made = Path(tmp, "small.raw")
        _run(graph, ["-map", "[small]", "-f", "rawvideo", str(made)], None, None)
        return made.read_bytes()


# ---------------------------------------------------------------- changes to a sound, made once and kept

EFFECTS = {
    "clean": "highpass=f=70,afftdn=nr=18:nf=-32:tn=1",
    "even": "dynaudnorm=f=250:g=15:p=0.9:m=8",
    "bass": "bass=g=9:f=95,alimiter=limit=0.97:level=disabled",
    "treble": "treble=g=7:f=5000,alimiter=limit=0.97:level=disabled",
    "echo": "aecho=0.8:0.75:140|280:0.35|0.2",
    "muffle": "lowpass=f=700",
    "phone": "highpass=f=350,lowpass=f=3200,acompressor=ratio=6:threshold=0.05,volume=1.5",
    "lower": "aresample=48000,asetrate=40363,aresample=48000,atempo=1.189207",
    "higher": "aresample=48000,asetrate=57082,aresample=48000,atempo=0.840896",
}


def treat(source: str, effects: list[str]) -> str:
    """The sound of a file with effects on it, as long as the file itself."""
    wanted = [e for e in EFFECTS if e in effects]
    if not wanted:
        return source
    chain = ",".join(EFFECTS[e] for e in wanted)

    def make(target: Path) -> None:
        media.run(["-i", source, "-map", "0:a:0", "-af", f"{chain},aresample=48000", "-ac", "2", "-t", number(media.probe(source).duration), "-c:a", "flac", "-sample_fmt", "s16", str(target)])
    return str(media.cached(Path(source), "sound 2 " + chain, "flac", make))
