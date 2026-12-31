"""The choice of quality in Clips and Record: what it says, that it does it, and that it learns."""
from harness import *
import time, media as _media
os.environ["SUITE_TEST_GAME"]="Rocket League"; r=Run("studio",(1257,802),dark=True); g=r.g; g.wait_for_function("document.querySelector('iframe[data-room=library]')?.contentDocument?.body?.dataset.ready==='yes'"); time.sleep(.5); f=lambda n: next(x for x in g.frames if f"/{n}/" in x.url)
def go(k,n): g.keyboard.press(f"Control+{k}"); g.wait_for_function(f"document.querySelector('iframe[data-room={n}]')?.contentDocument?.body?.dataset.ready==='yes'",timeout=15000); time.sleep(.5); return f(n)
def said(x): return x.eval_on_selector("#quality","s=>[...s.options].map(o=>o.text)")
C=go(5,"clip-recorder"); C.evaluate("(async()=>{await api.set_option('length','15 seconds');await api.turn(true)})()"); C.wait_for_function("view.running",timeout=15000); print("clips",said(C)); r.shot("q1"); C.select_option("#length","1 minute"); time.sleep(.6); print("a minute",said(C)); C.select_option("#length","15 seconds")
out=Path(r.home,"home/Videos"); rates=[]
for q in "012":
    C.select_option("#quality",q); time.sleep(7); C.click("#go"); C.wait_for_function(f"view.clips.length==={int(q)+1}&&!view.saving",timeout=20000); time.sleep(.5); new=max(out.rglob("*.mp4"),key=lambda p:p.stat().st_mtime); d=_media.probe(new).duration; rates.append(round(new.stat().st_size*8/d/1e6,2)); print("quality",q,"gives",rates[-1],"Mbit/s; now it says",said(C)[int(q)],"| 15 s of that:",round(new.stat().st_size/d*15/1e6,1),"MB")
R=go(6,"recorder"); print("record",said(R)); r.shot("q2"); R.click("[data-source=camera]"); time.sleep(1); print("not for the camera alone:",R.is_hidden("#quality")); r.end()
