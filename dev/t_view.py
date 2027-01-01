from harness import *
import time, shutil
M=S/"media"; r=Run("studio",(1366,820),dark=True); g=r.g; root=Path(r.home,"home/Videos/Studio"); time.sleep(1)
f=lambda n: next(x for x in g.frames if f"/{n}/" in x.url)
for a,b in (("clip1.webm","Finished Projects/Videos/My goal.webm"),("face.png","Finished Projects/Pictures/Face.png"),("clip2.webm","Downloaded/Video/Raw.webm")): (root/b).parent.mkdir(parents=True,exist_ok=True); shutil.copy(M/a,root/b)
L=f("library"); L.get_by_label("Watch: My goal").wait_for(timeout=9000); L.get_by_label("Watch: My goal").click(); L.wait_for_function("$('v-box').firstChild?.currentTime>0.5",timeout=9000); r.shot("view1"); print("rooms open",[x.url.split('/')[-2] for x in g.frames])
g.keyboard.press("Escape"); time.sleep(.3); print("closed",L.evaluate("!$('viewer').open&&!$('v-box').firstChild"))
L.get_by_label("Look at: Face").click(); time.sleep(.5); r.shot("view2"); g.keyboard.press("Escape"); time.sleep(.3); L.get_by_label("Watch: My goal").click(button="right"); time.sleep(.3); print("finished menu",L.locator(".menu").inner_text().split("\n")); g.keyboard.press("Escape"); time.sleep(.3)
L.get_by_label("Edit: Raw").click(); g.wait_for_function("document.querySelector('iframe[data-room=video-editor]')?.contentDocument?.body?.dataset.ready==='yes'",timeout=9000); V=f("video-editor"); V.wait_for_function("P.clips.length===1",timeout=9000); print("raw opens in the editor:",V.evaluate("P.clips[0].name")); r.end()
