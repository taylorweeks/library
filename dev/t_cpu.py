from harness import *
import time, psutil, shutil
os.environ["SUITE_TEST_MONITORS"]="2"
M=S/"media"; r=Run("studio",(1500,860),dark=True); g=r.g; time.sleep(3)
p=psutil.Process(r.p.pid)
def use(label,sec=6):
    def snap():
        out={}
        for q in [p,*p.children(recursive=True)]:
            try: out[q.pid]=(q.name(),sum(q.cpu_times()[:2]),(" ".join(q.cmdline()))[-70:])
            except psutil.Error: pass
        return out
    a=snap(); time.sleep(sec); b=snap(); py=0; ff=[]
    for k,(n,t,c) in b.items():
        d=(t-a.get(k,(n,0,c))[1])/sec*100
        if k==p.pid: py=d
        elif "ffmpeg" in n: ff.append(round(d,1))
    print(f"{label:34} python {py:5.1f}% of a core | ffmpeg {ff} | threads {p.num_threads()}")
use("library, clips off")
def go(n): g.keyboard.press(f"Control+{n}"); time.sleep(3.5)
f=lambda n: next(x for x in g.frames if f"/{n}/" in x.url)
go(5); C=f("clip-recorder"); C.evaluate("api.turn(true)"); time.sleep(8); print(C.evaluate("JSON.stringify([view.on,view.running,view.route,view.problem])")); use("clips on, its screen",10); go(1); use("clips on, library",10); go(6); use("clips on, record open",8); go(2); r.do("arrive",[str(M/"long.webm")]); time.sleep(.2)
for k in range(5): use(f"after adding a long video, {k*3}s",3)
r.end()
