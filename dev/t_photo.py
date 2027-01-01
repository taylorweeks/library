from harness import *
import time
from PIL import Image
r=Run("photo-editor",(1180,760)); g=r.g; r.shot("ph0")
r.do("arrive",[str(S/"media/scene.png")]); g.wait_for_function("doc&&doc.layers.length===1"); r.do("arrive",[str(S/"media/face.jpg")]); g.wait_for_function("doc.layers.length===2"); time.sleep(.3)
box=g.eval_on_selector("#stage","e=>{const r=e.getBoundingClientRect();return[r.x,r.y]}")
def at(x,y): z=g.evaluate("[zoom,ox,oy]"); return box[0]+x*z[0]+z[1], box[1]+y*z[0]+z[2]
def drag(a,b,steps=8,**k):
    g.mouse.move(*at(*a)); g.mouse.down(); g.mouse.move(*at(*b),steps=steps); g.mouse.up()
print(g.evaluate("[picked===doc.layers[1].id, doc.layers[1].x, doc.layers[1].sx]"))
g.keyboard.press("w"); g.mouse.click(*at(600-190,400-190)); time.sleep(.3)   # white corner goes
print("steps",g.evaluate("doc.layers[1].steps"))
g.keyboard.press("v"); drag((600,400),(300,250)); print("moved",g.evaluate("[doc.layers[1].x,doc.layers[1].y]"))
c=g.evaluate("corners(doc.layers[1])[4]"); g.mouse.move(box[0]+c[0],box[1]+c[1]); g.mouse.down(); g.mouse.move(box[0]+c[0]-40,box[1]+c[1]-40,steps=5); g.mouse.up(); print("scaled",g.evaluate("doc.layers[1].sx"))
c=g.evaluate("turner(doc.layers[1])"); g.mouse.move(box[0]+c[0],box[1]+c[1]); g.mouse.down(); g.mouse.move(box[0]+c[0]+60,box[1]+c[1]+20,steps=5); g.mouse.up(); print("turned",g.evaluate("doc.layers[1].r"))
g.keyboard.press("t"); time.sleep(.2); g.keyboard.type("Hello\nworld"); g.mouse.click(*at(1190,790)); time.sleep(.2); drag((600,400),(800,650)); print("text",g.evaluate("doc.layers[2].text.words"))
r.shot("ph1")
g.keyboard.press("u"); g.select_option("#props select","arrow"); drag((500,150),(700,330)); 
g.keyboard.press("r"); drag((860,90),(1000,230))
g.evaluate("picked=null"); g.keyboard.press("b"); drag((60,700),(420,740),20); drag((60,740),(420,700),20)
print("layers",g.evaluate("doc.layers.map(l=>l.type+':'+l.name)")); r.shot("ph2")
g.keyboard.press("Control+e"); time.sleep(.3); g.keyboard.press("Enter"); g.wait_for_function("document.getElementById('notice').textContent.startsWith('Saved')"); print(g.inner_text("#notice"))
out=next(Path(r.home,"home/Videos/Studio/Finished Projects/Pictures").glob("*.png")); im=Image.open(out).convert("RGB"); print(out.name,im.size); im.save("dev/shots/ph-out.png")
g.keyboard.press("c"); time.sleep(.1); g.select_option("#props select","1:1") if False else g.select_option("#props select","Square"); time.sleep(.2); r.shot("ph3"); g.keyboard.press("Escape"); g.keyboard.press("c"); drag((100,100),(700,500)); g.keyboard.press("Enter"); time.sleep(.2); print("cropped",g.evaluate("[doc.w,doc.h]"))
n=0
while not g.is_disabled("#undo") and n<60: g.click("#undo"); n+=1
print("undone",n,g.evaluate("doc&&[doc.w,doc.h,doc.layers.length]"))
while not g.is_disabled("#redo"): g.click("#redo")
print("redone",g.evaluate("[doc.w,doc.h,doc.layers.length]")); time.sleep(.8)
g.reload(); time.sleep(3); print(g.evaluate("[String(doc),started,project,hinting,document.getElementById(\"hint\").textContent]"), r.do("list_projects")); print("reopened",g.evaluate("[doc.w,doc.h,doc.layers.length]"))
g.keyboard.press("l"); print("lasso on",g.evaluate("current()?.name"))
r.end()
