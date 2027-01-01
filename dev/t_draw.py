from harness import *
import time
M=S/"media"; F="dev/shots/small30.webm"
import glob; ff=__import__("ffmpeg").tool()
if not Path(F).exists(): subprocess.run([ff,"-y","-loglevel","error","-f","lavfi","-i","testsrc2=s=480x270:r=30:d=20","-c:v","libvpx","-b:v","1M","-deadline","realtime","-cpu-used","8",F])
r=Run("video-editor",(1000,640)); g=r.g; r.do("arrive",[F]); g.wait_for_function("P.clips.length===1"); time.sleep(3)
c=g.context.new_cdp_session(g); c.send("Performance.enable"); m=lambda: {x["name"]:x["value"] for x in c.send("Performance.getMetrics")["metrics"]}
g.evaluate("()=>{window.paints=0;const p=paintStage;window.paintStage=paintStage=()=>{paints++;p()}}")
for fast in (0,1):
    if fast: g.evaluate("()=>{window.requestAnimationFrame=(f)=>setTimeout(()=>f(performance.now()),4)}")
    g.evaluate("()=>{T=0;play()}"); time.sleep(1); a=m(); g.evaluate("()=>{paints=0}"); time.sleep(5); b=m(); print("fast screen" if fast else "60 Hz screen","paints/s %.0f, script %.0f ms/s, all work %.0f ms/s"%(g.evaluate("paints")/5,(b["ScriptDuration"]-a["ScriptDuration"])*200,(b["TaskDuration"]-a["TaskDuration"])*200)); g.evaluate("()=>{stop()}"); time.sleep(.5)
r.end()
