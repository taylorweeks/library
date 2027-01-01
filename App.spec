# The packaging recipe for Mac, Windows (and Linux, for testing). Used by the build scripts.
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import zipfile
import zlib
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

here = Path(SPECPATH)
sys.path.insert(0, str(here))
import ffmpeg
from updater import ABOUT, IDENTIFIER, KEPT, NAME, WINDOWS

BUILD = int(os.environ.get("TRY_BUILD") or os.environ.get("GITHUB_RUN_NUMBER", 0))   # 0 when built by hand: such a copy never replaces itself

# ffmpeg goes in under a plain name, where ffmpeg.tool() looks for it.
tools = here / ".build" / "tools"
tools.mkdir(parents=True, exist_ok=True)
stamp = tools.parent / "build.json"
binaries, inside, told = [], [], {"build": BUILD}


def bring(name, source):
    """One of the big tools. On Windows, where the app is one file that unpacks itself each time it starts, they're packed into it in a way
    that isn't unpacked then: updater.kept_tool does that, once."""
    copy = tools / (name + (".exe" if WINDOWS else ""))
    shutil.copy2(source, copy)
    copy.chmod(0o755)
    if not WINDOWS:
        return binaries.append((str(copy), "bin"))
    data, packed = copy.read_bytes(), tools / f"{name}.packed"
    packed.write_bytes(zlib.compress(data, 6))
    told[name] = [hashlib.sha256(data).hexdigest()[:12], len(data)]
    inside.append(f"{packed},10,{name.upper()}")       # 10: just data


bring("ffmpeg", ffmpeg.tool())
if sys.platform == "darwin":          # the part that films, in Apple's own language
    import subprocess
    helper = tools / "mac-helper"
    subprocess.run(["swiftc", "-O", "-target", f"{os.uname().machine}-apple-macos13.0", str(here / "helper.swift"), "-o", str(helper)], check=True)
    binaries.append((str(helper), "bin"))
bring("deno", ffmpeg.tool("deno"))
stamp.write_text(json.dumps(told))       # (again below, when all of it is known)
# A newer downloader may use parts of Python that today's doesn't, so bring them all.
skip = {"antigravity", "this", "idlelib", "tkinter", "turtle", "turtledemo", "lib2to3", "ensurepip", "test"}
hidden = ["yt_dlp", "yt_dlp_ejs", "yt_dlp_ejs.yt.solver", *collect_submodules("mutagen"),
          *(m for m in sorted(sys.stdlib_module_names) if not m.startswith("_") and m not in skip and importlib.util.find_spec(m))]
data, leave_out = copy_metadata("yt-dlp"), [] if WINDOWS else ["pystray"]
hidden += ["pillow_heif", "numpy", "onnxruntime", "pywhispercpp.model", "_pywhispercpp", *(["pystray._win32", "pyaudiowpatch"] if WINDOWS else [])]

pages = [p for p in here.iterdir() if p.suffix in {".html", ".css", ".js", ".woff2"} or p.name in {"about.json", "suite.json", "keys.json", "icon.png", "inter-license.txt"}]
analysis = Analysis(
    [str(here / "app.py")],
    pathex=[str(here)],
    binaries=binaries,
    datas=[*((str(p), ".") for p in pages), (str(stamp), "."), *data],
    hiddenimports=hidden,
    excludes=["imageio_ffmpeg", "deno", "tkinter", *([] if ABOUT["id"] == "studio" else ["numpy"]), *leave_out],
)
if WINDOWS:                            # what's only needed now and then (updater.seldom)
    big = lambda entry: entry[0].replace("\\", "/").split("/")[0].lower().startswith(("onnxruntime", "numpy", "libx265", "libheif", "libde265"))      # noqa: E731
    with zipfile.ZipFile(tools / "seldom.packed", "w", zipfile.ZIP_DEFLATED) as packed:
        for name, source, _ in sorted(e for e in [*analysis.binaries, *analysis.datas] if big(e)):
            packed.write(source, name)
    analysis.binaries, analysis.datas = [e for e in analysis.binaries if not big(e)], [e for e in analysis.datas if not big(e)]
    told["seldom"] = [hashlib.sha256((tools / "seldom.packed").read_bytes()).hexdigest()[:12], 0]
    inside.append(f"{tools / 'seldom.packed'},10,SELDOM")
stamp.write_text(json.dumps(told))
pyz = PYZ(analysis.pure)
options = dict(name=NAME if WINDOWS else KEPT, console=False, upx=False, icon=str(here / ("icon.icns" if sys.platform == "darwin" else "icon.ico")))

if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo
    said = {"FileDescription": NAME, "ProductName": NAME, "CompanyName": "Taylor Weeks", "FileVersion": f"1.{BUILD}", "ProductVersion": f"1.{BUILD}"}   # what the taskbar and the Task Manager call it
    version = VSVersionInfo(ffi=FixedFileInfo(filevers=(1, BUILD, 0, 0), prodvers=(1, BUILD, 0, 0)),
                            kids=[StringFileInfo([StringTable("040904B0", [StringStruct(*one) for one in said.items()])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])
    exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, version=version, resources=inside, **options)
else:
    exe = EXE(pyz, analysis.scripts, exclude_binaries=True, **options)
    folder = COLLECT(exe, analysis.binaries, analysis.datas, name=KEPT, upx=False)
    if sys.platform == "darwin":
        app = BUNDLE(folder, name=f"{KEPT}.app", icon=str(here / "icon.icns"), version=f"1.{BUILD}",
                     bundle_identifier=IDENTIFIER,
                     info_plist={"CFBundleName": NAME, "CFBundleDisplayName": NAME, "NSHighResolutionCapable": True, "NSRequiresAquaSystemAppearance": False, "LSMinimumSystemVersion": "13.0",
                                 "NSCameraUsageDescription": "Your camera is recorded when you choose that.",
                                 "NSMicrophoneUsageDescription": "Your voice is recorded when you turn that on."})
