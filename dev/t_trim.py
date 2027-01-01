"""Trimming a clip in Clips: the ends, the keys, the two sounds, copying and saving, and that not a picture is off."""
import os, stat, tempfile
bin_=tempfile.mkdtemp(); open(bin_+"/gio","w").write('#!/bin/sh\nmv "$2" "'+bin_+'/"\n'); os.chmod(bin_+"/gio",0o755); os.environ["PATH"]=bin_+":"+os.environ["PATH"]
from harness import *
import time, re, media, capture, ffmpeg
r=Run("clip-recorder",(1000,720),dark=True); g=r.g; bad=[]; home=Path(r.home,"home/Videos/Studio/Clips/Rocket League"); home.mkdir(parents=True); clip=home/"Goal.mp4"
def ok(what,yes): print("ok  " if yes else "BAD ",what); yes or bad.append(what)
# every picture has its own brightness, the game is a low tone and the voice a high one
media.run(["-f","lavfi","-i","color=black:s=320x180:r=60:d=10,format=yuv420p,geq=lum='16+mod(N,50)*4':cb=128:cr=128","-f","lavfi","-i","sine=f=200:d=10","-f","lavfi","-i","sine=f=3000:d=10","-map","0:v",*capture.mixed([1,2]),"-c:v","libx264","-preset","ultrafast","-crf","10","-g","60",str(clip)])
def ids(p): return [round((b-16)/4)%50 for b in subprocess.run([ffmpeg.tool(),"-v","error","-i",str(p),"-map","0:v","-fps_mode","passthrough","-vf","extractplanes=y,crop=1:1:100:100","-f","rawvideo","-"],capture_output=True).stdout]
def tone(p,track,f): return float(re.findall(r"mean_volume: (-?[\d.]+|-inf)",subprocess.run([ffmpeg.tool(),"-hide_banner","-i",str(p),"-map",f"0:a:{track}","-af",f"bandpass=f={f}:w=50,volumedetect","-f","null","-"],capture_output=True,text=True).stderr)[0].replace("-inf","-99"))
about=media.probe(clip); ok(f"three sounds side by side ({about.sounds})",about.sounds==3); ok("the first has both",tone(clip,0,200)>-40 and tone(clip,0,3000)>-40); ok("game by itself",tone(clip,1,200)>-40 and tone(clip,1,3000)<-60); ok("voice by itself",tone(clip,2,3000)>-40 and tone(clip,2,200)<-60)
r.do("arrive",[]); g.wait_for_selector(".clip"); g.click(".clip .shot"); g.wait_for_function("film&&film.v.currentTime>0.3"); r.shot("trim1"); ok("it plays",not g.evaluate("film.v.paused")); ok("nothing to save yet",g.is_disabled("#v-save"))
b=g.locator("#lane").bounding_box(); X=lambda t: b["x"]+b["width"]*t/10; y=b["y"]+27
def drag(sel,t): h=g.locator(sel).bounding_box(); g.mouse.move(h["x"]+6,y); g.mouse.down(); g.mouse.move(X(t)-20,y,steps=4); g.mouse.move(X(t),y,steps=4); g.mouse.up(); time.sleep(.2)
drag("#part .l",2.5); drag("#part .r",7.25); f=g.evaluate("[film.from,film.to]"); ok(f"both ends dragged {f}",abs(f[0]-2.5)<.05 and abs(f[1]-7.25)<.05); r.shot("trim2")
g.mouse.click(X(4),y); time.sleep(.2); g.keyboard.press("i"); g.mouse.click(X(6),y); time.sleep(.2); g.keyboard.press("o"); f=g.evaluate("[film.from,film.to]"); ok(f"I and O {f}",abs(f[0]-4)<.05 and abs(f[1]-6)<.05)
g.keyboard.press("Space"); g.wait_for_function("film.v.paused&&film.v.currentTime>5",timeout=8000); time.sleep(.1); ok("plays only that part",abs(g.evaluate("film.v.currentTime")-f[1])<.1)
g.locator("#levels input").nth(1).evaluate("(l)=>{l.value=0;l.dispatchEvent(new Event('input'))}"); ok("each sound by itself from then on",g.evaluate("film.v.muted&&film.sounds.length===2&&film.sounds[1].volume===0")); r.shot("trim3")
first=round(f[0]*60)%50; many=round((f[1]-f[0])*60); g.click("#v-save"); g.wait_for_function("!film"); time.sleep(1.5); got=ids(clip); ok(f"the right pictures, all of them ({len(got)} of {many}, from {got[0]}, wanted {first})",got[0]==first and abs(len(got)-many)<=1 and all((y_-x)%50==1 for x,y_ in zip(got,got[1:])))
ok("the voice is gone, the game isn't",tone(clip,0,3000)<-60 and tone(clip,0,200)>-40); ok("still three sounds",media.probe(clip).sounds==3); ok("the whole one is in the bin",Path(bin_,"Goal.mp4").exists()); ok("still one clip in the list",g.locator(".clip").count()==1 and len(list(home.iterdir()))==1); g.wait_for_function("document.querySelector('.clip .shot span').textContent==='0:02'",timeout=9000); ok("its length is new",True)
r.end(); print("All good" if not bad else f"BAD: {bad}")
