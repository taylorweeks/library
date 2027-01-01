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
