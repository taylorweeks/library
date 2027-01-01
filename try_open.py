"""Temporary: why build 54 may not open. Real published builds, started as a person would."""
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
how, L = sys.argv[1], Path(os.environ["LOCALAPPDATA"]); there = L / "Programs/Studio/Studio.exe"; data = L / "Studio"
def ps(c): return subprocess.run(["powershell", "-NoProfile", "-Command", c], capture_output=True, text=True).stdout.strip()
def get(b):
    p = Path(f"T-Studio-{b}.exe"); p.exists() or urllib.request.urlretrieve(f"https://github.com/taylorweeks/t-studio/releases/download/build-{b}/T-Studio.exe", p); return p
def window(): return ps("Get-Process | Where-Object { $_.MainWindowTitle -eq 'T-Studio' } | ForEach-Object { \"$($_.Id)\" }")
def opens(what, exe, wait=60):
    t = time.time(); subprocess.Popen([str(exe)])
    while time.time() - t < wait and not window(): time.sleep(1)
    print("OPENS", what, f"after {time.time()-t:.0f} s" if window() else "NO WINDOW", "| processes", ps("(Get-Process | Where-Object { $_.Name -like '*Studio*' } | ForEach-Object { \"$($_.Name) $([int]$_.CPU)s\" }) -join ', '"), flush=True)
    log = data / "log.txt"; print("LOG", (log.read_text("utf-8", "replace")[-1500:] if log.exists() else "none").replace("\n", "\nLOG "), flush=True); return bool(window())
def kill(): subprocess.run(["taskkill", "/F", "/T", "/IM", "Studio.exe"], capture_output=True); subprocess.run("taskkill /F /T /FI \"IMAGENAME eq T-Studio*\"", capture_output=True, shell=True); time.sleep(3)
if how == "wmi":
    code = "import platform,time; t=time.time(); print(platform.platform(), round(time.time()-t,2),'s')"
    print("ASKS normally", subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout, flush=True)
    opens("54, all well", get("54.1")); kill()
    # the service is there, but it never answers: its process is frozen
    ps("Start-Service winmgmt"); frozen = ps("""$id=(Get-CimInstance Win32_Service -Filter "Name='winmgmt'").ProcessId; Add-Type -Name N -Namespace W -MemberDefinition '[DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr h); [DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(int a,bool b,int c);'; [W.N]::NtSuspendProcess([W.N]::OpenProcess(0x1F0FFF,$false,$id)); $id"""); print("FROZE", frozen, flush=True)
    try: print("ASKS with it stuck", subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=45).stdout, flush=True)
    except subprocess.TimeoutExpired: print("ASKS with it stuck: no answer in 45 s", flush=True)
    opens("54, WMI stuck", there if there.exists() else get("54.1"), 90); kill()
elif how == "update":
    opens("51", get("51.1")); card = L / "Content Suite"; cards = list(L.glob("*/apps/studio.json")); print("CARD", cards)
    def ask(name, *a):
        c = json.loads(cards[0].read_text("utf-8")); return json.loads(urllib.request.urlopen(urllib.request.Request(c["address"] + "do/" + name, json.dumps(a).encode()), timeout=5).read())
    end = time.time() + 240
    while time.time() < end and not (ask("poll", -1)["value"]["view"]["newer"]): time.sleep(4)
    print("NEWER", ask("poll", -1)["value"]["view"]["newer"], ask("update_now"), flush=True); time.sleep(45)
    print("AFTER UPDATE window", window() or "NO WINDOW", flush=True); opens("again by its icon", there); kill(); opens("after a fresh start", there); kill()
else:
    for d, s in {"clip-recorder": {"on": True, "login": True, "microphone": True}, "library": {"stay": True, "folders": ["C:\\Windows\\Media", "D:\\gone"], "added": ["C:\\gone\\x.mp3"], "login": True}, "video-editor": {"pool": ["C:\\Windows\\Media"], "imported": ["E:\\gone.mp4"]}, "media-converter": {"format": "mp3", "theme": "dark", "folder": "C:\\gone", "sound quality": "Best", "video quality": "1080p"}}.items(): (data / d).mkdir(parents=True, exist_ok=True); (data / d / "settings.json").write_text(json.dumps(s))
    opens("54, with settings", get("54.1")); kill(); opens("54, second time", there); kill()
