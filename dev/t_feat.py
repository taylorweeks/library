from harness import *
import time, shutil, json, sys
h=tempfile.mkdtemp(prefix="t-"); M=S/"media"; O="dev/shots/"
Path(h,"shared","parts").mkdir(parents=True); shutil.copy("/tmp/parts/isnet.onnx",Path(h,"shared/parts/isnet-general-use.onnx"))
r=Run("studio",(1366,820),dark=True,home=h); g=r.g
fr=lambda id: g.frame_locator(f"iframe[data-room={id}]")
def ev(id,js): return g.evaluate(f"frames.get('{id}').contentWindow.eval({json.dumps(js)})")
def until(id,js,t=30000): g.wait_for_function(f"frames.get('{id}').contentWindow.eval({json.dumps(js)})",timeout=t)
def ready(id): g.wait_for_function(f"document.querySelector('iframe[data-room={id}]')?.contentDocument?.body?.dataset.ready==='yes'",timeout=20000)
if "photo" in sys.argv:
    g.evaluate("go('photo-editor')"); ready("photo-editor"); r.do("arrive",[str(M/"face.jpg")]); A=fr("photo-editor"); until("photo-editor","doc&&doc.layers.length===1"); time.sleep(.6); r.shot("p1"); print("undefined shapes",ev("photo-editor","[...document.querySelectorAll('svg')].filter(s=>s.innerHTML.includes('undefined')).length"))
    A.locator(".sides button:has-text('Color')").click(); time.sleep(.5); r.shot("p2"); A.locator(".looks button:has-text('Film')").click(); time.sleep(.4)
    A.locator(".sides button:has-text('Effects')").click(); ev("photo-editor","current().fx.outline=40,current().fx.shadow=60,current().sx=current().sy=.6,commit(),panelAgain()"); time.sleep(.4); r.shot("p3")
    A.locator(".sides button:has-text('Picture')").click(); t=time.time(); A.locator(".cards button:has-text('Remove background')").click(); until("photo-editor","current().path.includes('Cut out')",60000); print("cut out in",round(time.time()-t,1)); time.sleep(.5); r.shot("p4")
    r.do("arrive",[str(M/"scene.png")]); until("photo-editor","doc.layers.length===2"); ev("photo-editor","doc.layers.reverse(),doc.layers.shift(),0"); ev("photo-editor","doc=null,0"); r.do("arrive",[str(M/"scene.png")]); until("photo-editor","doc&&doc.layers.length===1"); time.sleep(.5)
    ev("photo-editor","setTool('heal'),view.options.size=60,0"); st=A.locator("#stage").bounding_box(); q=ev("photo-editor","[ox,oy,zoom,doc.w,doc.h]"); at=lambda x,y:(st["x"]+q[0]+x*q[3]*q[2],st["y"]+q[1]+y*q[4]*q[2]); g.mouse.move(*at(.78,.2)); r.shot("p5"); g.mouse.down(); g.mouse.move(*at(.80,.2),steps=4); g.mouse.move(*at(.78,.19),steps=4); g.mouse.up(); time.sleep(.8); r.shot("p6")
    A.locator("[data-tool=crop]").click(); time.sleep(.3); A.locator(".cards button:has-text('Turn right')").click(); time.sleep(.5); print("turned",ev("photo-editor","[doc.w,doc.h]")); r.shot("p7")
