from harness import *
import time,sys,ffmpeg
sys.path.insert(0,str(REPO)); import media
os.environ["SUITE_TEST_GAME"]="Rocket League"
def go(app):
    r=Run(app,(1257,802) if app=="studio" else (820,720),dark=True); g=r.g
    if app=="studio":
        g.wait_for_function("document.querySelector('iframe[data-room=library]')?.contentDocument?.body?.dataset.ready==='yes'"); time.sleep(.5); g.keyboard.press("Control+6"); g.wait_for_function("document.querySelector('iframe[data-room=recorder]')?.contentDocument?.body?.dataset.ready==='yes'"); f=g.frames[-1]
        f=next(x for x in g.frames if "/recorder/" in x.url)
    else: f=g.main_frame
    out=Path(r.home,"home/Videos/Studio/Recordings"); f.evaluate("api.set_option('tuck',false)")
    for src in ("screen","camera","both"):
        f.click(f"[data-source={src}]"); time.sleep(1.2)
        if src!="screen": f.wait_for_function("stream!==null",timeout=10000)
        r.shot(f"rec-{app}-{src}"); before=set(out.rglob("*.mp4")); f.click("#go"); time.sleep(1.4); 
        if src=="both": r.shot(f"rec-{app}-count")
        f.wait_for_function("view.state==='on'",timeout=20000)
        if app=="studio" and src=="camera": g.keyboard.press("Control+1"); time.sleep(4); print("rail shows it",g.evaluate("document.querySelector('nav .live')?.textContent")); r.do("bring","x") if 0 else g.keyboard.press("Control+6"); time.sleep(1)
        else: time.sleep(5)
        r.shot(f"rec-{app}-{src}-on"); t=f.inner_text("#live"); f.click("#go"); f.wait_for_function("view.state==='off'",timeout=60000)
        new=list(set(out.rglob("*.mp4"))-before); m=media.probe(new[0]) if new else None; print(app,src,t.strip(),[str(n.relative_to(out)) for n in new], "RIGHT" if new and all((n.parent.name=="Rocket League" and n.name.startswith("Rocket League "))==(src!="camera") for n in new) else "BAD place",m and (m.width,m.height,round(m.duration,2),m.codec,m.sound_codec),"notice:",f.inner_text("#notice") if f.is_visible("#notice") else "")
        if new: subprocess.run([ffmpeg.tool(),"-loglevel","error","-y","-ss","2","-i",str(new[0]),"-frames:v","1",f"dev/shots/rec-{app}-{src}-made.png"])
        time.sleep(1.1)
    f.click("#go"); time.sleep(1); f.click("#go"); f.wait_for_function("view.state==='off'",timeout=9000); time.sleep(.6); r.shot(f"rec-{app}-end"); print("cancelled, still",len(list(out.rglob('*.mp4'))),"listed",f.evaluate("view.recordings.map(x=>x.name)"))
    r.end()
go("recorder"); go("studio")
