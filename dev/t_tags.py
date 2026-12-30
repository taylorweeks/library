from harness import *
import subprocess, shutil, time
d=Path(tempfile.mkdtemp()); f="/usr/local/bin/ffmpeg"
names=["Daft Someone - Night Drive (Official Video) [HD].mp3","02 Glass City.m4a","Third One.flac","Four.opus","Five.wav","Six.ogg","Seven.aiff"]
for i,n in enumerate(names): subprocess.run([f,"-loglevel","error","-y","-f","lavfi","-i",f"sine={300+i*50}:d=2","-ac","2",str(d/n)],check=True)
subprocess.run([f,"-loglevel","error","-y","-f","lavfi","-i","testsrc2=s=1280x720","-frames:v","1",str(d/"pic.png")],check=True)
r=Run("tag-editor",(980,640)); r.do("arrive",[str(d)]); r.g.wait_for_function("document.querySelectorAll('#songs tr').length===7")
time.sleep(.5); g=r.g
for i,n in enumerate(sorted(names)):   # each kind of file: write all fields, read again
    pass
import sys; sys.path.insert(0,str(REPO))
g.keyboard.press("Control+a"); g.fill("#f-album","Tëst <b>Album</b>"); g.press("#f-album","Enter"); g.fill("#f-year","2026"); g.press("#f-year","Enter"); g.fill("#f-genre","House"); g.press("#f-genre","Enter"); g.fill("#f-comment","hello"); g.press("#f-comment","Enter")
time.sleep(1); g.evaluate("getSelection().removeAllRanges(); document.activeElement.blur()")
r.do("arrive",[str(d/"pic.png")]); time.sleep(1.5)
g.click("#clean"); time.sleep(.6); g.click("#more"); time.sleep(.1); r.shot("tag1"); g.click("text=Number the tracks"); time.sleep(.8)
code="import sys;sys.path.insert(0,'.');import tagging,pathlib\nfor p in sorted(pathlib.Path(sys.argv[1]).iterdir()):\n  if p.suffix!='.png':\n    t=tagging.read(p);c=t.pop('cover');print(p.name,'|',t['title'],'|',t['artist'],'|',t['album'],t['year'],t['genre'],t['track'],t['comment'],len(c or b''))"
rd=lambda: print(subprocess.run([str(sys.executable),"-c",code,str(d)],cwd=REPO,capture_output=True,text=True).stdout)
rd(); g.click("#songs tr:nth-child(3)"); g.click("#cover"); g.click("text=Make it square"); time.sleep(.6); r.shot("tag2")
g.keyboard.press("Control+a"); g.click("#rename"); g.click("text=01 Title"); time.sleep(.6); print(sorted(p.name for p in d.iterdir())); print("hint:",g.inner_text("#hint"))
for _ in range(9): r.do("undo")
time.sleep(.5); rd(); r.end()
