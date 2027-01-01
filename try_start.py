"""Temporary: how long the app takes to start, as published and new, and what it unpacks each time."""
import subprocess, time, urllib.request, collections, os, statistics
from pathlib import Path
new, old = Path("dist/T-Studio.exe"), Path("old.exe")
urllib.request.urlretrieve("https://github.com/taylorweeks/t-studio/releases/latest/download/T-Studio.exe", old)
for exe in (old, new): subprocess.run([str(exe), "--check"])
times = {"published": [], "new": []}
for _ in range(7):
    for name, exe in (("published", old), ("new", new)): t = time.time(); code = subprocess.run([str(exe), "--check"]).returncode; times[name].append(round(time.time() - t, 2))
for n, t in times.items(): print("START", n, "middle", statistics.median(t), t, "last code", code, flush=True)
from PyInstaller.archive.readers import CArchiveReader
for name, exe in (("published", old), ("new", new)):
    a = CArchiveReader(str(exe)); sizes = collections.Counter(); files = 0
    for n, (pos, packed, whole, flag, kind) in a.toc.items():
        if kind in "bx": files += 1; sizes[n.replace("\\", "/").split("/")[0]] += whole
    print("UNPACKS", name, exe.stat().st_size // 10**6, "MB,", files, "files", sum(sizes.values()) // 10**6, "MB:", ", ".join(f"{n[:22]} {s // 10**6}" for n, s in sizes.most_common(12)), flush=True)
for p in sorted((Path(os.environ["LOCALAPPDATA"]) / "Studio/tools").iterdir()): print("KEPT", p.name, sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) // 10**6 if p.is_dir() else p.stat().st_size // 10**6, "MB")
