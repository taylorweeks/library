from harness import *
import time, subprocess
os.environ["SUITE_TEST_GAME"]="Rocket League"
r=Run("clip-recorder",(680,620)); g=r.g; r.do("turn",True); g.wait_for_function("view.running",timeout=20000); r.do("set_option","length","15 seconds"); time.sleep(8); t=time.time(); g.click("#go"); g.wait_for_selector(".clip",timeout=15000); print("saved in",round(time.time()-t,1)); time.sleep(12); g.click("#go"); g.wait_for_function("document.querySelectorAll('.clip').length===2",timeout=15000); time.sleep(1); r.shot("k1")
for p in Path(r.home,"home/Videos/Studio/Clips").rglob("*.mp4"): print(p.parent.name,p.name,subprocess.run(["ffprobe","-v","error","-count_frames","-show_entries","stream=codec_name,duration,nb_read_frames,avg_frame_rate","-of","csv",str(p)],capture_output=True,text=True).stdout.strip())
r.end()
