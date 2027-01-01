"""Temporary: does the live picture get in the way of filming on a Mac? Starts filming again and again, with it running and without."""
import sys, time, threading, platform
import capture, mac
print("MACOS", platform.mac_ver()[0], flush=True)
screen = capture.monitor("")
recorders = []
def heard(word, rest):
    for r in recorders: r.hear(word, rest)
    if word in {"failed", "stopped", "forbidden"}: said.append(f"{word}: {rest}"[:110])
said, shots, going = [], [0, 0], threading.Event()
def live():
    g = capture.Glimpse()
    while True:
        going.wait()
        try: shots[bool(g.see(""))] += 1
        except Exception as e: shots[0] += 1
        time.sleep(0.05)
threading.Thread(target=live, daemon=True).start()
def take(what, n):
    global said
    said, t = [], time.time(); shots[:] = [0, 0]
    going.set() if what == "live" else going.clear()
    time.sleep(1.5)
    helper = mac.Helper(heard); r = mac.MacRecorder(lambda: None, helper); recorders[:] = [r]
    t = time.time(); r.start(30, 30, "", False)
    while not r.running and r.on and time.time() - t < 25: time.sleep(.05)
    began = round(time.time() - t, 1) if r.running else None
    early = len(said); time.sleep(6 if began else 0)
    print("RUN", what, n, "began after", began, "failures before", early, "while filming", len(said) - early, "pictures taken/empty", shots[1], shots[0], "|", said[:1], flush=True)
    r.stop(); time.sleep(.5); helper.end(); going.clear(); time.sleep(3)
for what in sys.argv[1].split(","):
    for n in range(7): take(what, n)
