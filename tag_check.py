"""The Tag Editor's own check, from its app.py."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import media
import shell
import tagging
from tagapp import TagEditor


def check(app: TagEditor, folder: Path, wait: Any, lines: list[str]) -> None:
    """The built app changes a real song in its window."""
    song = folder / ("&lt;b&gt;song.mp3" if shell.WINDOWS else "<b>song.mp3")
    media.run(["-f", "lavfi", "-i", "sine=d=1", str(song)], cancel=threading.Event())
    app.arrive([str(song)])
    wait("document.querySelectorAll('#songs tr').length === 1", "show a song")
    wait("(document.querySelector('#songs tr').click(), !document.getElementById('f-title').disabled)", "select it")
    app.window.evaluate_js("(() => { const f = document.getElementById('f-title'); f.value = 'Bj\\u00f6rk & <i>co</i>'; f.dispatchEvent(new Event('change')); })()")
    wait("document.querySelector('#songs tr').textContent.includes('Bj\\u00f6rk & <i>co</i>')", "save a title")
    if tagging.read(song)["title"] != "Bj\u00f6rk & <i>co</i>":
        raise RuntimeError("the title isn't in the file")
    lines.append("OK  saves tags")
    app.window.evaluate_js("document.querySelector('#songs button').click()")
    wait("!document.querySelector('#songs tr')", "take a song off the list")
    if not song.exists():
        raise RuntimeError("the file went with it")
