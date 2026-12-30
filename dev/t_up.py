from harness import *
import time
r=Run("studio",(1257,802),dark=True); g=r.g; time.sleep(1.5); g.evaluate("fresh.hidden=false"); time.sleep(.3); r.shot("up"); print("api",r.do("update_now")); r.end()
