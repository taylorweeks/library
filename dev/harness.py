"""Opens a screen in a real browser, against the real app, and drives it with a real mouse and keyboard. `Run("studio")` is all of it, `Run("video-editor")` one screen.

Needs: pip install -r requirements.txt playwright, then `playwright install chromium`."""
import subprocess, sys, os, json, tempfile, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
S=Path(__file__).resolve().parent; REPO=S.parent
sys.path.insert(0,str(REPO))
import ffmpeg as _ffmpeg
for name,size,seconds,fps in (("long.webm","1920x1080",40,30),("tall.mp4","1080x1920",60,30)):      # the big ones aren't kept: they're drawn when they're first needed
    if not (S/"media"/name).exists() and any(name in Path(a).read_text() for a in sys.argv[:1] if Path(a).is_file()):
        subprocess.run([_ffmpeg.tool(),"-y","-loglevel","error","-f","lavfi","-i",f"testsrc2=s={size}:r={fps}:d={seconds}","-f","lavfi","-i",f"sine=f=300:d={seconds}",*(["-c:v","libvpx-vp9","-deadline","realtime","-cpu-used","8","-b:v","4M","-g","240","-c:a","libopus"] if name.endswith("webm") else ["-c:v","libx264","-preset","ultrafast","-crf","26","-pix_fmt","yuv420p","-c:a","aac"]),str(S/"media"/name)],check=True)
class Run:
    def __init__(s, app, size=(640,560), dark=False, home=None):
        s.home=home or tempfile.mkdtemp(prefix="t-"); env=os.environ|{"SUITE_FOLDER":s.home+"/shared","SUITE_HOME":s.home+"/home"}
        s.p=subprocess.Popen([sys.executable,str(S/"solo.py"),app,"--serve",s.home+"/data"],cwd=REPO,env=env,stdout=subprocess.PIPE,text=True)
        s.url=s.p.stdout.readline().strip(); Run.pw=getattr(Run,'pw',None) or sync_playwright().start()
        s.b=s.pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required","--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream"]); s.c=s.b.new_context(viewport={"width":size[0],"height":size[1]},color_scheme="dark" if dark else "light")
        s.g=s.c.new_page(); s.errors=[]
        s.g.on("pageerror",lambda e:s.errors.append("PAGE "+str(e))); s.g.on("console",lambda m:s.errors.append("CONSOLE "+m.text) if m.type=="error" else None)
        s.g.goto(s.url)
        try: s.g.wait_for_selector("body[data-ready=yes]",timeout=10000)
        except Exception: print("NOT READY",s.errors); s.p.kill(); raise SystemExit(1)
    def do(s,name,*a):
        r=urllib.request.Request(s.url+"do/"+name,json.dumps(a).encode()); return json.loads(urllib.request.urlopen(r).read())
    def shot(s,n): s.g.screenshot(path=str(S/"shots"/f"{n}.png"))
    def end(s):
        print("page errors:",s.errors or "none"); s.b.close(); subprocess.run(["pkill","-P",str(s.p.pid)]); s.p.kill()
