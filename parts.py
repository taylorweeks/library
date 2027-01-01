"""Parts that are too big to come with the app: each is downloaded the first time it's wanted, checked, and kept. They work on this
computer from then on, without the internet."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any, Callable

import shell
import updater

PARTS = {
    "captions": ("ggml-base.bin", "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin", "sha1", "465707469ff3a37a2b9b8d8f89f2f99de7299dac", 148),
    "cutout": ("isnet-general-use.onnx", "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx", "sha256",
               "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a", 179),
    "filming": ("ffmpeg-7.1.whl", "https://files.pythonhosted.org/packages/2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl", "sha256",
                "02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a", 31),
}
_turn = threading.Lock()


def place(name: str) -> Path:
    return shell.shared() / "parts" / PARTS[name][0]


def have(name: str) -> bool:
    return place(name).is_file()


def size(name: str) -> int:
    return PARTS[name][4]


def get(name: str, progress: Callable[[float], None] = lambda f: None) -> Path:
    target = place(name)
    with _turn:
        if target.is_file():
            return target
        _, address, way, wanted, megabytes = PARTS[name]
        target.parent.mkdir(parents=True, exist_ok=True)
        fresh, found, done = target.with_suffix(".new"), hashlib.new(way), 0
        try:
            with updater._open(address) as page, fresh.open("wb") as file:
                whole = int(page.headers.get("Content-Length") or megabytes * 1_000_000)
                while data := page.read(1 << 20):
                    file.write(data)
                    found.update(data)
                    done += len(data)
                    progress(min(1.0, done / whole))
            if found.hexdigest() != wanted:
                raise shell.Problem("The download arrived damaged. Try again.")
            fresh.replace(target)
        except OSError as error:
            raise shell.Problem(f"Couldn't download it. Check the internet connection, then try again. ({getattr(error, 'reason', error)})") from error
        finally:
            fresh.unlink(missing_ok=True)
    return target


def older_ffmpeg(fetch: bool = False) -> Path | None:
    """An ffmpeg that can use Nvidia's chip with a driver from 2024 on (551.76), for Windows. The one that comes with the app wants a newer driver."""
    target = place("filming").with_suffix(".exe")
    if fetch and not target.is_file():
        import zipfile
        packed, fresh = get("filming"), target.with_suffix(".new.exe")
        with zipfile.ZipFile(packed) as wheel:
            fresh.write_bytes(wheel.read(next(n for n in wheel.namelist() if n.endswith(".exe"))))
        fresh.replace(target)
        packed.unlink(missing_ok=True)
    return target if target.is_file() else None


# ---------------------------------------------------------------- what they do

_eyes: Any = None


def cut_out(source: Path, target: Path) -> None:
    """The same picture with only what it's a picture of. The rest is see-through."""
    global _eyes
    updater.seldom()
    import numpy as np
    import onnxruntime
    from PIL import Image, ImageChops
    with _turn:
        if _eyes is None:
            _eyes = onnxruntime.InferenceSession(str(place("cutout")), providers=["CPUExecutionProvider"])
    with Image.open(source) as opened:
        picture = opened.convert("RGBA")
    flat = Image.new("RGB", picture.size, "white")
    flat.paste(picture, mask=picture.getchannel("A"))
    seen = np.asarray(flat.resize((1024, 1024), Image.Resampling.LANCZOS), dtype=np.float32)
    seen = (seen / max(float(seen.max()), 1e-6) - 0.5).transpose(2, 0, 1)[None].astype(np.float32)
    found = _eyes.run(None, {_eyes.get_inputs()[0].name: seen})[0][0, 0]
    low, high = float(found.min()), float(found.max())
    if high - low < 0.2:
        raise shell.Problem("It couldn't tell what to keep. Draw around it with Cut out.")
    found = np.clip(((found - low) / (high - low) - 0.04) / 0.92, 0, 1)
    mask = Image.fromarray((found * 255).astype("uint8")).resize(picture.size, Image.Resampling.LANCZOS)
    picture.putalpha(ImageChops.multiply(mask, picture.getchannel("A")))
    picture.save(target, "PNG", compress_level=1)


def words_in(sound: bytes, progress: Callable[[float], None] = lambda f: None, model: Path | None = None) -> list[dict[str, Any]]:
    """What's said in a sound (one channel, 16000 numbers a second), in short lines, and when."""
    import os

    updater.seldom()
    import numpy as np
    from pywhispercpp.model import Model
    heard = np.frombuffer(sound, dtype="<i2").astype(np.float32) / 32768
    if len(heard) < 1600:
        return []
    long = len(heard) / 160                      # in hundredths of a second, as it counts
    reader = Model(str(model or place("captions")), print_progress=False, print_realtime=False, print_timestamps=False, n_threads=max(2, min(8, (os.cpu_count() or 4) - 1)))
    lines = reader.transcribe(heard, new_segment_callback=lambda s: progress(min(1.0, s.t1 / long)), language="auto", token_timestamps=True, max_len=34, split_on_word=True, suppress_blank=True)
    found = []
    for line in lines:
        text = line.text.strip()
        if text and not (text[0] in "[(*\u266a" and text[-1] in "])*\u266a"):       # [Music] and the like
            found.append({"at": line.t0 / 100, "end": min(line.t1, long) / 100, "text": text})
    return found
