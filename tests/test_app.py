"""Run with:  python tests/test_app.py"""
import os, shutil, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp()); os.environ["SUITE_FOLDER"], os.environ["SUITE_HOME"] = str(tmp / "shared"), str(tmp / "home")
import json, urllib.error, urllib.request
import app as program, ffmpeg, media, places, shell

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
    shell.link(film); rooms["library"].send("shrinker", [str(film)]); assert studio.room == "shrinker" and rooms["shrinker"].items
    rooms["photo-editor"].set_theme("light"); assert {r.theme for r in rooms.values()} == {"light"} == {studio.theme}
    rooms["shrinker"].busy(True); assert studio.view()["busy"] == ("shrinker",) and not studio.may_renew(); rooms["shrinker"].busy(False); assert not studio.view()["busy"]
    files, media_ = rooms["library"], rooms["video-editor"].pool; own = tmp / "my sounds"; own.mkdir(); shutil.copy(song, own / "boom.mp3"); media_.take([str(own)]); end = time.time() + 8       # the editor's media is the Library
    while not (got := media_.media(str(own), "", 60))["files"] and time.time() < end: time.sleep(.05)
    assert media_.went == (1, str(own)) and str(own) in files.options["folders"] and [f["title"] for f in got["files"]] == ["boom"] and got["way"][0]["name"] == "my sounds"; home = media_.media("", "", 60); assert home["folders"] == files.shown("", "", 60)["folders"] and [f["name"] for f in home["folders"]][:5] == ["Clips", "Recordings", "Downloaded", "WIP Projects", "Finished Projects"], home["folders"]
    studio.close(); assert all(getattr(r, "finished", True) for r in rooms.values()); return ", ".join(rooms)
check("all in one", together)
def one_list():
    """Folders and files that were only in the video editor's own list go to the Library, once."""
    home, mine = tmp / "before 50", tmp / "my pictures"; mine.mkdir(); (home / "video-editor").mkdir(parents=True); (home / "library").mkdir(); one = mine / "x.png"; one.write_bytes(b"x")
    (home / "video-editor" / "settings.json").write_text(json.dumps({"pool": [str(mine)], "imported": [str(one)], "font": "Georgia"})); studio = program.make(home)[""]; files = studio.rooms["library"]; studio.close()
    assert files.options["folders"] == [str(mine)] and files.options["added"] == [str(one)]; files.options["folders"] = []; files.keep(); studio = program.make(home)[""]; studio.close(); kept = json.loads((home / "video-editor" / "settings.json").read_text())
    assert not studio.rooms["library"].options["folders"] and "pool" not in kept and kept["font"] == "Georgia", kept
check("one list", one_list)
def comes_along():
    """Settings and projects of the separate apps are there the first time, and stay where they were."""
    data = tmp / "data" / "Studio"; old = data.with_name("Video Editor"); (old / "projects").mkdir(parents=True); (old / "projects/x.json").write_text("{}"); (old / "settings.json").write_text(json.dumps({"format": "gif"}))
    mounts = program.make(data); studio = mounts[""]; assert studio.rooms["video-editor"].options["format"] == "gif" and (data / "video-editor/projects/x.json").exists() and (old / "projects/x.json").exists()
    assert not studio.rooms["clip-recorder"].recorder.on, "it films without being asked"; studio.close()
    (old / "settings.json").write_text(json.dumps({"format": "mp3"})); studio = program.make(data)[""]; assert studio.rooms["video-editor"].options["format"] == "gif"; studio.close(); return "once"
