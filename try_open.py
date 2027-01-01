"""Temporary: why build 54 may not open, and whether the next one does. Started as a person would."""
import ctypes, json, os, shutil, subprocess, sys, time, urllib.request
from ctypes import wintypes
from pathlib import Path
how, which, L = sys.argv[1], sys.argv[2], Path(os.environ["LOCALAPPDATA"]); there = L / "Programs/Studio/Studio.exe"; data = L / "Studio"; down = Path.home() / "Downloads"; down.mkdir(exist_ok=True)
def get(b):
    if b == "new": return Path("dist/T-Studio.exe").resolve()
    p = Path(f"T-Studio-{b}.exe").resolve(); p.exists() or urllib.request.urlretrieve(f"https://github.com/taylorweeks/t-studio/releases/download/build-{b}/T-Studio.exe", p); return p
def window():
    found = []; user = ctypes.WinDLL("user32")
    def one(h, _):
        t = ctypes.create_unicode_buffer(99); user.GetWindowTextW(wintypes.HWND(h), t, 99)
        if t.value == "T-Studio" and user.IsWindowVisible(wintypes.HWND(h)): found.append(h)
        return True
    user.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_ssize_t)(one), 0); return bool(found)
def opens(what, exe, wait=45, downloaded=False):
    log = data / "log.txt"; log.unlink(missing_ok=True) if not downloaded else None
    if downloaded: exe = Path(shutil.copy2(exe, down / "T-Studio.exe"))
    t = time.time(); p = subprocess.Popen([str(exe)])
    while time.time() - t < wait and not window(): time.sleep(.5)
    print("OPENS", what, "|", f"yes, after {time.time()-t:.0f} s" if window() else f"NO WINDOW after {wait} s", "| exit", p.poll(), "| running", [l.split(",")[0] for l in subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20).stdout.splitlines() if "tudio" in l], "| file", exe, flush=True); print("LOG", (log.read_text("utf-8", "replace")[:6500] if log.exists() else "nothing written").strip().replace("\n", "\nLOG "), flush=True)
def kill():
    for n in ("Studio.exe", "T-Studio.exe", "T-Studio-54.1.exe", "T-Studio-51.1.exe"): subprocess.run(["taskkill", "/F", "/T", "/IM", n], capture_output=True, timeout=20)
    time.sleep(2)
def freeze():
    out = subprocess.run(["sc", "queryex", "winmgmt"], capture_output=True, text=True, timeout=20).stdout; pid = int(next(l.split(":")[1] for l in out.splitlines() if "PID" in l)); k = ctypes.WinDLL("kernel32"); k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x0800, False, pid); print("FROZE", pid, ctypes.WinDLL("ntdll").NtSuspendProcess(ctypes.c_void_p(h)), flush=True)
if how == "plain":
    opens(f"{which}, a clean start", get(which)); kill(); opens(f"{which}, once more", get(which)); kill()
elif how == "wmi":
    opens(f"{which}, all well", get(which)); kill(); freeze(); opens(f"{which}, that service stuck", get(which), 60); kill()
elif how == "settings":
    sets = {"clips on": {"on": True}, "clips on, microphone": {"on": True, "microphone": True}, "login": {"on": False, "login": True}}
    for name, s in sets.items():
        for n in range(6 if "mic" in name else 1):
            shutil.rmtree(data / "clip-recorder", ignore_errors=True); (data / "clip-recorder").mkdir(parents=True, exist_ok=True); (data / "clip-recorder" / "settings.json").write_text(json.dumps(s)); opens(f"{which}, {name} ({n})", get(which), 9); time.sleep(3); print("STILL", window()); kill()
elif how == "cure":
    (data / "clip-recorder").mkdir(parents=True, exist_ok=True); f = data / "clip-recorder" / "settings.json"; f.write_text(json.dumps({"length": "1 minute", "microphone": True, "on": True}, ensure_ascii=False), "utf-8")
    opens("54.1 with the microphone on", get("54.1"), 9); kill()
    line = Path("cure.txt").read_text().strip(); print("CURE", subprocess.run(["powershell", "-NoProfile", "-Command", line], capture_output=True, text=True)); print("FILE", f.read_bytes()); opens("54.1 after the cure", get("54.1"), 15); time.sleep(4); print("STILL", window()); kill()
    f.write_text(json.dumps({"on": True, "microphone": True})); opens("54.1, downloaded and installed, microphone on", get("54.1"), 25, True); kill(); opens("the fixed one, downloaded and opened over it", get("new"), 40, True); time.sleep(5); print("STILL", window(), "IN PLACE", there.stat().st_size == get("new").stat().st_size); kill()
elif how == "update":
    opens("51, from Downloads", get("51.1"), downloaded=True); time.sleep(12); cards = list(L.glob("*/apps/studio.json"))
    def ask(name, *a): c = json.loads(cards[0].read_text("utf-8")); return json.loads(urllib.request.urlopen(urllib.request.Request(c["address"] + "do/" + name, json.dumps(a).encode()), timeout=5).read())
    end = time.time() + 150
    while time.time() < end and not ask("poll", -1)["value"]["view"]["newer"]: time.sleep(4)
    print("NEWER", ask("poll", -1)["value"]["view"]["newer"], ask("update_now"), flush=True); time.sleep(40); print("OPENS after Update:", window(), flush=True); kill(); opens("54, a fresh start", there); kill()
else:
    # 54 is installed and stuck, with its settings. The new one is downloaded and opened
    opens("54, from Downloads", get("54.1"), downloaded=True); time.sleep(10); kill(); freeze(); subprocess.Popen([str(there)]); time.sleep(10); print("STUCK 54 has a window:", window(), flush=True)
    opens("the new one, downloaded and opened", get(which), 80, True); print("IN PLACE", there.stat().st_size == get(which).stat().st_size, flush=True); kill(); opens("the new one again, by its icon", there, 60); kill()
