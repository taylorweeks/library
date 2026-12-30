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
def together():
    """Each app gets its own place, files go where they belong, and there's one light or dark for all."""
    mounts = program.make(None); studio = mounts[""]; rooms = studio.rooms; assert len(rooms) == 8 and all(r.home is studio for r in rooms.values())
    film, song, face = made("a.mp4", "-f", "lavfi", "-i", "testsrc2=s=64x64:d=1"), made("b.mp3", "-f", "lavfi", "-i", "sine=d=1"), made("c.png", "-f", "lavfi", "-i", "color=red:s=32x32", "-frames:v", "1")
    studio.arrive([str(face)]); assert studio.room == "photo-editor" and rooms["photo-editor"].arrivals; studio.arrive([str(film)]); assert studio.room == "video-editor" and rooms["video-editor"].arrivals
    studio.enter("tag-editor"); studio.arrive([str(song)], {"how": "dropped"}); assert rooms["tag-editor"].songs and studio.room == "tag-editor"
    shell.link(film); assert rooms["library"].send("shrinker", [str(film)]) and studio.room == "shrinker" and rooms["shrinker"].items
    rooms["photo-editor"].set_theme("light"); assert {r.theme for r in rooms.values()} == {"light"} == {studio.theme}
    rooms["shrinker"].busy(True); assert studio.view()["busy"] == ("shrinker",) and not studio.may_renew(); rooms["shrinker"].busy(False); assert not studio.view()["busy"]
    rooms["clip-recorder"].options["folder"] = str(tmp / "elsewhere"); assert str(tmp / "elsewhere") in [f["path"] for f in rooms["video-editor"].pool.folders()] and tmp / "elsewhere" in rooms["library"].standard()
    studio.close(); assert all(getattr(r, "finished", True) for r in rooms.values()); return ", ".join(rooms)
check("all in one", together)
def comes_along():
    """Settings and projects of the separate apps are there the first time, and stay where they were."""
    data = tmp / "data" / "Studio"; old = data.with_name("Video Editor"); (old / "projects").mkdir(parents=True); (old / "projects/x.json").write_text("{}"); (old / "settings.json").write_text(json.dumps({"format": "gif"}))
    mounts = program.make(data); studio = mounts[""]; assert studio.rooms["video-editor"].options["format"] == "gif" and (data / "video-editor/projects/x.json").exists() and (old / "projects/x.json").exists()
    assert not studio.rooms["clip-recorder"].recorder.on, "it films without being asked"; studio.close()
    (old / "settings.json").write_text(json.dumps({"format": "mp3"})); studio = program.make(data)[""]; assert studio.rooms["video-editor"].options["format"] == "gif"; studio.close(); return "once"
check("what was there comes along", comes_along)

print("FAILED: " + ", ".join(bad) if bad else "All good"); sys.stdout.flush(); os._exit(bool(bad))
