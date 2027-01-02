# writes MOVE.npy : n subframes (H,W,3) uint8, 960 a second
import sys,threading,http.server,numpy as np; from pathlib import Path; from playwright.sync_api import sync_playwright
W,H=960,540; here=Path(__file__).parent; n=int(sys.argv[2]); move=sys.argv[1]; out=np.zeros((n,H,W,3),np.uint8)
class S(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*a): super().__init__(*a,directory=str(here))
    def log_message(s,*a): pass
    def do_POST(s):
        b=s.rfile.read(int(s.headers["Content-Length"])); out[int(s.path.split("/")[-1])]=np.frombuffer(b,np.uint8).reshape(H,W,4)[::-1,:,:3]; s.send_response(200); s.send_header("Content-Length","0"); s.end_headers()
h=http.server.ThreadingHTTPServer(("127.0.0.1",0),S); threading.Thread(target=h.serve_forever,daemon=True).start()
with sync_playwright() as p:
    b=p.chromium.launch(args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"]); g=b.new_page(); g.on("console",lambda m:print(m.text[:200]) if m.type=="error" else 0); g.goto(f"http://127.0.0.1:{h.server_port}/scene.html"); g.wait_for_function("window.ready",timeout=30000); g.evaluate("([m,n])=>film(m,0,1/960,n)",[move,n]); b.close()
np.save(here/f"{move}.npy",out); print(move,out.shape)
