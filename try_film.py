"""Temporary: does another helper that has just filmed get in the way of the next one?"""
import sys, time
import mac
def take(n, way):
    a_heard = lambda w, r: a.hear(w, r); b_heard = lambda w, r: (b.hear(w, r), said.append(f"{w} {r}"[:100]) if w in {"failed", "stopped", "forbidden"} else None)
    said = []; ha, hb = mac.Helper(a_heard), mac.Helper(b_heard); a, b = mac.MacRecorder(lambda: None, ha), mac.MacLongRecorder(lambda: None, hb)
    a.start(30, 60, "", False); t = time.time()
    while not a.running and time.time() - t < 30: time.sleep(.05)
    time.sleep(3)
    if way != "both": a.stop()
    if way == "ended": ha.end()
    t = time.time(); b.start(1e9, 30, "", False)
    while not b.running and b.on and time.time() - t < 25: time.sleep(.05)
    began = round(time.time() - t, 1) if b.running else None; time.sleep(5)
    print("RUN", way, n, "first", a.running or "stopped", "second began after", began, "|", len(said), said[:2], flush=True)
    b.stop(); a.stop(); time.sleep(.4); ha.end(); hb.end(); time.sleep(2)
for n in range(5):
    for way in sys.argv[1].split(","): take(n, way)

# the key and the icon come back with the new one, and only one helper is left
import subprocess
said = []; h = mac.Helper(lambda w, r: (said.append(w), r_.hear(w, r))); r_ = mac.MacRecorder(lambda: None, h); mac.Hotkey(h).set("Ctrl+Alt+F10"); h.tell("icon", "icon.png"); time.sleep(2); first = h.process.pid
r_.start(30, 30, "", False); time.sleep(5); ran = r_.running; r_.stop(); time.sleep(2)
subprocess.run(["osascript", "-e", 'tell application "System Events" to key code 109 using {control down, option down}'], capture_output=True, timeout=20); time.sleep(1.5)
n = subprocess.run(["pgrep", "-x", "mac-helper"], capture_output=True, text=True).stdout.split()
print("RUN standing: filmed", ran, "new helper", h.process.pid != first and h.process.poll() is None, "how many", len(n), "ready twice", said.count("ready"), "key pressed", said.count("pressed"), "taken", said.count("taken"), flush=True)
