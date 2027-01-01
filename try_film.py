"""Temporary: whether both ffmpegs understand the ways to film, and what the virus scanner spends on the film."""
import sys, subprocess, time, tempfile, os
from pathlib import Path
import capture, media, parts, psutil
if sys.argv[1:] != ["scan"]:
    old = parts.older_ffmpeg(True); print("OLDER", old, old.stat().st_size, subprocess.run([str(old), "-version"], capture_output=True, text=True).stdout[:40], flush=True)
    m = capture.monitor(""); print("MON", m)
    for w in capture.ways(m, 60):
        r = subprocess.run([w.tool or media.tool(), "-hide_banner", "-nostdin", "-loglevel", "error", *w.args, "-an", "-frames:v", "10", "-f", "null", "-"], capture_output=True, text=True, timeout=40)
        print("WAY", w.weight, w.grab, w.path, w.chip, "older" if w.tool else "", "->", r.returncode, "|", " / ".join(r.stderr.strip().splitlines()[:3])[:330], flush=True)
    for tool in (media.tool(), str(old)):
        for chip in ("h264_nvenc", "h264_amf"):
            r = subprocess.run([tool, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=d=1", "-c:v", chip, *capture.CHIP[chip], "-f", "null", "-"], capture_output=True, text=True); print("OPTIONS", chip, Path(tool).name, "|", " / ".join(r.stderr.strip().splitlines()[:3])[:330], flush=True)
        r = subprocess.run([tool, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x64:r=60,realtime", "-vf", capture.CLOCK, "-c:v", "libx264", "-copyts", "-output_ts_offset", "-1", "-frames:v", "90", "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts", "-segment_list", "pipe:1", "-segment_list_type", "csv", "x%03d.ts"], capture_output=True, text=True); print("PIECES", Path(tool).name, r.returncode, r.stdout.split(), r.stderr[:200], flush=True)
else:
    d = Path(tempfile.mkdtemp(prefix="clip-recorder-")); F = media.tool(); src = d / "hi.mp4"
    subprocess.run([F, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=2560x1440:r=60:d=3", "-vf", "noise=alls=14:allf=t", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "100M", "-maxrate", "100M", "-bufsize", "50M", "-g", "60", "-pix_fmt", "yuv420p", str(src)])
    def scanner(): return sum(sum(p.cpu_times()[:2]) for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("msmpeng"))
    def go(what, *args):
        time.sleep(4); a = scanner(); time.sleep(8); rest = (scanner() - a) / 8; a, t = scanner(), time.time()
        p = subprocess.Popen([F, "-loglevel", "error", "-re", "-stream_loop", "-1", "-i", str(src), "-t", "20", "-c", "copy", "-an", *args]); q = psutil.Process(p.pid); mine = 0
        while p.poll() is None:
            try: mine = sum(q.cpu_times()[:2])
            except psutil.Error: pass
            for old in sorted(d.glob("o*"))[:-8]: old.unlink(missing_ok=True)
            time.sleep(.3)
        time.sleep(1); long = time.time() - t; print("SCAN", what, f"ffmpeg {mine / long * 100:.1f}% of a core, scanner {(scanner() - a) / long * 100:.1f}% (at rest {rest * 100:.1f}%)", flush=True)
    for name, ending in (("pieces", "ts"), ("pieces", "mp4x")): go(f"{name} .{ending}", "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts", str(d / f"o%04d.{ending}"))
    go("nowhere", "-f", "null", "-")