check("what was there comes along", comes_along)
def folders():
    """What was saved before goes to its place, projects follow it, and a project can be put down and picked up."""
    home = tmp / "home"; now = time.strftime("%Y-%m-%d %H.%M.%S"); clip = home / "Videos/Clips/A game" / f"A game {now}.mp4"; own = home / "Videos/Clips/Mine/holiday.mp4"
    for f in (clip, own, home / "Videos/Edits/Done.mp4"): f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes((tmp / "a.mp4").read_bytes())
    data = tmp / "data2" / "Studio"; old = data.with_name("Video Editor"); (old / "projects").mkdir(parents=True); (old / "projects/y.json").write_text(json.dumps({"title": "Mine", "data": {"P": {"clips": [{"kind": "video", "row": 0, "src": str(clip)}]}}}))
    studio = program.make(data)[""]; root = home / "Videos/Studio"; there = root / "Clips/A game" / clip.name; video, files = studio.rooms["video-editor"], studio.rooms["library"]
    assert there.is_file() and not clip.exists() and own.is_file() and (root / "Finished Projects/Videos/Done.mp4").is_file(), list(root.rglob("*"))
    got = video.open_project("y"); assert got["data"]["P"]["clips"][0]["src"] == str(there)
    name = video.keep_project("y", "Montage", got["data"]); kept = root / "WIP Projects/Videos/Montage.studio"; assert name == "Montage" and kept.is_file()
    end = time.time() + 15
    while str(kept) not in [f.path for f in files.files] and time.time() < end: files.now.set(); time.sleep(.2)
    files.view(); files.find("", ""); shell.link(kept); files.rename(str(kept), "Better"); assert video.view()["kept"]["y"] == "Better"; shell.link(kept.with_name("Better.studio")); files.resume(str(kept.with_name("Better.studio"))); assert studio.room == "video-editor" and video.arrivals[-1]["kind"] == "project"
    (tmp / "odd.xyz").write_text("x"); (tmp / "face.jfif").write_bytes(media.run(["-i", str(tmp / "c.png"), "-f", "mjpeg", str(tmp / "j.jpg")]) or (tmp / "j.jpg").read_bytes()); files.arrive([str(tmp / "odd.xyz"), str(tmp / "face.jfif")], {"how": "dropped"})
    assert "odd.xyz" in files.refused["text"] and files.options["added"] == [str(tmp / "face.jfif")]
    studio.close(); assert program.make(data)[""].options["gathered"]; return "in one place"
check("folders and projects", folders)
def pictures():
    """Every kind of picture comes out as what it says, and an iPhone's can be read."""
    from PIL import Image; import pillow_heif; pillow_heif.register_heif_opener(); face = tmp / "c.png"; Image.new("RGB", (64, 48), "red").save(tmp / "phone.heic")
    for what, ending in media.PICTURES.items(): media.save_picture(face, tmp / f"out.{ending}", what); assert (tmp / f"out.{ending}").stat().st_size > 40
    assert media.probe(media.showable(tmp / "phone.heic")).width == 64; return ", ".join(media.PICTURES)
check("pictures", pictures)
def turns():
    """A transition doesn't make it longer or shorter, and the sound is there throughout."""
    import render; one = tmp / "t.mp4"; media.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=3", "-f", "lavfi", "-i", "sine=d=3", "-c:v", "libx264", "-c:a", "aac", str(one)]); base = {"kind": "video", "src": str(one), "x": .5, "y": .5, "s": 1, "r": 0, "o": 1, "speed": 1, "vol": 1, "row": 0, "len": 3, "in": 0, "name": "t"}
    for how in render.TURNS: render.make_video({"w": 320, "h": 180, "fps": 30, "clips": [{**base, "id": "a", "start": 0}, {**base, "id": "b", "start": 3, "tr": {"do": how, "d": 1}}, {**base, "id": "c", "kind": "picture", "src": str(tmp / "c.png"), "start": 6, "len": 2, "tr": {"do": how, "d": .5}}]}, tmp / f"{how}.mp4", {}, render.treat, 180); got = media.probe(tmp / f"{how}.mp4"); assert abs(got.duration - 8) < .06 and got.audio, (how, got)
    return ", ".join(render.TURNS)
check("transitions", turns)
def stopping():
    """Stop works at once, also when ffmpeg hangs and says nothing. What fails says why."""
    import engine
    if os.name == "nt": return "not on Windows"
    fake, real = tmp / "hangs", ffmpeg.tool; fake.write_text("#!/bin/sh\nexec sleep 20\n"); fake.chmod(0o755)
    try:
        ffmpeg.tool = lambda name="ffmpeg": str(fake)
        for go in (lambda stop: media.run(["x"], 1, None, stop), lambda stop: engine.run_ffmpeg(["x"], 1, None, "", stop)):
            stop, begun = threading.Event(), time.time(); threading.Timer(.2, stop.set).start()
            try: go(stop); raise AssertionError("it went on")
            except ffmpeg.Cancelled: assert time.time() - begun < 2, time.time() - begun
    finally: ffmpeg.tool = real
    for go, kind_of in ((lambda: media.run(["-i", str(tmp / "nothing.mp4"), str(tmp / "x.mp4")]), shell.Problem), (lambda: engine.run_ffmpeg(["-i", str(tmp / "nothing.mp4"), str(tmp / "x.mp4")], 1, None, "", threading.Event()), engine.ConvertError)):
        try: go(); raise AssertionError("it worked")
        except kind_of as error: assert "No such file" in str(error), error
    return "at once"
