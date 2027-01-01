"""How quick the editor and the Library are with a lot in them."""
from harness import *
import time, media, tempfile, shutil
M=S/"media"; r=Run("studio",(1600,900),dark=True); g=r.g; root=Path(r.home,"home/Videos/Studio"); d=root/"Downloaded/Video"; d.mkdir(parents=True,exist_ok=True)
for i in range(1500): os.link(M/"green.webm",d/f"File {i:04}.webm") if i else shutil.copy(M/"green.webm",d/"File 0000.webm")
def room(k,n): g.keyboard.press(f"Control+{k}"); g.wait_for_function(f"document.querySelector('iframe[data-room={n}]')?.contentDocument?.body?.dataset.ready==='yes'",timeout=20000); time.sleep(.5); return next(x for x in g.frames if f"/{n}/" in x.url)
L=room(1,"library"); t=time.time(); L.wait_for_function("view.folders.some(f=>f.count>1000)",timeout=20000); print("library sees 1500 files after",round(time.time()-t,1),"s"); L.evaluate("go(view.folders.find(f=>f.name==='Downloaded').path)"); time.sleep(.6); t=time.time(); L.evaluate("go(view.folders.find(f=>f.name==='Video').path)"); L.wait_for_function("view.files.length>10"); print("opens the folder",round((time.time()-t)*1000),"ms"); t=time.time(); L.fill("#find","File 12"); L.wait_for_function("view.searching&&view.files.length"); print("searches",round((time.time()-t)*1000),"ms")
print("show() again",L.evaluate("(()=>{const t=performance.now();for(let i=0;i<20;i++)show();return ((performance.now()-t)/20).toFixed(1)})()"),"ms")
V=room(2,"video-editor"); V.evaluate("(p)=>api.send('video-editor',p)",[str(M/"clip1.webm"),str(M/"clip2.webm"),str(M/"song.mp3")]) if False else None
r2=[str(M/x) for x in ("clip1.webm","clip2.webm","song.mp3")]; import urllib.request
urllib.request.urlopen(urllib.request.Request(r.url+"video-editor/do/arrive",json.dumps([r2]).encode())); V.wait_for_function("P.clips.length===3",timeout=20000); time.sleep(2)
V.evaluate("""()=>{ stop(); const a=onRow(0)[0], b=onRow(0)[1]; const many=[]; for(let i=0;i<80;i++){ const o=i%2?b:a; many.push({...clone(o),id:newId(),in:(i%10)*.3,len:1.2,start:0}); } for(const x of many) P.clips.push(x); P.clips=P.clips.filter(c=>c!==a&&c!==b); arrange(); for(let i=0;i<25;i++){ goTo(i*3.5); addText(); } commit(); sel=new Set(); redraw(); panel(true); whole(); }"""); time.sleep(4)
print("clips",V.evaluate("P.clips.length"),"long",V.evaluate("total().toFixed(0)"))
T=lambda what,code,n=20: print(f"{what:34}",V.evaluate(f"(()=>{{const t=performance.now();for(let i=0;i<{n};i++){{{code}}};return ((performance.now()-t)/{n}).toFixed(2)}})()"),"ms")
T("layout","layout()"); T("paint the ruler and clips","paintRuler();for(const c of P.clips)paintClip(c)"); T("draw the picture","T=i%90;paintStage()"); T("sync the players","T=i%90;sync()"); T("commit","P.back=i%2?'#000001':'#000000';commit()"); T("settings, nothing selected","panel(true)"); T("settings, a clip","sel=new Set([onRow(0)[i%80].id]);panel(true)")
print("players kept:",V.evaluate("[pool.size,document.querySelectorAll('video').length]"))
V.evaluate("goTo(0)"); time.sleep(1); j=V.evaluate("""()=>new Promise(done=>{let n=0,slow=0,last=performance.now(),worst=0;play();const f=(t)=>{const d=performance.now()-last;last=performance.now();n++;if(d>40)slow++;worst=Math.max(worst,d);if(T>12||n>1500){stop();done({frames:n,over40ms:slow,worst:Math.round(worst),T:+T.toFixed(1)})}else requestAnimationFrame(f)};requestAnimationFrame(f)})"""); print("playing 12 s over ten cuts",j); r.end()
