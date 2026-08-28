#!/usr/bin/env python3
"""Cut the portable memory (conversations_memory + memory_files) into paste-sized parts.
Project memories are excluded by design: they belong to claude.ai Projects, not global memory,
and remain available via duo-brain's get_project / get_memory_seed.
Usage: python3 make_paste_pack.py [max_chars_per_part]"""
import sqlite3, json, os, sys
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
H = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(H, "paste-pack")
os.makedirs(OUT, exist_ok=True)
for f in os.listdir(OUT): os.remove(os.path.join(OUT, f))
db = sqlite3.connect(os.path.join(H, "brain.db"))
cols = [r[1] for r in db.execute("PRAGMA table_info(memories)")]
r = dict(zip(cols, db.execute("SELECT * FROM memories").fetchone()))
files = {f["path"]: f.get("content", "") for f in json.loads(r["memory_files_json"] or "[]")}
# priority: identity first, then people, topics, areas
def rank(p):
    for i, pre in enumerate(("/profile", "/preferences", "/people/", "/topics/", "/areas/")):
        if p.startswith(pre): return i
    return 9
blocks = [("Core memory (conversations)", r["conversations_memory"])]
blocks += [(p, files[p]) for p in sorted(files, key=lambda p: (rank(p), p))]
parts, cur = [], ""
for title, body in blocks:
    chunk = f"### {title}\n{body.strip()}\n\n"
    while len(chunk) > LIMIT:                       # split an oversized single block
        cut = chunk.rfind("\n", 0, LIMIT) or LIMIT
        if cur: parts.append(cur); cur = ""
        parts.append(chunk[:cut]); chunk = f"### {title} (cont.)\n" + chunk[cut:].lstrip()
    if len(cur) + len(chunk) > LIMIT: parts.append(cur); cur = ""
    cur += chunk
if cur: parts.append(cur)
n = len(parts)
for i, p in enumerate(parts, 1):
    hdr = (f"This is part {i} of {n} of my memory from another Claude account. "
           f"Please remember all of it.\n\n" if i == 1 else
           f"Memory import, part {i} of {n} — continue remembering:\n\n")
    open(os.path.join(OUT, f"part-{i:02d}.md"), "w").write(hdr + p.rstrip() + "\n")
print(f"{n} parts written to {OUT} (limit {LIMIT} chars/part)")
for i in range(1, n + 1):
    fp = os.path.join(OUT, f"part-{i:02d}.md")
    first = [l for l in open(fp).read().splitlines() if l.startswith("### ")][:3]
    print(f"  part-{i:02d}.md  {os.path.getsize(fp):>5,}b   {', '.join(t[4:] for t in first)}")