check("stopping", stopping)
def logged():
    """What goes wrong is written down, with the time, and never fills the disk."""
    path = tmp / "log.txt"; log = shell.Log(path); print("one\ntwo", file=log); print("half", end="", file=log); print(" and half", file=log); lines = path.read_text().splitlines(); assert [l[20:] for l in lines] == ["one", "two", "half and half"] and lines[0][:2] == "20", lines
    path.write_bytes(b"x" * shell.Log.MOST); print("the last", file=log); assert path.stat().st_size < shell.Log.MOST and path.read_text().endswith("the last\n"); shell.Log(tmp / "no such folder" / "log.txt").write("x"); return "kept short"
check("log", logged)
def montage():
    """Many cuts are exported in parts, which are joined. It's the same as in one go, picture for picture, and a fade only changes the pictures in it."""
    import random, render, subprocess; one, few = tmp / "t.mp4", render.MANY; random.seed(3); keep = media.video_args, media.chip
    def seen(clips, many, name):
        render.MANY = many; render.make_video({"w": 320, "h": 180, "fps": 30, "clips": clips}, tmp / name, {}, render.treat, 180)
        return [line.split(",")[-1].strip() for line in media.output(["-i", str(tmp / name), "-map", "0:v", "-f", "framemd5", "-"]).decode().splitlines() if line[0] != "#"]
    def cuts(**more): return [{"id": f"m{i}", "kind": "video", "src": str(one), "x": .5, "y": .5, "s": 1, "r": 0, "o": 1, "speed": 1, "vol": 1, "row": 0, "start": i * .4, "len": .4, "in": i % 6 * .4, "name": "t", **more.get(f"m{i}", {})} for i in range(20)]
    media.video_args, media.chip = lambda good=True: ["-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p"], lambda: []
    try:
        fade = {"tr": {"do": "fade", "d": .2}}; mixed = cuts(m2=fade, m3=fade, m11=fade, m5={"o": .5}, m7={"speed": 1.5, "s": .7}, m14={"fx": [{"do": "flash", "t": .3, "d": .2}]}); parts = render.parts({"fps": 30, "clips": mixed}, 8)
        assert len(parts) > 1 and seen(mixed, 999, "whole.mp4") == seen(mixed, few, "parts.mp4") and media.probe(tmp / "parts.mp4").audio, parts
        plain, faded = seen(cuts(), 999, "plain.mp4"), seen(cuts(m3=fade), 999, "fade.mp4"); off = [i for i, (x, y) in enumerate(zip(plain, faded)) if x != y]; assert len(plain) == len(faded) == 240 and off and all(32 <= i <= 40 for i in off), off
    finally: render.MANY = few; media.video_args, media.chip = keep
    return f"{len(parts)} parts"
check("a montage", montage)
def shortcuts():
    """Each key does one thing in an editor, and the editor knows everything that Settings offers a key for."""
    import re; root = Path(media.__file__).parent; said = json.loads((root / "keys.json").read_text("utf-8"))
    for app, does in said.items():
        keys = [k for what in does.values() for k in what[1:]]; page = (root / f"{app}.html").read_text("utf-8"); assert len(keys) == len(set(keys)), [k for k in keys if keys.count(k) > 1]
        known = page[page.index('addEventListener("keydown", (e) => {\n  if (busyWithDialog()) return;'):] + (page[page.index("const TOOLS"):][:900] if "const TOOLS" in page else ""); missing = [i for i in does if not re.search(rf'[\s{{,"]{i}[:,"\s]', known)]; assert not missing, (app, missing)
    return f"{sum(map(len, said.values()))} of them"
