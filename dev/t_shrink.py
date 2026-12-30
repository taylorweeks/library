from harness import *
r=Run("shrinker"); r.shot("shr0")
r.do("arrive",[str(S/"media/tall.mp4"),"/etc/hosts"]); r.do("set_option","target","own"); r.do("set_option","own",1)
r.g.wait_for_selector(".item"); r.g.click("#go"); r.g.wait_for_selector('.item[data-state=done]',timeout=90000)
print(r.g.inner_text(".item .line")); r.shot("shr1"); r.end()
