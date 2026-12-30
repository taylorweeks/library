from harness import *
import time
r=Run("video-editor",(1366,820),dark=True); g=r.g; M=S/"media"
r.do("arrive",[str(M/"clip1.webm"),str(M/"clip2.webm"),str(M/"walk.webm"),str(M/"song.mp3")]); g.wait_for_function("P.clips.length===4"); time.sleep(1); g.evaluate("whole(),sel=new Set(),panel(true)"); g.evaluate("goTo(1),addText(),sel=new Set(),redraw(),panel(true)"); time.sleep(.5)
b=g.locator("#lane").bounding_box(); y=b["y"]+b["height"]-14; sel=lambda: g.evaluate("[...sel].map(i=>byId(i).name)")
g.mouse.move(b["x"]+30,y); g.mouse.down(); g.mouse.move(b["x"]+400,b["y"]+130,steps=6); g.mouse.move(b["x"]+700,b["y"]+90,steps=6); r.shot("box"); print("box",sel()); g.mouse.up(); time.sleep(.3); r.shot("box2")
g.mouse.click(b["x"]+500,y); time.sleep(.2); print("click clears",sel(),round(g.evaluate("T"),2))
g.mouse.move(b["x"]+900,y); g.mouse.down(); g.mouse.move(b["x"]+10,b["y"]+30,steps=8); g.mouse.up(); print("all",sel()); g.keyboard.press("Delete"); time.sleep(.3); print("left",g.evaluate("P.clips.length")); g.keyboard.press("Control+z"); time.sleep(.3); print("back",g.evaluate("P.clips.length"))
g.evaluate("sel=new Set([onRow(0)[0].id,onRow(0)[1].id]),redraw(),panel(true)"); Y=g.evaluate("rows.find(r=>r.r===0).y+rows.find(r=>r.r===0).h/2"); X=b["x"]+200; g.mouse.move(X,b["y"]+Y); g.mouse.down(); g.mouse.move(X+560,b["y"]+Y,steps=8); g.mouse.up(); time.sleep(.3); print("moved together",g.evaluate("onRow(0).map(c=>c.name)"),sel())
g.keyboard.down("Shift"); g.mouse.move(b["x"]+100,y); g.mouse.down(); g.mouse.move(b["x"]+300,y,steps=5); g.mouse.up(); g.keyboard.up("Shift"); print("range",g.evaluate("range&&range.map(v=>+v.toFixed(1))")); r.end()