check("shortcuts", shortcuts)
def on_top():
    """Text and pictures on top are there from their first moment to their last, moving or not, and many captions too."""
    import render; from PIL import Image; base = {"x": .5, "y": .5, "s": 1, "r": 0, "o": 1, "speed": 1, "in": 0, "vol": 1}; Image.new("RGBA", (120, 60), "white").save(tmp / "w.png"); media.run(["-f", "lavfi", "-i", "color=navy:s=320x180:r=30:d=6", str(tmp / "navy.mp4")])
    under = {**base, "id": "a", "kind": "video", "src": str(tmp / "navy.mp4"), "row": 0, "start": 0, "len": 6}; words = lambda i, start, long, **more: {**base, "id": f"t{i}", "kind": "text", "row": 1, "start": start, "len": long, **more}
    keys = [{"t": 0, "x": .5, "y": .5, "s": .4, "r": 0, "e": 1}, {"t": .2, "x": .5, "y": .5, "s": 1, "r": 0, "e": 1}]
    for name, clips in {"still": [words(0, 3, 2)], "moving": [words(0, 3, 2, keys=keys)], "many": [words(i, 1 + i, .5) for i in range(5)]}.items():
        render.make_video({"w": 320, "h": 180, "fps": 30, "clips": [under, *clips]}, tmp / f"top {name}.mp4", {c["id"]: str(tmp / "w.png") for c in clips}, render.treat, 180)
        def white(at): media.run(["-ss", str(at), "-i", str(tmp / f"top {name}.mp4"), "-frames:v", "1", str(tmp / "one.png")]); return Image.open(tmp / "one.png").convert("RGB").getpixel((160, 90))[0] > 200
        assert [white(t) for t in ((2.94, 3.1, 4.94, 5.01) if name != "many" else (2.94, 3.1, 3.45, 3.52))] == [False, True, True, False], name
    return "still, moving, many"
check("on top", on_top)
def windows():
    """Every window for choosing files gets a list of types that the system takes."""
    from webview.util import parse_file_type
    class Window:
        asked = 0
        def create_file_dialog(self, *_, file_types=(), **__): Window.asked += 1; [parse_file_type(t) for t in file_types]
    studio = program.make(tmp / "windows")[""]; count = 0
    for room in [studio, *studio.rooms.values()]:
        room.window = Window()
        for one in (room, getattr(room, "pool", None)):
            for name in ("choose_files", "choose_media", "choose_elsewhere", "add_folder", "choose_picture"):
                if hasattr(one, name) and (name != "choose_files" or getattr(one, "OPENS", 1)): getattr(one, name)(); count += 1
    studio.rooms["media-converter"].set_option("picture", "choose"); assert Window.asked >= 12, Window.asked; studio.close(); return f"{Window.asked} windows"
check("choosing files", windows)
def exports():
    """An export has the name it was given, is smaller when that's asked for, leaves nothing half-done, and its bar never runs ahead or back."""
    import render; one = tmp / "t.mp4"; p = {"w": 320, "h": 180, "fps": 30, "clips": [{"id": "a", "kind": "video", "src": str(one), "x": .5, "y": .5, "s": 1, "r": 0, "o": 1, "speed": 1, "in": 0, "vol": 1, "row": 0, "start": 0, "len": 3}]}
    size = lambda steps, done: (render.make_video(p, tmp / f"q{steps}.mp4", {}, render.treat, 180, done.append, steps=steps), (tmp / f"q{steps}.mp4").stat().st_size)[1]
    done = []; best, small = size(0, done), size(2, []); assert small < best and done == sorted(done) and 0.9 < done[-1] <= 1, (best, small, done)
    studio = program.make(tmp / "exports")[""]; room = studio.rooms["video-editor"]; room.options["folder"] = str(tmp / "out"); shell.link(str(one))
    for _ in range(2): room.make(p, "My: name", {}, {"format": "mp4", "height": 180, "steps": 1}); room.thread.join(90)
    names = sorted(f.name for f in (tmp / "out").iterdir()); assert room.job["state"] == "done" and names == ["My name (2).mp4", "My name.mp4"], (room.job, names); studio.close(); return f"{best // 1000} KB or {small // 1000} KB"
