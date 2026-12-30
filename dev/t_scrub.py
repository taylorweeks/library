from harness import *
import time, sys
r=Run("video-editor",(1366,820),dark=True); g=r.g; M=S/"media"
r.do("arrive",[str(M/"long.webm")]); g.wait_for_function("P.clips.length===1"); time.sleep(2); g.wait_for_function("links.get(P.clips[0].src+`|light`)",timeout=60000); g.evaluate("whole()"); time.sleep(.5)
g.evaluate("""()=>{window.SEEN=[];const c=surface(32,18),k=c.getContext('2d',{willReadFrequently:true});window.LOOK=setInterval(()=>{k.drawImage(stage,box.x*dpr,box.y*dpr,P.w*box.k*dpr,P.h*box.k*dpr,0,0,32,18);const d=k.getImageData(0,0,32,18).data;let h=0,lum=0;for(let i=0;i<d.length;i+=4){h=(h*31+d[i]*3+d[i+1]*5+d[i+2])|0;lum+=d[i]+d[i+1]+d[i+2]}SEEN.push([h,lum<4000])},30)}""")
b=g.locator("#ruler").bounding_box(); y=b["y"]+10; g.mouse.move(b["x"]+60,y); g.mouse.down(); t=time.time()
for i in range(120): g.mouse.move(b["x"]+60+i*8,y); time.sleep(.025)
long=time.time()-t; seen=g.evaluate("SEEN.slice()"); g.mouse.up(); time.sleep(1); print("drag",round(long,1),"s; different pictures",len({h for h,_ in seen}),"of",len(seen),"looks; blank",sum(x for _,x in seen)); print("end T",g.evaluate("T"),"video at",g.evaluate("[...pool.values()][0].v.currentTime")); r.shot("scrub"); r.end()
