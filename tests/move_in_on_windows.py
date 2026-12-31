"""The finished Windows app opened from the Downloads folder, as a person would, and uninstalled again. Run on GitHub (build.yml)."""
import json, os, shutil, subprocess, sys, time, winreg
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import home, shell, updater

built = Path(sys.argv[1]).resolve(); there = home.belongs(); downloads = Path.home() / "Downloads"; downloads.mkdir(exist_ok=True)
card = shell.shared() / "apps" / f"{updater.ABOUT['id']}.json"

def until(what, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if what(): return True
        except (OSError, ValueError, KeyError): pass
        time.sleep(0.5)
    return False
def running(path): return str(path).lower() in subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Process | Where-Object Path).Path"], capture_output=True, text=True).stdout.lower()
def registry(name):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, home.KEY) as key: return winreg.QueryValueEx(key, name)[0]
def answers(): c = json.loads(card.read_text("utf-8")); return Path(c["command"][0]) == there and shell._ask(c["address"], "poll", -1)

assert not there.exists()
got = Path(shutil.copy2(built, downloads / f"{built.stem} (1).exe")); subprocess.Popen([str(got)])
assert until(lambda: there.exists() and running(there)), "it didn't open from the programs folder"
assert until(answers), "it doesn't answer from there"
assert until(lambda: not got.exists()), "the download is still there"
links = home._shortcuts(); assert len(links) == 2 and all(l.exists() for l in links), links
target = subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject WScript.Shell).CreateShortcut($env:L).TargetPath"], env=os.environ | {"L": str(links[0])}, capture_output=True, text=True).stdout.strip()
assert Path(target) == there, target
assert registry("DisplayName") == updater.NAME and int(registry("DisplayVersion").rpartition(".")[2]) > 0, registry("DisplayVersion")
time.sleep(5); assert running(there), "it closed by itself"

first = there.stat().st_mtime_ns; got = Path(shutil.copy2(built, downloads / built.name)); subprocess.Popen([str(got)])   # downloaded once more, while it's open
time.sleep(12); assert running(there) and there.stat().st_mtime_ns == first, "opening the download again changed something"
if updater.ABOUT["id"] in {"studio", "clip-recorder"}:      # they stay on when their window closes: a newer version has to get in all the same
    def stage():
        build = updater.data_folder() / "app" / "999999999"; build.mkdir(parents=True, exist_ok=True); shutil.copy2(built, build / f"{updater.KEPT}.exe"); (build / "ready").touch(); return (build / f"{updater.KEPT}.exe").stat().st_ino
    def renewed(new, how):
        assert until(lambda: there.stat().st_ino == new, 100), f"no newer version went in {how}"; assert until(answers), f"it didn't come back {how}"
        time.sleep(4); assert until(lambda: running(there) and answers(), 60), f"it didn't stay {how}"      # what answered may have been the older one, on its way out
    close = lambda: subprocess.run(["powershell", "-NoProfile", "-Command", f"Get-Process | Where-Object {{ $_.MainWindowTitle -eq '{updater.NAME}' }} | ForEach-Object {{ $_.CloseMainWindow() }}"], capture_output=True, text=True).stdout
    said = close(); assert "True" in said, f"no window to close: {said}"
    time.sleep(6); assert running(there) and answers(), "it doesn't stay on without its window"
    subprocess.Popen([str(there)]); time.sleep(6); new = stage(); assert until(lambda: "True" in close(), 40), "the window didn't come back"
    renewed(new, "when its window closed")
    subprocess.run(["taskkill", "/F", "/T", "/IM", there.name], capture_output=True); assert until(lambda: not running(there), 30)
    renamed = updater.KEPT != updater.NAME
    for l in links if renamed else []: l.rename(l.with_name(f"{updater.KEPT}.lnk"))          # as the version before the new name left them
    new = stage(); subprocess.Popen([str(there), "--hidden"]); renewed(new, "out of sight")
    assert until(lambda: all(l.exists() for l in links) and not (renamed and any(l.with_name(f"{updater.KEPT}.lnk").exists() for l in links))), "the shortcuts have the old name"
    if updater.ABOUT["id"] == "studio":                      # and with its Update button, which brings it back in front
        time.sleep(5); new = stage(); assert shell._ask(json.loads(card.read_text("utf-8"))["address"], "update_now"), "the Update button doesn't work"
        renewed(new, "with its Update button"); assert until(lambda: "True" in close(), 40), "it isn't in front after updating"
    print("OK  gets newer versions while it stays on")
if updater.ABOUT.get("was"):                                 # installed under its old name, it takes the new one along with everything
    subprocess.run(["taskkill", "/F", "/T", "/IM", there.name], capture_output=True); assert until(lambda: not running(there), 30)
    subprocess.run([str(there), home.UNINSTALL], timeout=120); assert until(lambda: not there.exists(), 60); updater._remove(updater.data_folder())
    former = home.was(); former.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(built, former); mine = updater.data_folder().with_name(updater.ABOUT["was"]); mine.mkdir(parents=True, exist_ok=True)
    (mine / "settings.json").write_text(json.dumps({"folders": ["C:\\Windows\\Media"], "login": True})); lnk = links[0].with_name(f"{updater.ABOUT['was']}.lnk"); lnk.write_bytes(b"x")
    video = updater.data_folder().with_name("Video Editor") / "projects"; video.mkdir(parents=True, exist_ok=True); (video / "one.json").write_text("{}")
    subprocess.Popen([str(former), "--hidden", "--again"])
    took = until(lambda: there.exists() and running(there), 60) and until(answers)
    assert took, f"it didn't take its new name: there {there.exists()}, running {running(there)}, the old one there {former.exists()}, running {running(former)}, card {card.exists() and card.read_text('utf-8')}"
    assert until(lambda: not former.parent.exists() and not lnk.exists() and not mine.exists(), 60), "something of the old name is left"
    came = json.loads((updater.data_folder() / "library" / "settings.json").read_text()); assert came["folders"] == ["C:\\Windows\\Media"], came
    assert (updater.data_folder() / "video-editor" / "projects" / "one.json").exists() and (video / "one.json").exists() and all(l.exists() for l in links), "a project or a shortcut is missing"
    print("OK  went from its old name to the new one, with its settings and the projects of the other apps")
kept = updater.data_folder() / "projects"; kept.mkdir(parents=True, exist_ok=True); (kept / "mine.json").write_text("{}")
subprocess.run([str(there), home.UNINSTALL], timeout=120)
assert until(lambda: not there.exists() and not running(there), 60), "it's still there"
assert not any(l.exists() for l in links) and (kept / "mine.json").exists(), "shortcuts left, or a project gone"
try: registry("DisplayName"); raise SystemExit("still in the list of apps")
except FileNotFoundError: pass
print("OK  moved in from Downloads, opened there, cleared the download, and uninstalled without touching projects")
sys.stdout.flush(); os._exit(0)
