"""The finished app replacing itself, on the kind of computer it's for. Run on GitHub (build.yml), with the built file."""
import functools, hashlib, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater

built = Path(sys.argv[1]).resolve(); mac = built.suffix == ".dmg"
t = Path(tempfile.mkdtemp(dir=Path.home())); web = t / "web"; web.mkdir(); programs = t / "Programs"; programs.mkdir()
name = "T-Studio" + built.suffix; shutil.copy2(built, web / name)
if mac:
    shutil.copy2(built, t / name); app = updater._unpack(t / name).rename(programs / "T-Studio.app")
else:
    app = Path(shutil.copy2(built, programs / "T-Studio (1).exe"))

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(web)))
threading.Thread(target=server.serve_forever, daemon=True).start()

def run(*args):
    return subprocess.run([str(updater._program(app)), *args], timeout=700).returncode

def publish(build, digest=None):
    file = {"name": name, "size": built.stat().st_size, "sha256": digest or hashlib.sha256(built.read_bytes()).hexdigest()}
    (web / "update.json").write_text(json.dumps({"build": build, "mac": file, "windows": file}))

old, first = updater.data_folder() / "app" / "old", app.stat().st_ino
publish(999999998, "0" * 64)
assert run("--update-from", f"http://127.0.0.1:{server.server_port}") != 0 and not old.exists() and app.stat().st_ino == first, "a damaged update got in"
assert run("--check") == 0
begun = time.time(); assert run("--check") == 0; print(f"starts in {time.time() - begun:.1f}s")
publish(999999999)
assert run("--update-from", f"http://127.0.0.1:{server.server_port}") == 0, "it didn't update"
assert old.exists() and app.exists() and app.stat().st_ino != first, "it isn't a new one"
assert run("--self-test") == 0, "the new one doesn't work"
if mac:
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
print("OK  the app replaced itself, and the new one works")
sys.stdout.flush(); os._exit(0)
