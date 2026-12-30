from harness import *
import time, shutil
M=S/"media"; r=Run("studio",(1366,820),dark=True); g=r.g; root=Path(r.home,"home/Videos/Studio"); L=next(x for x in g.frames if "/library/" in x.url)
for a,b in (("clip1.webm","Clips/Rocket League/Goal 1.webm"),("clip2.webm","Clips/Rocket League/Goal 2.webm"),("walk.webm","Clips/Minecraft/House.webm"),("song.mp3","Downloaded/Audio/Vine boom.mp3"),("clip2.webm","Downloaded/Video/Arcade.webm"),("clip1.webm","Finished Projects/Videos/Best.webm"),("face.png","Finished Projects/Pictures/Face.png"),("clip1.webm","Recordings/Screen.webm")): (root/b).parent.mkdir(parents=True,exist_ok=True); shutil.copy(M/a,root/b); time.sleep(.02)
names=lambda: L.evaluate("[[...document.querySelectorAll('.fold .title')].map(t=>t.textContent),[...document.querySelectorAll('.file .title')].map(t=>t.textContent),$('way').innerText.replaceAll('\\n',' > ')]")
W=lambda js: L.wait_for_function(js,timeout=15000)
W("view.files.length===8"); g.wait_for_timeout(1500); r.shot("fold1"); print("home",names())
L.get_by_role("button",name="Clips, 3 files").click(); W("view.way.length===1"); g.wait_for_timeout(700); r.shot("fold2"); print("clips",names())
L.get_by_role("button",name="Rocket League, 2 files").click(); W("view.way.length===2"); g.wait_for_timeout(500); r.shot("fold3"); print("game",names())
g.keyboard.press("Backspace"); W("view.way.length===1"); print("back",names()[2]); L.locator("#way button").first.click(); W("!view.way.length"); print("home",names()[2]=="" )
L.get_by_role("button",name="WIP Projects").click(); W("view.way.length===1"); L.get_by_role("button",name="Videos, empty").click(); W("view.way.length===2"); g.wait_for_timeout(300); print("empty:",L.inner_text("#empty")); g.keyboard.press("Escape"); W("view.way.length===1"); g.keyboard.press("Escape"); W("!view.way.length")
L.locator("#find").fill("goal"); W("view.searching&&view.files.length===2"); g.wait_for_timeout(200); print("search",names()); g.keyboard.press("Escape"); W("!view.searching"); print("cleared",len(names()[0]))
mine=Path(r.home,"My stuff/Deep"); mine.mkdir(parents=True); (mine/"Nothing").mkdir(); shutil.copy(M/"walk.webm",mine/"w.webm"); r.do("arrive",[str(mine.parent)],{"how":"dropped"}); W("view.way.length===1&&view.folders.length"); print("own folder",names())
r.end()
