from harness import *
import time
M=S/"media"
r=Run("video-editor",(1366,820),dark=True); g=r.g
r.do("arrive",[str(M/"clip1.webm"),str(M/"song.mp3")]); g.wait_for_function("P.clips.length===2"); time.sleep(1)
def fin(): g.wait_for_function("['done','failed'].includes(view.job.state)",timeout=90000); print("  ",g.inner_text("#job")); return Path(g.evaluate("view.job.saved||''"))
g.keyboard.press("Control+e"); g.wait_for_selector("#exports[open]"); time.sleep(.3); r.shot("out1"); print("named",g.input_value("#as"),g.inner_text("#ending"),g.inner_text("#where"))
g.keyboard.type("My best goal: part 1"); g.keyboard.press("Enter"); time.sleep(.6); print("while",[p.name for p in Path(g.evaluate("view.options.folder")).iterdir()], g.inner_text("#job")); a=fin(); print(a.name,a.stat().st_size,[p.name for p in a.parent.iterdir()])
g.click("#go"); print("remembers",g.input_value("#as")); g.select_option("#steps","2"); g.select_option("#quality","720"); g.fill("#as","small"); g.click("#out-go"); time.sleep(.5); b=fin(); print(b.name,b.stat().st_size)
g.click("#go"); g.select_option("#format","mp3"); time.sleep(.4); r.shot("out2"); print("mp3 rows",g.evaluate("[...document.querySelectorAll('#exports .line')].filter(l=>!l.hidden).map(l=>l.innerText.split('\\n')[0])"),g.inner_text("#ending")); g.click("#out-go"); time.sleep(.5); c=fin(); print(c.name)
g.click("#go"); g.select_option("#format","small"); time.sleep(.4); print("small",g.evaluate("[...document.querySelectorAll('#exports .line')].filter(l=>!l.hidden).map(l=>l.innerText.split('\\n')[0])")); g.fill("#limit","2"); g.keyboard.press("Enter"); time.sleep(.6); d=fin(); print(d.name,d.stat().st_size)
g.click("#go"); g.keyboard.press("Escape"); time.sleep(.2); print("closed",not g.evaluate("$('exports').open")); g.click("#go"); g.click("#out-no"); print("nothing made",g.evaluate("view.job.state")); r.end()
r=Run("photo-editor",(1180,760)); g=r.g; r.do("arrive",[str(M/"face.png")]); g.wait_for_function("window.doc&&doc.layers.length"); time.sleep(.5)
g.keyboard.press("Control+e"); g.wait_for_selector("#exports[open]"); time.sleep(.3); r.shot("out3")
for f,k,q in (("PNG","0.5",None),("JPG","1","0"),("JPG","0.25","2"),("AVIF","1","1")):
    if not g.evaluate("$('exports').open"): g.click("#go")
    g.select_option("#format",f); time.sleep(.3); g.select_option("#scale",k); q and g.select_option("#steps",q); g.fill("#as",f"face {f} {k}"); g.evaluate("savedPath=''"); g.click("#out-go"); g.wait_for_function("savedPath&&!$('go').disabled",timeout=30000); p=Path(g.evaluate("savedPath")); print(p.name,p.stat().st_size,g.inner_text("#notice"))
r.end()
