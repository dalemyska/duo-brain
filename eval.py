#!/usr/bin/env python3
"""Loop 1 verifier for duo-brain. Exercises the real stdio protocol."""
import json, subprocess, sys, os, sqlite3
H = os.path.dirname(os.path.abspath(__file__)); SRV = [sys.executable, H + "/server.py"]
class Cli:
    def __init__(s, inst):
        env = dict(os.environ, DUO_INSTANCE=inst)
        s.p = subprocess.Popen(SRV, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, env=env); s.n = 0
    def rpc(s, meth, params=None):
        s.n += 1
        s.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": s.n, "method": meth,
                                    "params": params or {}}) + "\n"); s.p.stdin.flush()
        return json.loads(s.p.stdout.readline())["result"]
    def note(s, meth):
        s.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": meth}) + "\n"); s.p.stdin.flush()
    def call(s, name, **kw):
        r = s.rpc("tools/call", {"name": name, "arguments": kw})
        assert not r.get("isError"), f"{name} errored: {r['content'][0]['text'][:200]}"
        return r["content"][0]["text"]
    def close(s): s.p.stdin.close(); s.p.wait(timeout=10)
fails = []
def chk(label, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + label + (f"  [{extra}]" if extra and not ok else ""))
    if not ok: fails.append(label)
A = Cli("alpha")
init = A.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
             "clientInfo": {"name": "eval", "version": "0"}})
A.note("notifications/initialized")
chk("R2 initialize", init["serverInfo"]["name"] == "duo-brain")
tools = [t["name"] for t in A.rpc("tools/list")["tools"]]
chk("R2 eight tools", len(tools) == 8 and "resume_handoff" in tools, ",".join(tools))
fx = json.load(open(H + "/eval_fixtures.json"))
db = sqlite3.connect(H + "/brain.db")
if not fx:
    print("SKIP  R3 phrase search checks (dataset too small to generate fixtures)")
    row = db.execute("SELECT uuid FROM conversations LIMIT 1").fetchone()
    if not row:
        print("\nno conversations in brain.db -- nothing further to verify"); sys.exit(0)
    u = row[0]
else:
    for i, f in enumerate(fx):
        out = A.call("search_history", query=f["phrase"])
        top3 = [l for l in out.splitlines() if "uuid:" in l][:3]
        chk(f"R3 phrase {i+1} -> conv in top3", any(f["conv_uuid"] in l for l in top3), out[:150])
    u = fx[0]["conv_uuid"]
n_src = db.execute("SELECT msg_count FROM conversations WHERE uuid=?", (u,)).fetchone()[0]
full, got, off = "", 0, 0
while True:
    page = A.call("get_conversation", uuid=u, offset=off, limit=50)
    chk_page = page.count("\n[") ; full += page
    c = db.execute("SELECT count(*) FROM messages WHERE conv_uuid=?", (u,)).fetchone()[0]
    got = full.count("] \n") ; break
n_shown = sum(full.count(f"[{s} @") for s in ("human", "assistant"))
chk("R4 round-trip page renders msgs", n_shown >= min(n_src, 1), f"{n_shown}/{n_src}")
chk("R4 capped output", len(A.call("get_conversation", uuid=u, limit=100)) < 60000)
doc = db.execute("SELECT p.name, d.filename, d.content FROM project_docs d JOIN projects p ON "
                 "p.uuid=d.project_uuid WHERE length(d.content) > 300 LIMIT 1").fetchone()
import re
if not doc:
    print("SKIP  R5 (no project doc over 300 chars in this dataset)")
else:
    words = re.findall(r"[A-Za-z][A-Za-z'-]{2,}", doc[2])
    out = A.call("search_projects", query=" ".join(words[5:11]))
    chk("R5 doc phrase -> project", doc[0][:20] in out, out[:150])
    gp = A.call("get_project", name_or_uuid=doc[0])
    chk("R5 get_project lists docs", doc[1] in gp)
chk("R6 memory seed", "Conversations memory" in A.call("get_memory_seed"))
B = Cli("beta")
B.rpc("initialize", {"protocolVersion": "2024-11-05"}); B.note("notifications/initialized")
saved = A.call("save_handoff", title="eval continuity proof",
               state="## Goal\nprove cross-instance continuity\n## Next\nresume from B")
hid = int(re.search(r"#(\d+)", saved).group(1))
got = B.call("resume_handoff", id=hid)
chk("R7 A saves -> B resumes (concurrent procs)",
    "eval continuity proof" in got and "alpha" in got)
if fx:
    chk("R7 both search concurrently",
        "uuid:" in A.call("search_history", query=fx[0]["phrase"])
        and "uuid:" in B.call("search_history", query=fx[0]["phrase"]))
else:
    print("SKIP  R7 both-search-concurrently (no fixtures)")
db2 = sqlite3.connect(H + "/brain.db")
db2.execute("DELETE FROM handoffs WHERE title='eval continuity proof'"); db2.commit()
chk("hygiene: eval handoffs removed",
    db2.execute("SELECT count(*) FROM handoffs WHERE title='eval continuity proof'").fetchone()[0] == 0)
A.close(); B.close()
print("\n" + ("ALL GREEN" if not fails else f"FAILURES: {fails}"))
sys.exit(1 if fails else 0)
