"""Temporary: how long the app takes to start, new and as published, and what it unpacks each time."""
import subprocess, time, urllib.request, sys, collections
from pathlib import Path
new, old = Path("dist/T-Studio.exe"), Path("old.exe")
urllib.request.urlretrieve("https://github.com/taylorweeks/t-studio/releases/latest/download/T-Studio.exe", old)
for name, exe in (("published", old), ("new", new)):
    times = []
    for _ in range(4): t = time.time(); code = subprocess.run([str(exe), "--check"]).returncode; times.append(round(time.time() - t, 2))
    print("START", name, exe.stat().st_size // 10**6, "MB", times, "code", code, flush=True)
from PyInstaller.archive.readers import CArchiveReader
for name, exe in (("published", old), ("new", new)):
    a = CArchiveReader(str(exe)); sizes = collections.Counter(); files = 0
    for n, (pos, packed, whole, flag, kind) in a.toc.items():
        if kind in "bx": files += 1; sizes[n.replace("\\", "/").split("/")[0]] += whole
    print("UNPACKS", name, files, "files", sum(sizes.values()) // 10**6, "MB:", ", ".join(f"{n} {s // 10**6}" for n, s in sizes.most_common(22)), flush=True)
