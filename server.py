#!/usr/bin/env python3
"""duo-brain MCP server. stdio, newline-delimited JSON-RPC, stdlib only."""
import json, sys, os, re, sqlite3
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain.db")
INSTANCE = os.environ.get("DUO_INSTANCE", "unknown")
def conn():
    c = sqlite3.connect(DB); c.execute("PRAGMA busy_timeout=5000"); return c
def ftsq(q):
    toks = re.findall(r"[\w'-]+", q)
    return " ".join('"' + t.replace('"', '') + '"' for t in toks) or '""'
def clip(s, n): return s if len(s) <= n else s[:n] + f"\n[...truncated, {len(s)} chars total]"

def search_history(a):
    db = conn(); q = ftsq(a["query"]); lim = min(int(a.get("limit", 8)), 25)
    sql = """WITH f AS MATERIALIZED (SELECT rowid, rank,
        snippet(messages_fts,0,'>>','<<',' … ',14) AS snip
        FROM messages_fts WHERE messages_fts MATCH ?)
      SELECT c.uuid, c.name, substr(c.created_at,1,10), min(f.rank), f.snip FROM f
      JOIN messages m ON m.rowid=f.rowid
      JOIN conversations c ON c.uuid=m.conv_uuid
      GROUP BY c.uuid ORDER BY 4 LIMIT ?"""
    rows = db.execute(sql, (q, lim)).fetchall()
    if not rows:  # AND missed -> OR fallback
        rows = db.execute(sql, (q.replace('" "', '" OR "'), lim)).fetchall()
    if not rows: return "No matches."
    out = [f"{i+1}. {r[1] or '(untitled)'} — {r[2]} — uuid:{r[0]}\n   {clip(r[4],300)}"
           for i, r in enumerate(rows)]
    return "\n".join(out) + "\n\nUse get_conversation(uuid) to read one."

def get_conversation(a):
    db = conn(); u = a["uuid"]; off = int(a.get("offset", 0)); lim = min(int(a.get("limit", 30)), 100)
    c = db.execute("SELECT name, created_at, msg_count FROM conversations WHERE uuid=?",
                   (u,)).fetchone()
    if not c: return f"No conversation {u}"
    out = [f"# {c[0] or '(untitled)'}  ({str(c[1])[:10]}, {c[2]} messages, showing {off}..{off+lim})"]
    budget = 45000
    for s, ts, t in db.execute("SELECT sender, created_at, text FROM messages WHERE conv_uuid=?"
                               " ORDER BY idx LIMIT ? OFFSET ?", (u, lim, off)):
        piece = f"\n[{s} @ {str(ts)[:16]}]\n{clip(t, 3000)}"
        if budget - len(piece) < 0:
            out.append(f"\n[output cap reached — continue with offset={off + len(out) - 1}]"); break
        out.append(piece); budget -= len(piece)
    if off + lim < c[2]: out.append(f"\n[more messages: offset={off + lim}]")
    return "".join(out)

def search_projects(a):
    db = conn(); q = ftsq(a["query"])
    rows = db.execute("""WITH f AS MATERIALIZED (SELECT rowid, rank,
        snippet(docs_fts,1,'>>','<<',' … ',14) AS snip
        FROM docs_fts WHERE docs_fts MATCH ?)
      SELECT p.name, d.filename, f.snip FROM f
      JOIN project_docs d ON d.rowid=f.rowid
      JOIN projects p ON p.uuid=d.project_uuid ORDER BY f.rank LIMIT 12""", (q,)).fetchall()
    return "\n".join(f"{r[0]} / {r[1]}\n   {clip(r[2],300)}" for r in rows) or "No matches."

def get_project(a):
    db = conn(); key = a["name_or_uuid"]
    p = db.execute("SELECT uuid,name,description,prompt_template FROM projects WHERE uuid=?"
                   " OR name LIKE ?", (key, f"%{key}%")).fetchone()
    if not p: return f"No project matching {key!r}. Try list_projects via search_projects."
    docs = db.execute("SELECT filename, length(content) FROM project_docs WHERE project_uuid=?",
                      (p[0],)).fetchall()
    if a.get("filename"):
        d = db.execute("SELECT content FROM project_docs WHERE project_uuid=? AND filename=?",
                       (p[0], a["filename"])).fetchone()
        return clip(d[0], 40000) if d else f"No doc {a['filename']!r}"
    return (f"# {p[1]}\n{p[2] or ''}\n\n## Instructions\n{clip(p[3] or '(none)', 6000)}\n\n"
            "## Docs (pass filename to read one)\n"
            + "\n".join(f"- {f} ({n} chars)" for f, n in docs))

def save_handoff(a):
    db = conn()
    cur = db.execute("INSERT INTO handoffs(author,title,project,state_md) VALUES(?,?,?,?)",
        (INSTANCE, a["title"], a.get("project") or "", a["state"]))
    db.commit()
    return f"Handoff #{cur.lastrowid} saved by {INSTANCE}. Resume from any instance with resume_handoff."

