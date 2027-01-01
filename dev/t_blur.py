"""Motion blur in the video editor: python dev/t_blur.py A_VIDEO Medium WHERE_THE_RESULT_GOES.mp4"""
from harness import *
import time, media, shutil
src=Path(sys.argv[1]); r=Run("video-editor",(1366,820),dark=True); g=r.g; r.do("arrive",[str(src)]); g.wait_for_function("P.clips.length===1",timeout=20000); time.sleep(1); print("project",g.evaluate("[P.w,P.h,P.fps]"))
g.evaluate("sel=new Set([P.clips[0].id]),redraw(),panel(true)"); g.click("button:has-text('Effects')"); g.click(".cards button:has-text('Motion blur')"); time.sleep(.3); r.shot("blur1"); t=time.time(); g.click(f".menu button:has-text('{sys.argv[2]}')"); g.wait_for_function("P.clips[0].melted||!$('hint').hidden",timeout=90000); print("took",round(time.time()-t,1),"s;",g.evaluate("$('hint').textContent"),g.evaluate("[P.clips[0].name,P.clips[0].len]")); time.sleep(1); r.shot("blur2")
made=g.evaluate("P.clips[0].src"); print(media.probe(made)); shutil.copy(made,sys.argv[3]); g.evaluate("motionBlur([P.clips[0]],0)"); g.wait_for_function("!P.clips[0].melted"); print("back to",g.evaluate("[P.clips[0].src.split('/').pop(),P.clips[0].in]")); r.end()
