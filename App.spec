# The packaging recipe for Mac, Windows (and Linux, for testing). Used by the build scripts.
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

here = Path(SPECPATH)
sys.path.insert(0, str(here))
import media
from updater import IDENTIFIER, NAME, WINDOWS

BUILD = int(os.environ.get("GITHUB_RUN_NUMBER", 0))   # 0 when built by hand: such a copy never replaces itself

# ffmpeg goes in under a plain name, where media.tool() looks for it.
tools = here / ".build" / "tools"
tools.mkdir(parents=True, exist_ok=True)
stamp = tools.parent / "build.json"
stamp.write_text(json.dumps({"build": BUILD}))
binaries = []
for name, source in {"ffmpeg": media.tool()}.items():
    copy = tools / (name + media.EXE)
    shutil.copy2(source, copy)
    copy.chmod(0o755)
    binaries.append((str(copy), "bin"))
data, hidden, leave_out = [], ["pystray._win32"] if WINDOWS else [], [] if WINDOWS else ["PIL"]

pages = [p for p in here.iterdir() if p.suffix in {".html", ".css", ".js"} or p.name in {"about.json", "suite.json", "icon.png"}]
analysis = Analysis(
    [str(here / "app.py")],
    pathex=[str(here)],
    binaries=binaries,
    datas=[*((str(p), ".") for p in pages), (str(stamp), "."), *data],
    hiddenimports=hidden,
    excludes=["imageio_ffmpeg", "deno", "tkinter", "numpy", *leave_out],
)
pyz = PYZ(analysis.pure)
options = dict(name=NAME, console=False, upx=False, icon=str(here / ("icon.icns" if sys.platform == "darwin" else "icon.ico")))

if sys.platform == "win32":
    exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, **options)
else:
    exe = EXE(pyz, analysis.scripts, exclude_binaries=True, **options)
    folder = COLLECT(exe, analysis.binaries, analysis.datas, name=NAME, upx=False)
    if sys.platform == "darwin":
        app = BUNDLE(folder, name=f"{NAME}.app", icon=str(here / "icon.icns"), version=f"1.{BUILD}",
                     bundle_identifier=IDENTIFIER,
                     info_plist={"NSHighResolutionCapable": True, "NSRequiresAquaSystemAppearance": False})