def resume_handoff(a):
    db = conn()
    r = (db.execute("SELECT id,created_at,author,title,project,state_md FROM handoffs"
                    " WHERE id=?", (a["id"],)).fetchone() if a.get("id") else
         db.execute("SELECT id,created_at,author,title,project,state_md FROM handoffs"
                    " ORDER BY id DESC LIMIT 1").fetchone())
    if not r: return "No handoffs saved yet."
    db.execute("UPDATE handoffs SET resumed_at=datetime('now') WHERE id=?", (r[0],)); db.commit()
    return (f"# Handoff #{r[0]}: {r[3]}\nSaved {r[1]} by {r[2]}"
            + (f" | project: {r[4]}" if r[4] else "") + f"\n\n{clip(r[5], 40000)}")

def list_handoffs(a):
    db = conn()
    rows = db.execute("SELECT id,created_at,author,title,resumed_at IS NOT NULL FROM handoffs"
                      " ORDER BY id DESC LIMIT ?", (min(int(a.get("limit", 10)), 50),)).fetchall()
    return "\n".join(f"#{r[0]} {r[1]} [{r[2]}] {r[3]}" + (" (resumed)" if r[4] else "")
                     for r in rows) or "No handoffs saved yet."

def get_memory_seed(a):
    db = conn()
    out = []
    cols = [r[1] for r in db.execute("PRAGMA table_info(memories)")]
    for row in db.execute("SELECT * FROM memories"):
        r = dict(zip(cols, row))
        out.append(f"# Claude memory export (account {r['account_uuid'][:8]}…)\n\n"
                   f"## Conversations memory\n{r['conversations_memory']}")
        for mf in json.loads(r.get("memory_files_json") or "[]"):
            out.append(f"\n## Memory file: {mf.get('path','?')}\n{mf.get('content','')}")
        pms = json.loads(r["project_memories_json"] or "{}")
        if pms:
            out.append("\n## Project memories")
            for k, v in pms.items(): out.append(f"\n### {k}\n{v}")
    out.append("\n---\nTo carry this into another account: Settings → Memory → import, or paste "
               "into a chat and ask Claude to remember it.")
    return clip("\n".join(out), 150000)

S = lambda **p: {"type": "object", "properties": p,
                 "required": [k for k, v in p.items() if v.pop("_req", False)]}
T = lambda n, d, s: {"name": n, "description": d, "inputSchema": s}
TOOLS = [
 T("search_history", "Full-text search across ALL past claude.ai conversations from every "
   "account (1400+, 2023-2026). Call this whenever the user references past work, prior "
   "discussions, or 'what did we say about X'.",
   S(query={"type": "string", "_req": True}, limit={"type": "integer"})),
 T("get_conversation", "Read one past conversation by uuid (from search_history). Paginated.",
   S(uuid={"type": "string", "_req": True}, offset={"type": "integer"},
     limit={"type": "integer"})),
 T("search_projects", "Search the shared project knowledge store (project docs from all "
   "accounts).", S(query={"type": "string", "_req": True})),
 T("get_project", "Get a project's instructions and docs by name or uuid; pass filename to "
   "read one doc. Call at the START of work on any known project.",
   S(name_or_uuid={"type": "string", "_req": True}, filename={"type": "string"})),
 T("save_handoff", "Save session state so ANY other Claude instance/account can continue. "
   "Call when the user says 'save a handoff', 'switching accounts', or ends a work session.",
   S(title={"type": "string", "_req": True}, state={"type": "string", "_req": True,
     "description": "Markdown: goal, current state, next steps, open questions, key paths"},
     project={"type": "string"})),
 T("resume_handoff", "Load the latest (or a specific) saved handoff. Call FIRST when the user "
   "says 'resume', 'pick up where I/we left off', or starts work after an account switch.",
   S(id={"type": "integer"})),
 T("list_handoffs", "List recent handoffs.", S(limit={"type": "integer"})),
 T("get_memory_seed", "The main account's claude.ai memory, formatted for import into another "
   "account's memory.", S()),
]
FN = {t["name"]: globals()[t["name"]] for t in TOOLS}

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        mid = msg.get("id"); meth = msg.get("method", "")
        if meth == "initialize":
            res = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion",
                   "2024-11-05"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "duo-brain", "version": "1.0.0"}}
        elif meth == "tools/list": res = {"tools": TOOLS}
        elif meth == "tools/call":
            p = msg.get("params") or {}
            try:
                txt = FN[p["name"]](p.get("arguments") or {})
                res = {"content": [{"type": "text", "text": txt}], "isError": False}
            except Exception as e:
                res = {"content": [{"type": "text", "text": f"error: {e!r}"}], "isError": True}
        elif meth in ("resources/list", "prompts/list"): res = {meth.split("/")[0]: []}
        elif meth == "ping": res = {}
        elif mid is None: continue           # notification
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "error":
                  {"code": -32601, "message": f"unknown {meth}"}}), flush=True); continue
        if mid is not None:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)

if __name__ == "__main__": main()