check("exports", exports)
def held():
    """A file that something has open for a moment is waited for, and what's really in the way is still said."""
    tries = []
    def busy(n):
        tries.append(1)
        if len(tries) < n: raise PermissionError("in use")
    shell.patiently(busy, 5); assert len(tries) == 5; naps, shell.time.sleep = shell.time.sleep, lambda _: None
    try: shell.patiently(busy, 10**6); raise AssertionError("it gave no word")
    except PermissionError: pass
    finally: shell.time.sleep = naps
    real, shell.subprocess.Popen, shown = shell.subprocess.Popen, lambda c, **_: shown.append(c), []
    try: (shell._cards() / f"{shell.MINE}.json").unlink(missing_ok=True); shell.open_again()
    finally: shell.subprocess.Popen = real
    assert shown and shown[0][-2:] == [shell.HIDDEN, shell.AGAIN], shown; return "waits, and opens again without its note too"
check("files in use", held)
def aside():
    """What's prepared in the background gives way to everything else, and what someone is waiting for doesn't."""
    real, seen = media.subprocess.Popen, []
    def look(command, *a, **k): seen.append(k.get("creationflags", 0) & 0x4000 if os.name == "nt" else command[0] == "nice"); return real(command, *a, **k)
    media.subprocess.Popen = look
    try:
        fresh = tmp / "aside.mp4"; shutil.copy2(tmp / "t.mp4", fresh); media.thumbnail(fresh); calm = seen[-1]; media.run(["-i", str(fresh), "-c", "copy", str(tmp / "now.mp4")]); assert calm and not seen[-1], seen
    finally: media.subprocess.Popen = real
    return "low, then normal"
check("background work", aside)
def library():
    """The Library opens on its folders, shows in each only what's right in it, and looks through all of them when searching."""
    studio = program.make(tmp / "shelves")[""]; files = studio.rooms["library"]; root = places.root(); game = root / "Clips" / "Some game"; game.mkdir(parents=True, exist_ok=True); shutil.copy2(tmp / "t.mp4", game / "Winner.mp4"); shell.look_afresh(); files.now.set()
    end = time.time() + 20
    while not any(f.name == "Winner" for f in files.files) and time.time() < end: time.sleep(0.1)
    seen = lambda: (v := files.view(), {f["name"]: f["count"] for f in v["folders"]}, [f["name"] for f in v["files"]], [w["name"] for w in v["way"]])[1:]
    files.find("", ""); shown, recent, way = seen(); assert list(shown)[:5] == ["Clips", "Recordings", "Downloaded", "WIP Projects", "Finished Projects"] and shown["Clips"] and recent[0] == "Winner" and not way, (shown, recent, way)
    files.find(str(root / "Clips"), ""); shown, inside, way = seen(); assert shown["Some game"] == 1 and "Winner" not in inside and way == ["Clips"], (shown, inside, way)
    files.find(str(game), ""); assert seen() == ({}, ["Winner"], ["Clips", "Some game"]), seen()
    files.find("", "winner"); assert seen()[0] == {} and "Winner" in seen()[1]; files.find(str(root / "Recordings"), "winner"); assert not seen()[1]; studio.close(); return "folders in folders"
