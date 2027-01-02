"""Motion blur on the whole video at once: every clip gets it, one step undoes it, and it can be stopped."""
from harness import *
import time, media, tempfile
d=Path(tempfile.mkdtemp(prefix="t-")); bad=[]
def ok(what,yes): print("ok  " if yes else "BAD ",what); yes or bad.append(what)
for i,s in enumerate(("testsrc2","mandelbrot")): media.run(["-f","lavfi","-i",f"{s}=s=160x96:r=30","-f","lavfi","-i","sine","-t","1","-c:v","libx264","-preset","ultrafast","-pix_fmt","yuv420p",str(d/f"{i}.mp4")])
r=Run("video-editor",(1366,820),dark=True); g=r.g; r.do("arrive",[str(d/"0.mp4"),str(d/"1.mp4")]); g.wait_for_function("P.clips.length===2",timeout=20000); time.sleep(1); g.evaluate("goTo(0.5),split(),sel=new Set(),redraw(),panel(true)"); time.sleep(.3)
see=lambda: g.evaluate("P.clips.filter(c=>c.kind==='video').map(c=>[c.start,+c.len.toFixed(3),c.melted||0,c.src.includes('motion blur')])"); before=see(); pick=g.get_by_label("Motion blur"); ok("the choice is there, off",pick.input_value()=="0"); r.shot("all1")
t=time.time(); pick.select_option(label="Medium"); g.wait_for_selector("#busy",timeout=5000); time.sleep(1.2); r.shot("all2"); print("   says:",g.inner_text("#busy span")); g.wait_for_function("!busyWith",timeout=80000); now=see(); print("   took",round(time.time()-t,1),"s",now); ok("all three have it, nothing moved",all(c[2]==1 and c[3] for c in now) and [c[:2] for c in now]==[c[:2] for c in before]); ok("the choice says so",g.get_by_label("Motion blur").input_value()=="1")
g.keyboard.press("Control+z"); time.sleep(.5); ok("one step undoes all of it",see()==before); g.keyboard.press("Control+y"); time.sleep(.5); ok("and does it again",see()==now)
g.evaluate("sel=new Set(),panel(true)"); g.get_by_label("Motion blur").select_option(label="A lot"); g.wait_for_selector("#busy button"); time.sleep(.5); g.click("#busy button"); g.wait_for_function("!busyWith",timeout=20000); ok("stopped, and all as it was",see()==now)
g.get_by_label("Motion blur").select_option(label="Off"); g.wait_for_function("!busyWith",timeout=20000); ok("off brings the sharp ones back",see()==before); 
g.get_by_label("Motion blur").select_option(label="Ghosting, a lot"); g.wait_for_function("!busyWith&&P.clips.every(c=>c.melted===-2)",timeout=40000); g.evaluate("panel(true)"); time.sleep(.3); ok("ghosting on all, and the choice says so",g.get_by_label("Motion blur").input_value()=="-2" and all("ghosting" in n for n in g.evaluate("P.clips.map(c=>c.name)"))); r.shot("all4")
g.get_by_label("Motion blur").select_option(label="Medium"); g.wait_for_function("!busyWith&&P.clips.every(c=>c.melted===1)",timeout=60000); ok("and over to the smooth one, from the sharp film",g.evaluate("P.clips.every(c=>!c.sharp.src.includes('ghosting'))"))
g.evaluate("panel(true)"); g.get_by_label("Motion blur").select_option(label="Off"); g.wait_for_function("!busyWith",timeout=20000); ok("and off again",see()==before)
for name,wait in (("Medium",0),("Medium",.3),("Medium",.9),("Ghosting, extreme",0),("Ghosting, extreme",.05)):      # stopped at any moment: nothing changed, and nothing to complain about
    g.evaluate("hint(''),sel=new Set(),panel(true)"); g.get_by_label("Motion blur").select_option(label=name); g.wait_for_selector("#busy button",timeout=5000); time.sleep(wait); g.evaluate("document.querySelector('#busy button')?.click()"); g.wait_for_function("!busyWith",timeout=20000); time.sleep(.3)
    said=g.evaluate("$('hint').textContent"); ok(f"stopped {name} after {wait} s: {said or 'says nothing'}",not said and see()==before)
r.end(); print("All good" if not bad else f"BAD: {bad}")