else:
    g.evaluate("go('video-editor')"); ready("video-editor"); V=fr("video-editor"); r.do("arrive",[str(M/"walk.webm"),str(M/"clip2.webm"),str(M/"song.mp3")]); until("video-editor","P.clips.length===3"); time.sleep(1.5); ev("video-editor","sel=new Set([onRow(0)[0].id]),goTo(1),redraw(),panel(true),0"); time.sleep(.5); r.shot("f1"); print("undefined shapes",ev("video-editor","[...document.querySelectorAll('svg')].filter(s=>s.innerHTML.includes('undefined')).length"))
    V.locator(".sides button:has-text('Color')").click(); time.sleep(.4); V.locator(".looks button:has-text('Film')").click(); time.sleep(.6); r.shot("f2")
    V.locator(".sides button:has-text('Effects')").click(); time.sleep(.3); r.shot("f3"); V.locator(".cards button:has-text('Slow motion')").click(); time.sleep(.5); ev("video-editor","stop(),0"); print("slow",ev("video-editor","onRow(0).map(c=>[+c.start.toFixed(2),+c.len.toFixed(2),+c.speed.toFixed(2)])")); V.locator("#undo").click(); time.sleep(.3)
    V.locator("#mark").click(); ev("video-editor","goTo(3)"); g.keyboard.press("m"); print("marks",ev("video-editor","P.marks"))
    ev("video-editor","sel=new Set([P.clips.find(c=>c.kind==='sound').id]),panel(true),0"); time.sleep(.3); r.shot("f4"); V.locator(".sides button:has-text('Sound')").click(); V.locator("button:has-text('Quieter under voices')").click(); time.sleep(1.5); print("hush",ev("video-editor","hushOf(P.clips.find(c=>c.kind==='sound')).slice(0,6)"))
    V.locator("#text").click(); time.sleep(.5); r.shot("f5"); V.locator(".sides button:has-text('Effects')").click(); V.locator(".cards button:has-text('Pop')").click(); time.sleep(.7); ev("video-editor","stop(),0"); print("pop",ev("video-editor","only().keys.length")); 
    n=ev("video-editor","P.clips.length"); ev("video-editor","goTo(1),0"); V.locator("#voice").click(); time.sleep(2.5); V.locator("#voice").click(); until("video-editor",f"P.clips.length==={n+1}"); print("voice",ev("video-editor","P.clips.filter(c=>c.name.startsWith('Voice')).map(c=>[c.start,+c.len.toFixed(1),c.row])"))
    V.locator("#captions").click(); time.sleep(.6); r.shot("f6"); print(V.locator(".menu").inner_text()); g.keyboard.press("Escape")
    ev("video-editor","sel=new Set([onRow(0)[0].id]),0"); t=time.time(); ev("video-editor","steady(only()),0"); until("video-editor","onRow(0)[0].name.includes('steady')||document.getElementById('hint').textContent",90000); print("steady",ev("video-editor","[onRow(0)[0].name,document.getElementById('hint').textContent]"),round(time.time()-t,1))
    ev("video-editor","""(()=>{for(let i=0;i<9;i++)P.clips.push({...START,id:newId(),kind:'text',name:'Caption',src:'',cap:true,row:4,start:i*1.0+.2,len:i%2?1.0:.7,y:.88,text:{words:'Line number '+i,font:'Arial',size:44,color:'#ffffff',bold:true,italic:false,align:'center',outline:4,outlineColor:'#000000',shadow:false,box:false,boxColor:'#000000'}});onRow(0)[0].blur=20;commit()})()"""); time.sleep(.5)
    V.locator("#go").click(); V.locator("#out-go").click(); until("video-editor","view.job.state==='done'||view.job.state==='failed'",120000); print(ev("video-editor","view.job.text")); got=ev("video-editor","view.job.saved")
    if got:
        from PIL import Image, ImageChops, ImageStat
        F=subprocess.run(["venv/bin/python","-c","import imageio_ffmpeg as i;print(i.get_ffmpeg_exe())"],capture_output=True,text=True).stdout.strip(); ev("video-editor","sel=new Set(),panel(true),redraw(),0"); ims=[]
        for at in (1.5,3.4,6.4):
            ev("video-editor",f"goTo({at}+.5/P.fps),0"); time.sleep(.8); s=V.locator("#stage").bounding_box(); b=ev("video-editor","[box.x,box.y,box.k,P.w,P.h]"); g.screenshot(path=O+"c.png"); a=Image.open(O+"c.png").convert("RGB").crop((round(s["x"]+b[0]),round(s["y"]+b[1]),round(s["x"]+b[0]+b[3]*b[2]),round(s["y"]+b[1]+b[4]*b[2])))
            subprocess.run([F,"-y","-loglevel","error","-ss",str(at),"-i",got,"-frames:v","1",O+"d.png"]); d=Image.open(O+"d.png").convert("RGB").resize(a.size); print("difference at",at,round(sum(ImageStat.Stat(ImageChops.difference(a,d)).mean)/3,1)); ims+=[a,d]
        w,h_=ims[0].size; o=Image.new("RGB",(w*2,h_*3)); [o.paste(x,((i%2)*w,(i//2)*h_)) for i,x in enumerate(ims)]; o.save(O+"feat.png")
r.end()
