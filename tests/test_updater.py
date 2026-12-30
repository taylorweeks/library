"""Run with:  python tests/test_updater.py   (needs no internet: it serves its own updates)"""
import functools, hashlib, http.server, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater

bad = []
def check(name, fn):
    try: print("ok  ", name, "|", fn() or "")
    except Exception: bad.append(name); print("FAIL", name); traceback.print_exc()

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    t = Path(tmp); web = t / "web"; web.mkdir(); home = t / "home"; there = t / "Programs"; there.mkdir()
    updater.data_folder = lambda: home
    asked = []
    class Ranges(http.server.BaseHTTPRequestHandler):
        cut = None
        def do_GET(s):
            body = (web / s.path[1:]).read_bytes(); m = re.match(r"bytes=(\d+)-", s.headers.get("Range") or ""); a = int(m[1]) if m else 0
            asked.append((s.path, a)); s.send_response(206 if m else 200); s.send_header("Content-Length", str(len(body) - a)); s.end_headers()
            s.wfile.write(body[a:Ranges.cut] if Ranges.cut else body[a:]); Ranges.cut = None
        def log_message(s, *a): pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ranges); threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"

    def download():
        data = os.urandom(3_000_000); (web / "f").write_bytes(data); good = hashlib.sha256(data).hexdigest(); go = lambda sha=good: updater.fetch(url + "/f", t / "f", len(data), sha, lambda: None)
        Ranges.cut = 1_000_000
        try: go(); raise AssertionError("a short download passed")
        except OSError: pass
        go(); assert (t / "f").read_bytes() == data and asked[-1][1] == 1_000_000, asked
        try: go("0" * 64); raise AssertionError("a damaged download passed")
        except OSError: assert not (t / "f.part").exists()
        return "went on from where it stopped; damaged one refused"
    check("downloading", download)

    def two_copies():
        updater.hold(); assert updater.alone()
        other = subprocess.Popen([sys.executable, "-c", f"import sys,time; sys.path.insert(0,{str(Path(updater.__file__).parent)!r}); import updater; from pathlib import Path; updater.data_folder=lambda: Path({str(home)!r}); updater.hold(); print('up',flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
        other.stdout.readline(); assert not updater.alone(); other.kill(); other.wait(); end = time.time() + 15
        while not updater.alone() and time.time() < end: time.sleep(0.2)
        assert updater.alone(); return "seen while open, forgotten once gone"
    check("another copy open", two_copies)

    def wheel(name, code):
        b = io.BytesIO(); z = zipfile.ZipFile(b, "w"); [z.writestr(p, c) for p, c in code.items()]; z.close(); (web / name).write_bytes(b.getvalue())
        return {"filename": name, "url": f"{url}/{name}", "digests": {"sha256": hashlib.sha256(b.getvalue()).hexdigest()}}
    def sites():
        info = {"version": "2099.1.2", "requires_python": ">=3.10", "requires_dist": ["yt-dlp-ejs==9.9; extra == 'default'"]}
        pages = {"https://pypi.org/pypi/yt-dlp/json": {"info": info, "urls": [wheel("yt_dlp-py3-none-any.whl", {"yt_dlp/__init__.py": "raise ImportError('broken')"})]},
                 "https://pypi.org/pypi/yt-dlp-ejs/9.9/json": {"urls": [wheel("ejs-py3-none-any.whl", {"yt_dlp_ejs/__init__.py": ""})]}}
        read = updater._read; updater._read = lambda u: json.dumps(pages[u]).encode() if u in pages else read(u)
        assert updater.update_downloader() == "2099.1.2" and updater.update_downloader() is None
        real = updater.yt_dlp(); assert "2099" not in real.__file__ and real.YoutubeDL, "a broken release was used"
        updater._read = read; return "fetched once; a broken one is passed over for the one built in"
    check("the website part", sites)

    if os.name == "posix":   # (stand-ins for the app are shell scripts; the real one is tried by update_for_real.py)
        where = there / "Studio (1).exe"; now = [5]
        updater.build_number, updater.place, updater.MAC = lambda: now[0], lambda: where, False
        fetch = updater.fetch
        def fetch_and_mark(u, target, *a): fetch(u, target, *a); target.chmod(0o755)
        updater.fetch = fetch_and_mark
        def publish(build, script):
            body = f"#!/bin/sh\n{script}\n".encode(); (web / "Studio.exe").write_bytes(body)
            (web / "update.json").write_text(json.dumps({"build": build, "windows": {"name": "Studio.exe", "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}}))
        def swap():
            where.write_text("old"); publish(5, "exit 0"); assert updater.prepare(source=url) == "" and not updater.install()
            publish(6, "exit 0 # six"); assert "installs when you close" in updater.prepare(source=url) and where.read_text() == "old"
            n = len(asked); updater.prepare(source=url); assert len(asked) == n + 1, "downloaded twice"
            assert updater.install() and "six" in where.read_text() and (home / "app" / "old").read_text() == "old"
            now[0] = 6; updater.tidy(); assert not list((home / "app").iterdir()); assert updater.prepare(source=url) == ""; return "in place as it closes, and tidied away after"
        check("a new version", swap)
        def broken():
            publish(7, "exit 3"); assert updater.prepare(source=url) == "" and not updater.install() and "six" in where.read_text()
            assert "github.com" in updater.prepare(source=url); publish(8, "exit 0 # eight"); updater.prepare(source=url); assert updater.install() and "eight" in where.read_text(); return "never put in place; the next one is"
        check("one that doesn't start", broken)
        def hangs():
            f = there / "hangs.exe"; f.write_text("#!/bin/sh\nexec sleep 60\n"); f.chmod(0o755); assert not updater._works(f, 0.5); return "ended, and not used"
        check("one that hangs", hangs)
        def stuck():
            now[0] = 8; publish(9, "exit 0"); updater.prepare(source=url); replace = os.replace
            def locked(a, b):
                if Path(b) == where and Path(a).name != "old": raise PermissionError("in use")
                replace(a, b)
            os.replace = locked; updater.time.sleep = lambda s: None
            try: assert not updater.install() and "eight" in where.read_text(), "the app is gone"
            finally: os.replace = replace
            assert "github.com" in updater.prepare(source=url); return "the old one is back where it was"
        check("a swap that fails halfway", stuck)
        def moves_in():
            import plistlib
            apps, mine = t / "Applications", t / "Applications (mine)"; apps.mkdir(); updater.APPLICATIONS = [apps, mine]; opened = []; now[0] = 5
            def app(at, version, who=updater.IDENTIFIER, text="new"):
                shutil.rmtree(at, ignore_errors=True); (at / "Contents" / "MacOS").mkdir(parents=True); (at / "Contents" / "MacOS" / "x").write_text(text)
                (at / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": who, "CFBundleShortVersionString": version})); return at / "Contents" / "MacOS" / "x"
            def run(command, **k):
                if command[0].endswith("ditto"): shutil.copytree(command[1], command[2], symlinks=True)
                if command[0].endswith("open"): opened.append(command[-1])
            keep = updater.subprocess.run, sys.executable, updater.MAC; updater.subprocess.run, updater.MAC = run, True
            there = apps / "Studio.app"; body = there / "Contents" / "MacOS" / "x"
            try:
                sys.executable = str(app(t / "Downloads" / "Studio.app", "1.5"))
                assert updater.move_in() and body.read_text() == "new" and opened == [str(there)]
                app(there, "1.4", text="older"); assert updater.move_in() and body.read_text() == "new"
                app(there, "1.10", text="newer"); assert updater.move_in() and body.read_text() == "newer", "went back a version"
                app(there, "1.4", "com.someone.else", "theirs"); n = len(opened); assert not updater.move_in() and body.read_text() == "theirs" and len(opened) == n
                sys.executable = str(app(there, "1.5")); assert not updater.move_in(), "moved though it's there"
                assert [p.name for p in apps.iterdir()] == ["Studio.app"], "left something behind"
            finally: updater.subprocess.run, sys.executable, updater.MAC = keep
            return "new, older, newer, someone else's, and already there"
        check("into Applications", moves_in)
        def by_hand(): now[0] = 0; assert updater.prepare(source=url) == ""; return "left alone"
        check("a copy built by hand", by_hand)
print("\nFAILED:" if bad else "\nall passed", *bad); sys.stdout.flush(); os._exit(bool(bad))
