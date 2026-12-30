"""The finished Mac app opened straight from its .dmg, as a person would. Run on GitHub (build.yml)."""
import os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import updater

dmg = Path(sys.argv[1]).resolve(); volume, there = Path("/Volumes/T-Studio"), Path("/Applications/Studio.app")
program = updater._program(volume / there.name)

def running(): return subprocess.run(["pgrep", "-f", str(updater._program(there))], capture_output=True, text=True).stdout.split()
def until(what, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if what(): return True
        time.sleep(0.5)
    return False
def attach(): subprocess.run(["hdiutil", "attach", str(dmg), "-nobrowse", "-quiet"], check=True)
def close():
    subprocess.run(["pkill", "-f", str(updater._program(there))]); assert until(lambda: not running())

assert not there.exists()
attach(); assert subprocess.run([str(program)], timeout=200).returncode == 0
assert there.exists() and until(running), "it didn't open from Applications"
assert until(lambda: not volume.exists()), "the disk image is still there"
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(there)], check=True)
time.sleep(8); assert running(), "it closed by itself"
close(); first = there.stat().st_ino
attach(); assert subprocess.run([str(program)], timeout=200).returncode == 0 and until(running) and there.stat().st_ino == first, "copied the same version again"
close(); assert subprocess.run([str(updater._program(there)), "--self-test"], timeout=200).returncode == 0
print("OK  opened from the .dmg, it moved into Applications, opened there, and works")
sys.stdout.flush(); os._exit(0)
