from harness import *
import time, shutil, json
os.environ["SUITE_TEST_MONITORS"]="2"
M=S/"media"; h=tempfile.mkdtemp(prefix="t-")
def add(src,dst,age=0): d=Path(h,"home",dst); d.parent.mkdir(parents=True,exist_ok=True); shutil.copy(M/src,d); t=time.time()-age; os.utime(d,(t,t)); return str(d)
add("clip1.webm","Videos/Clips/Rocket League/Rocket League 2026-12-29 18.22.10.webm",60); add("clip2.webm","Videos/Clips/Rocket League/Rocket League 2026-12-29 18.32.10.webm",50); add("walk.webm","Videos/Recordings/Recording 2026-12-29 18.00.00.webm",900); add("face.png","Pictures/Edits/Face.png",70)
r=Run("studio",(1257,802),dark=True,home=h); g=r.g
W=lambda id: f"frames.get('{id}').contentWindow"
fr=lambda id: g.frame_locator(f"iframe[data-room={id}]")
def ready(id): g.wait_for_function(f"document.querySelector('iframe[data-room={id}]')?.contentDocument?.body?.dataset.ready==='yes'",timeout=20000)
def ev(js): return g.evaluate(f"{W('video-editor')}.eval({json.dumps(js)})")
def until(js,t=15000): g.wait_for_function(f"{W('video-editor')}.eval({json.dumps(js)})",timeout=t)
ready("library"); g.evaluate("go('video-editor')"); ready("video-editor"); until("document.querySelectorAll('#media .m').length===4"); time.sleep(1); r.shot("v0")
v=fr("video-editor"); t=lambda s: v.locator(f"#media .m:has-text('{s}')").first
def drag(name,x,y,drop=True,shot=None):
    b=t(name).bounding_box(); L=v.locator("#lane").bounding_box(); g.mouse.move(b["x"]+30,b["y"]+20); g.mouse.down(); g.mouse.move(L["x"]+x,L["y"]+y-30,steps=6); g.mouse.move(L["x"]+x,L["y"]+y,steps=4); time.sleep(.5)
    if shot: r.shot(shot); print(shot,ev("[P.clips.map(c=>[c.id==='try'?'try':c.name.slice(-5),+c.start.toFixed(2),+c.len.toFixed(2),c.row]),trying&&JSON.parse(trying.P).clips.length]"))
    if drop: g.mouse.up(); time.sleep(.7)
drag("18.22",100,60,shot="v-try1"); drag("18.32",20,60,shot="v-try2"); print("after",ev("P.clips.map(c=>[c.name.slice(-5),+c.start.toFixed(2),c.row])"))
ev("whole()"); time.sleep(.3); w=ev("px(total())")
drag("Recording",w-12,60,shot="v-try3"); drag("Face",120,30,shot="v-try4"); print(ev("P.clips.map(c=>[c.name.slice(-5),+c.start.toFixed(2),+c.len.toFixed(2),c.row])"))
r.shot("v1"); print("heights",ev("heights().map(h=>h[1]).join()"),"P",ev("[P.w,P.h,P.fps]"))
# main stays put
ev("sel=new Set([onRow(0)[0].id]),goTo(0.5),redraw(),panel(true)"); time.sleep(.4); s=v.locator("#stage").bounding_box(); g.mouse.move(s["x"]+s["width"]/2,s["y"]+s["height"]/2); g.mouse.down(); g.mouse.move(s["x"]+s["width"]/2+60,s["y"]+s["height"]/2+30,steps=4); g.mouse.up(); print("main after dragging",ev("onRow(0).map(c=>[c.x,c.y])")); r.shot("v2")
# transitions
print("cuts",v.locator("#cuts button").count()); v.locator("#cuts button").first.click(); time.sleep(.2); r.shot("v3"); v.locator(".menu button:has-text('Slide')").click(); time.sleep(.6); r.shot("v4"); ev("stop()")
print("joins",ev("joins().map(j=>[j.how,j.half,j.at])"))
v.locator("#name").click(); g.keyboard.type("Montage"); g.keyboard.press("Enter"); time.sleep(.7); print("kept",v.locator("#name").inner_text()); 
g.evaluate("go('library')"); time.sleep(5.5); fr("library").locator("#tabs button:has-text('WIP')").click(); time.sleep(.8); r.shot("v5")
g.evaluate("go('video-editor')"); ev("blankProject()"); print("blank",ev("P.clips.length")); g.evaluate("go('library')"); fr("library").locator(".file .shot").first.click(); g.wait_for_function("room==='video-editor'"); until("P.clips.length===4"); print("resumed",ev("[title,joins().length]"))
v.locator("#go").click(); v.locator("#out-go").click(); until("view.job.state==='done'||view.job.state==='failed'",60000); print(ev("view.job.text"))
from PIL import Image, ImageChops, ImageStat
F=subprocess.run(["venv/bin/python","-c","import imageio_ffmpeg as i;print(i.get_ffmpeg_exe())"],capture_output=True,text=True).stdout.strip(); O="dev/shots/"
ev("P.clips=P.clips.filter(c=>c.row===0),arrange(),commit()")
for how in ("fade","wipe","circle"):
    ev(f"onRow(0).slice(1).forEach(c=>c.tr={{do:'{how}',d:1}}),sel=new Set(),commit(),panel(true)")
    n=ev("view.job.saved||''"); v.locator("#go").click(); v.locator("#out-go").click(); until(f"view.job.state==='failed'||view.job.state==='done'&&view.job.saved!=={json.dumps(n)}",90000); got=ev("view.job.saved")
    if not got: print(how,ev("view.job.text")); continue
    res=[]
    for at in (5.6,5.9,6.0,6.3,6.45):
        ev(f"goTo({at}+0.5/P.fps)"); time.sleep(.7); s=v.locator("#stage").bounding_box(); b=ev("[box.x,box.y,box.k]"); g.screenshot(path=O+"c.png"); a=Image.open(O+"c.png").convert("RGB").crop((round(s["x"]+b[0]),round(s["y"]+b[1]),round(s["x"]+b[0]+1280*b[2]),round(s["y"]+b[1]+720*b[2])))
        subprocess.run([F,"-y","-loglevel","error","-ss",str(at),"-i",got,"-frames:v","1",O+"d.png"]); d=Image.open(O+"d.png").convert("RGB").resize(a.size); res.append(round(sum(ImageStat.Stat(ImageChops.difference(a,d)).mean)/3,1))
        if at==6.3: w_=Image.new("RGB",(a.width*2,a.height)); w_.paste(a,(0,0)); w_.paste(d,(a.width,0)); w_.save(O+f"tr-{how}.png")
    dur=subprocess.run([F,"-i",got],capture_output=True,text=True).stderr.split("Duration: ")[1][:11]
    print(how,"difference",res,dur,ev("total()"))
r.end()
