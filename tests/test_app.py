"""Run with:  python tests/test_app.py"""
import os, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp()); os.environ["SUITE_FOLDER"], os.environ["SUITE_HOME"] = str(tmp / "shared"), str(tmp / "home")
import json, urllib.error, urllib.request
import app as program, media, shell

bad = []
def check(name, fn):
    try: print("ok  ", name, "|", fn() or "")
    except Exception: bad.append(name); print("FAIL", name); traceback.print_exc()
def made(name, *args): media.run([*args, str(tmp / name)]); return tmp / name

def door():
    """Only this page gets in, only by its secret address, and only for what it may ask."""
    mounts = program.make(None); url = shell.serve(mounts); port = url.split("/")[2]
    def code(address, data=None, **headers):
        try: return urllib.request.urlopen(urllib.request.Request(address, data, headers), timeout=10).status
        except urllib.error.HTTPError as e: return e.code
    assert code(url) == 200 and code(f"http://{port}/") == 404 and code(f"http://{port}/wrong/") == 404
    assert code(url, None, Host="evil.example") == 404 and code(url + "do/poll", b"[-1]", Origin="http://evil.example") == 404
    assert code(url + "do/close", b"[]") == 404 and code(url + "app.py") == 404 and code(url + "file/nothing") == 404
    assert code(url + "do/poll", b"[-1]") == 200; mounts[""].close(); return "closed to everything else"
check("the way in", door)
def finds():
    home = tmp / "home"; (home / "Videos/Clips/Game").mkdir(parents=True); made("home/Videos/Clips/Game/One.mp4", "-f", "lavfi", "-i", "testsrc2=s=64x64:d=1"); (home / "Videos/Clips/Game/notes.txt").write_text("x")
    a = program.Library(None); a.now.set(); end = time.time() + 10
    while not a.files and time.time() < end: time.sleep(0.05)
    assert [f.name for f in a.files] == ["One"], a.files; v = a.view()["files"][0]; a.rename(v["path"], "Two: <b>"); time.sleep(0.5); assert (home / "Videos/Clips/Game/Two b.mp4").exists()
    try: a.rename("/etc/hosts", "x"); raise AssertionError("renamed something it hadn't shown")
    except shell.Problem: a.close(); return "found and renamed"
check("files", finds)
import background
check("keys", lambda: [background.parts(k) for k in ("Ctrl+Alt+L", "F9", "Alt+F10")] == [(3, 76), (0, 120), (1, 121)] or 1 / 0)

print("FAILED: " + ", ".join(bad) if bad else "All good"); sys.stdout.flush(); os._exit(bool(bad))
