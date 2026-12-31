"""The shortcuts of the two editors, with real keys."""
from harness import *
import time
M=S/"media"; r=Run("video-editor",(1366,820),dark=True); g=r.g; bad=[]
def ok(what,yes): print("ok  " if yes else "BAD ",what); yes or bad.append(what)
def key(k): g.keyboard.press(k); time.sleep(.35)
clips=lambda: g.evaluate("onRow(0).map(c=>[+c.start.toFixed(2),+c.len.toFixed(2)])"); T=lambda: round(g.evaluate("T"),2); at=lambda t: (g.evaluate(f"goTo({t})"),time.sleep(.15))
r.do("arrive",[str(M/"clip1.webm"),str(M/"clip2.webm")]); g.wait_for_function("P.clips.length===2"); time.sleep(1); g.mouse.click(700,560); g.evaluate("sel=new Set(),redraw(),panel(true)"); was=clips(); print(was)
at(2); key("Control+b"); ok("Ctrl+B splits",clips()[:2]==[[0,2],[2,round(was[0][1]-2,2)]]); key("Control+z"); ok("Ctrl+Z undoes",clips()==was); key("Control+Shift+z"); ok("Ctrl+Shift+Z does it again",len(clips())==3); key("Control+z")
at(2); key("Control+k"); ok("Ctrl+K splits",len(clips())==3); key("Control+z"); at(2); key("s"); ok("S splits",len(clips())==3); key("Control+z")
at(2); key("q"); ok("Q trims what's before, and the line goes along",clips()[0]==[0,round(was[0][1]-2,2)] and T()==0 and len(clips())==2); key("Control+z"); ok("undone in one",clips()==was)
at(2); key("w"); ok("W trims what's after",clips()[0]==[0,2] and len(clips())==2 and clips()[1][0]==2); key("Control+z"); ok("undone in one",clips()==was)
at(6); key("j"); ok("J goes back 5 s",T()==1); key("l"); time.sleep(.4); ok("L plays",g.evaluate("playing")); key("k"); ok("K stops",not g.evaluate("playing")); key("Space"); ok("Space plays",g.evaluate("playing")); key("Space")
z=g.evaluate("Z"); key("Control+="); ok("Ctrl+= zooms in",g.evaluate("Z")>z); key("Control+-"); key("Control+-"); ok("Ctrl+- zooms out",g.evaluate("Z")<z); g.evaluate("zoomTo(300)"); key("Shift+Z"); a=g.evaluate("Z"); g.evaluate("zoomTo(300)"); key("Control+0"); ok("Shift+Z and Ctrl+0 show all of it",a==g.evaluate("Z")<300)
g.evaluate("sel=new Set([onRow(0)[0].id]),redraw(),panel(true)"); n=g.evaluate("P.clips.length"); key("Control+c"); at(3); key("Control+v"); ok("Ctrl+C and Ctrl+V",g.evaluate("P.clips.length")==n+1); key("Control+z"); key("Control+a"); ok("Ctrl+A",g.evaluate("sel.size")==n); key("Escape"); ok("Esc",g.evaluate("sel.size")==0)
key("Control+m"); ok("Ctrl+M exports",g.evaluate("!!document.querySelector('dialog[open]')")); key("Escape"); key("Control+o"); ok("Ctrl+O shows the projects",g.locator(".menu").count()==1); key("Escape"); g.mouse.click(700,560); key("Control+n"); ok("Ctrl+N begins a new one",g.evaluate("P.clips.length")==0); r.end()
r=Run("photo-editor",(1200,760),dark=True); g=r.g; r.do("arrive",[str(M/"scene.png"),str(M/"face.png")]); g.wait_for_function("doc?.layers.length===2"); time.sleep(.8); L=lambda: g.evaluate("doc.layers.map(l=>l.name)")
key("Control+j"); ok("Ctrl+J duplicates",len(L())==3); key("Control+z"); names=L(); g.evaluate("picked=doc.layers[1].id,draw(),panel()"); key("Control+["); ok("Ctrl+[ moves the layer down",L()==names[::-1]); key("Control+]"); ok("Ctrl+] moves it up",L()==names)
key("5"); ok("5 is half see-through",g.evaluate("current().o")==.5); key("0"); ok("0 is solid",g.evaluate("current().o")==1); z=g.evaluate("zoom"); key("Control+="); ok("Ctrl+= zooms in",g.evaluate("zoom")>z); key("Control+-"); key("Control+-"); ok("Ctrl+- zooms out",g.evaluate("zoom")<z); key("Control+0"); ok("Ctrl+0 fits",abs(g.evaluate("zoom")-z)<.01)
key("b"); ok("B draws",g.evaluate("tool")=="pen"); key("Control+t"); ok("Ctrl+T moves and resizes",g.evaluate("tool")=="move"); key("Control+n"); ok("Ctrl+N offers sizes",g.locator(".menu").count()==1); r.end(); print("All good" if not bad else f"BAD: {bad}")
