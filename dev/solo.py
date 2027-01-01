"""One screen of T-Studio by itself, as a page for a browser: `python dev/solo.py video-editor --serve FOLDER` prints its address. For the hands-on tests.
All of T-Studio is behind it, as in the real window."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import shell

id = sys.argv.pop(1)


def make(folder):
    rooms = app.make(folder)
    return rooms if id == "studio" else rooms | {"": rooms[id]}


shell.main(make, lambda *_: None)
