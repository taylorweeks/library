"""One screen of T-Studio by itself, as a page for a browser: `python dev/solo.py video-editor --serve FOLDER` prints its address. For the hands-on tests."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import shell

id = sys.argv.pop(1)
module = importlib.import_module({"studio": "app", "tag-editor": "tagapp"}.get(id, id.replace("-", "_")))


def make(folder):
    if id == "tag-editor":
        return {"": module.TagEditor(folder)}
    mounts = module.make(folder)
    if id != "studio":
        mounts[""].SCREEN = f"{id}.html"
    return mounts


shell.main(make, lambda *_: None)
