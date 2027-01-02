# How close the motion blur comes to what a real camera would have filmed, in a drawn game. Once: npm pack three@0.170.0, unpack its "package" folder
# here, and python film.py drive 96 (and turn, flick). Then: python bench.py blur.js 16 drive,turn,flick. 16 is 60 pictures a second, 4 is 240.
# It takes about 20 s for each without a graphics card. January 2, 2027, at 60: drive 37, turn 35, flick 30 (34, 28 and 23 before that).
import sys,base64,threading,http.server,functools,time,numpy as np; from pathlib import Path; from PIL import Image; from playwright.sync_api import sync_playwright
here=Path(__file__).parent; js=sys.argv[1]; step=int(sys.argv[2]) if len(sys.argv)>2 else 16; W,H=960,540
M=np.array([[.2126,.7152,.0722],[-.1146,-.3854,.5],[.5,-.4542,-.0458]],np.float32)
def yuv(a):
    f=a.astype(np.float32)@M.T; y=np.clip(f[...,0]*219/255+16.5,0,255).astype(np.uint8); c=f[...,1:]*224/255+128.5; c=(c[::2,::2]+c[1::2,::2]+c[::2,1::2]+c[1::2,1::2])/4; c=np.clip(c,0,255).astype(np.uint8); return np.concatenate([y.ravel(),c[...,0].ravel(),c[...,1].ravel()])
def rgb(b):
    y=(b[:W*H].reshape(H,W).astype(np.float32)-16)*255/219; n=W*H//4; u,v=[(b[W*H+i*n:W*H+(i+1)*n].reshape(H//2,W//2).repeat(2,0).repeat(2,1).astype(np.float32)-128)*255/224 for i in (0,1)]
    return np.clip(np.stack([y+1.5748*v,y-.1873*u-.4681*v,y+1.8556*u],-1)+.5,0,255).astype(np.uint8)
class Q(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*a): super().__init__(*a,directory=str(here))
    def log_message(s,*a): pass
    def do_GET(s):
        if s.path=="/"+js: d=(here.parent.parent/js).read_bytes(); s.send_response(200); s.send_header("Content-Type","text/javascript"); s.send_header("Content-Length",str(len(d))); s.end_headers(); s.wfile.write(d)
        elif s.path.startswith("/raw/"): d=given[s.path[5:]]; s.send_response(200); s.send_header("Content-Length",str(len(d))); s.end_headers(); s.wfile.write(d)
        else: super().do_GET()
    def do_POST(s): got.append(s.rfile.read(int(s.headers["Content-Length"]))); s.send_response(200); s.send_header("Content-Length","0"); s.end_headers()
given,got={},[]
h=http.server.ThreadingHTTPServer(("127.0.0.1",0),Q); threading.Thread(target=h.serve_forever,daemon=True).start(); (here/"b.html").write_text("<!doctype html>")
psnr=lambda a,b: 10*np.log10(255**2/np.mean((a.astype(np.float32)-b.astype(np.float32))**2))
def edge(a,b): # how the detail differs, which is what mistakes look like
    g=lambda x:(np.abs(np.diff(x.astype(np.float32).mean(-1),axis=1))[:-1]+np.abs(np.diff(x.astype(np.float32).mean(-1),axis=0))[:,:-1]); return np.mean(np.abs(g(a)-g(b)))
0 and print(f"{js} at {960//step} fps: PSNR (more is better) / wrong detail (less is better)")
with sync_playwright() as p:
    b=p.chromium.launch(args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"]); g=b.new_page(); g.goto(f"http://127.0.0.1:{h.server_port}/b.html")
    for m in sys.argv[3].split(","):
        sub=np.load(here/f"{m}.npy",mmap_mode="r"); idx=list(range(32,49,step)); given[m]=b"".join(yuv(np.asarray(sub[i])).tobytes() for i in idx); got.clear(); t=time.time()
        g.evaluate("""async([js,m,w,h,fps])=>{const {blurrer}=await import('/'+js),d=new Uint8Array(await(await fetch('/raw/'+m)).arrayBuffer()),z=w*h*3/2,all=[],b=blurrer(w,h,60,1,(o)=>all.push(o));for(let i=0;i*z<d.length;i++)b.add(d.subarray(i*z,(i+1)*z),5+i/fps+(i*z+z>=d.length?1e-6:0));b.end();await fetch('/put',{method:'POST',body:all[0]})}""",[js,m,W,H,960//step]); took=(time.time()-t)/(len(idx)-1)
        o=np.frombuffer(got[0],np.uint8).reshape(-1,W*H*3//2); per=16//step; k=2; mine=rgb(o[0]); truth=np.mean([rgb(yuv(np.asarray(sub[k*16+j]))).astype(np.float32) for j in range(16)],0).astype(np.uint8); sharp=rgb(yuv(np.asarray(sub[k*16]))); ghost=np.mean([rgb(yuv(np.asarray(sub[k*16+j]))).astype(np.float32) for j in range(0,17,step)],0).astype(np.uint8)
        print(f"{js:12} {960//step:3} fps {m:6} none {psnr(sharp,truth):.1f}/{edge(sharp,truth):.1f}  ghosting {psnr(ghost,truth):.1f}/{edge(ghost,truth):.1f}  smooth {psnr(mine,truth):.1f}/{edge(mine,truth):.1f}   ({took:.2f} s a picture here)")
        s=Image.new("RGB",(W*2,H*2)); [s.paste(Image.fromarray(x),(i%2*W,i//2*H)) for i,x in enumerate((sharp,truth,ghost,mine))]; s.save(here/f"{Path(js).stem}-{step}-{m}.png")
    b.close()