check("the Library's folders", library)
def weights():
    """Each quality says about what it takes, less than the one before it, and goes by the films that were made."""
    import capture
    real, capture.listed = capture.listed, lambda: [{"id": "a", "main": True, "w": 1920, "h": 1080, "rate": 60}]
    try:
        first = capture.sizes("", 60, 60); film = tmp / "t.mp4"; made = tmp / "busy.mp4"; media.run(["-f", "lavfi", "-i", "nullsrc=s=640x360:r=30:d=2,geq=random(1)*255:128:128", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", str(made)]); long = media.probe(made).duration; took = made.stat().st_size / long * 60
        capture.learn(film, capture.showing(""), 60, 0); assert capture.sizes("", 60, 60) == first, "a film in which hardly anything moves says nothing about a game"
        capture.learn(made, capture.showing(""), 60, 1); learned = capture.learned(); after = capture.sizes("", 60, 60, " a minute"); number = lambda t: float(t.split("about ")[1].split()[0]) * {"KB": 1e3, "MB": 1e6, "GB": 1e9}[t.split()[3]]
        assert [t.split(",")[0] for t in first] == ["Best", "Good", "Small"] and number(first[0]) > number(first[1]) > number(first[2]) and learned[0] == learned[2] == 0 < learned[1] and after[1].endswith(" a minute"), (first, learned, after)
        assert abs(number(after[1]) / max(took, 2.4e6) - 1) < 0.35, (after, took)
        crf = [w.args[w.args.index("-c:v"):] for w in (capture.ways(capture.Monitor("a", "a", 0, 0, 640, 360, True), 30, q)[-1] for q in range(3))]; assert crf[0] != crf[1] != crf[2], crf
        capture.listed = lambda: [{"id": "a", "main": True, "w": 1920, "h": 1080, "rate": 143}]; own = dict(capture.rates("")); assert own[144] == "144 fps, your monitor" and "beyond" in own[240] and own[60] == "60 fps" and 143 not in own, own
    finally: capture.listed = real
    return first[0]
check("sizes to expect", weights)
def one_folder():
    """A game keeps one name whatever its window says later, and a browser is never called after a video."""
    import capture
    game, java, chrome = "C:/Games/RL/RocketLeague.exe", "C:/mc/javaw.exe", "C:/Chrome/chrome.exe"; name = capture.name_of
    assert name(game, "", "", False) == "RocketLeague" and name(game, "Rocket League (64-bit, DX11, Cooked)", "BootstrapPackagedGame", True) == "Rocket League", "the first time"
    assert name(game.upper(), "Something else", "BootstrapPackagedGame", False) == name(game, "Loading", "", True) == "Rocket League", "later"
    assert name(java, "Minecraft 1.21 - Multiplayer (3rd-party Server)", "OpenJDK Platform binary", True) == name(java, "Minecraft 1.21 - Singleplayer", "OpenJDK Platform binary", False) == "Minecraft 1.21", "the title goes on"
    assert name(chrome, "Best goals - YouTube - Google Chrome", "Google Chrome", True) == name(chrome, "Mail - Google Chrome", "Google Chrome", False) == "Google Chrome", "a browser"
    return "one name each"
check("a folder for each game", one_folder)
def trimmed():
    """A clip is trimmed to the very picture without being made anew, the voice can go while the game stays, and both are still there by themselves."""
    import capture, clip_recorder, re, subprocess
    clip = tmp / "trims" / "Goal.mp4"; clip.parent.mkdir(); gray = "color=black:s=160x90:r=60:d=6,format=yuv420p,geq=lum='16+mod(N,50)*4':cb=128:cr=128"
    media.run(["-f", "lavfi", "-i", gray, "-f", "lavfi", "-i", "sine=f=200:d=6", "-f", "lavfi", "-i", "sine=f=3000:d=6", "-map", "0:v", *capture.mixed([1, 2]), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-g", "60", str(clip)])
    loud = lambda track, tone: float(re.findall(r"mean_volume: (-?[\d.]+)", subprocess.run([ffmpeg.tool(), "-hide_banner", "-i", str(clip), "-map", f"0:a:{track}", "-af", f"bandpass=f={tone}:w=50,volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr)[0])
    room = clip_recorder.ClipRecorder(None); shell.link(clip); real, shell.to_bin = shell.to_bin, lambda p: p.unlink()
    try: room.trim(str(clip), 2.5, 4.25, [1, 0], True)
    finally: shell.to_bin = real
    seen = [round((b - 16) / 4) for b in media.output(["-i", str(clip), "-map", "0:v", "-fps_mode", "passthrough", "-vf", "extractplanes=y,crop=1:1:20:20", "-f", "rawvideo", "-"])]
    assert seen[:3] == [0, 1, 2] and abs(len(seen) - 105) <= 1 and media.probe(clip).sounds == 3 and [f.name for f in clip.parent.iterdir()] == ["Goal.mp4"], (seen[:5], len(seen), media.probe(clip))
    assert loud(0, 200) > -45 and loud(0, 3000) < -60 and loud(2, 3000) > -45, [loud(t, f) for t in range(3) for f in (200, 3000)]; return f"{len(seen)} pictures"
check("trimming", trimmed)
def blurred():
    """What goes to the page to be blurred and what comes back are the same pictures, and colors stay the same whatever way they were saved."""
    import video_editor, render
    room = video_editor.VideoEditor(tmp / "blurs"); film = tmp / "t.mp4"; shell.link(film); about = media.probe(film)
    def through(source, begin, long):
        """Each picture comes back as it went. Gives the moments they were from."""
        got, whole, times = room.blur(str(source), begin, long, 1), 0, []; size = got["w"] * got["h"] * 3 // 2
        while piece := room.blur_next():
            back = tmp / "blur back" / "x.raw"; back.parent.mkdir(exist_ok=True); shutil.copy2(piece["path"], back); shell.link(back); whole += back.stat().st_size; times += piece["times"]; assert room.blur_put(str(back)) is None
        assert whole == len(times) * size and times == sorted(set(times)), (whole, times); return got, times, media.probe(room.blur_put("")["path"])
    got, times, made = through(film, 0.5, 1); assert got["count"] == round(about.fps) and made.audio == about.audio, (got, made)
    # A game that draws 20 pictures a second, filmed at 120: only the ones that are really new count, each at its own moment
    often = tmp / "often.mp4"; media.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=20:d=2", "-vf", "fps=120", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", str(often)]); shell.link(often)
    got, times, made = through(often, 0, 2); assert got["rate"] == 60 and got["count"] == 120 and len(times) == 40 and all(abs(b - a - 0.05) < 0.002 for a, b in zip(times, times[1:])), (got, times)
    red = lambda p: tuple(media.output(["-i", str(p), "-vf", "crop=8:8,scale=1:1,format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"])); clip, out = tmp / "red.mp4", tmp / "red out.mp4"
    media.run(["-f", "lavfi", "-i", "color=0xC83C1E:s=1280x720:r=30:d=0.3", "-vf", "scale=out_color_matrix=bt601:out_range=tv,format=yuv420p", "-colorspace", "bt470bg", "-color_range", "tv", "-c:v", "libx264", "-preset", "ultrafast", str(clip)])
    render.make_video({"w": 1280, "h": 720, "fps": 30, "clips": [{"id": "a", "kind": "video", "src": str(clip), "x": .5, "y": .5, "s": 1, "r": 0, "o": 1, "speed": 1, "in": 0, "vol": 1, "row": 0, "start": 0, "len": .3, "look": {"contrast": 1}}]}, out, {}, render.treat, 720, lambda *_: None)
    assert max(abs(a - b) for a, b in zip(red(clip), red(out))) < 5, (red(clip), red(out)); room.close(); return "whole, each new picture once, and the same red"
check("motion blur", blurred)
def ghosted():
    """With ghosting, a flash of one picture fades away in the ones after it, as slowly as was asked. Stopped, nothing is left behind."""
    import threading, video_editor
    room, flash, seen = video_editor.VideoEditor(tmp / "ghosts"), tmp / "flash.mp4", {}
    media.run(["-f", "lavfi", "-i", "color=black:s=160x96:r=60:d=1,format=yuv420p,geq=lum='16+200*eq(N,20)':cb=128:cr=128", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "4", str(flash)]); shell.link(flash)
    for much in (0.5, 1, 2):
        levels = media.output(["-i", room.blur(str(flash), 0, 1, much, True)["path"], "-vf", "extractplanes=y,crop=1:1:80:48", "-f", "rawvideo", "-"]); seen[much] = [round((v - 16) / 2) for v in levels[19:24]]
        assert len(levels) == 60, len(levels)
    for much, due in {0.5: [0, 76, 19, 5, 0], 1: [0, 52, 26, 13, 6], 2: [0, 31, 22, 16, 11]}.items(): assert all(abs(a - b) <= 3 for a, b in zip(seen[much], due)), seen
    long, before = tmp / "long.mp4", set(room.own().iterdir()); media.run(["-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=60:d=40", "-c:v", "libx264", "-preset", "ultrafast", str(long)]); shell.link(long)
    threading.Timer(0.7, room.blur_stop).start(); t = time.time(); assert room.blur(str(long), 0, 40, 4, True) is None and set(room.own().iterdir()) == before; took = time.time() - t; assert took < 3, took; room.close(); return "as far as asked, and stops at once"
check("ghosting", ghosted)
def filming():
    """Filming goes back to the lightest way that worked after the screen couldn't be filmed for a while, a recording uses what Clips films, and after a gap picture and sound are still together."""
    import capture
    if os.name == "nt" or sys.platform == "darwin": return "on Linux only"
    locked, real, ways = tmp / "locked", ffmpeg.tool(), capture.ways; fake = tmp / "ffmpeg"; fake.write_text(f"#!/bin/sh\ncase \"$*\" in *segment_list*) [ -e '{locked}' ] && exit 1;; esac\nexec '{real}' \"$@\"\n"); fake.chmod(0o755)
    def until(what, seconds=15):
        end = time.time() + seconds
        while not what() and time.time() < end: time.sleep(0.05)
        assert what(), (clips.route, clips.problem, len(clips.pieces))
    way = lambda chip, path: capture.Way(chip, path, chip, ["-filter_complex", f"testsrc2=s=160x90:r=30,realtime,{capture.CLOCK}[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast"])
    clips, long, tool = capture.Recorder(lambda: None), capture.LongRecorder(lambda: None), ffmpeg.tool; ffmpeg.tool = lambda: str(fake); capture.ways = lambda *_: [way("h264_nvenc", "straight"), way("h264_mf", "memory"), way("libx264", "memory")]
    try:
        clips.start(30, 30, "", False); until(lambda: clips.running); long.sound, long.host = False, clips; long.start(1e9, 30, "", False); until(lambda: long.running); assert long.process is None and long in clips.guests
        begin = time.time(); time.sleep(1.5); locked.touch(); clips.process.kill(); time.sleep(3); assert not clips.running; locked.unlink(); until(lambda: clips.running); assert clips.route == "Nvidia chip, straight from the screen", clips.route
        time.sleep(1); clips.stop(); until(lambda: long.process is not None); time.sleep(2.5); end = time.time(); made = long.finish(begin, end, tmp / "films", "film")
        about = media.probe(made[0][0]); assert len(made) == 1 and abs(made[0][1] + about.duration - end) < 1.3, (made, about, end - begin)
        # It begins while the graphics card isn't there yet, and changes over by itself when it is. One that only seems to work isn't tried twice
        ready, trap = tmp / "ready.mp4", tmp / "trap"; trap.write_text(f"#!/bin/sh\ncase \"$*\" in *segment_list*) exit 1;; esac\nexec '{real}' \"$@\"\n"); trap.chmod(0o755)
        easy = capture.Way("card", "straight", "h264_nvenc", ["-filter_complex", f"movie={ready}:loop=0,setpts=N/30/TB,realtime,{capture.CLOCK}[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast"])
        fooling = capture.Way("fool", "straight", "h264_amf", way("x", "y").args, str(trap)); capture.ways = lambda *_: [fooling, easy, way("h264_mf", "memory"), way("libx264", "memory")]
        clips.PATIENCE = 1, 1, 1, 1, 1, 1; clips.start(30, 30, "", False); until(lambda: clips.running); assert clips.route == "video chip, by way of memory", clips.route
        until(lambda: clips.fooled == {fooling.name} and clips.running); assert clips.route == "video chip, by way of memory", clips.route
        media.run(["-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3", "-c:v", "libx264", "-preset", "ultrafast", str(tmp / "r.mp4")]); (tmp / "r.mp4").rename(ready)
        until(lambda: clips.route == "Nvidia chip, straight from the screen"); time.sleep(2); assert clips.running and "Didn't work: AMD chip" in clips.report(), clips.report()
        # A game draws 30 pictures a second while 240 are asked for: a clip is still as long as it should be, and ends when the key is pressed
        clips.stop(); capture.ways = lambda *_: [way("h264_nvenc", "straight")]; clips.start(30, 240, "", False); until(lambda: len(clips.pieces) >= 6); long_ = media.probe(clips.save(3, tmp / "films", "clip")).duration; assert 2.9 <= long_ <= 4.1, (long_, [round(p.end - p.start, 2) for p in clips.pieces])
    finally: ffmpeg.tool, capture.ways = tool, ways; clips.stop(); long.stop(); locked.unlink(missing_ok=True)
    return "comes back, shares, stays in time, and doesn't stay in a heavy way"
check("filming", filming)

print("FAILED: " + ", ".join(bad) if bad else "All good"); sys.stdout.flush(); os._exit(bool(bad))
