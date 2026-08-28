#!/usr/bin/env python3
"""Build/refresh brain.db from a claude.ai data export. Idempotent (upsert by uuid)."""
import json, sqlite3, sys, os, glob, re
if len(sys.argv) < 2:
    sys.exit("usage: python3 import_export.py <path-to-export-folder-or-unzipped-batch>")
EXPORT = os.path.expanduser(sys.argv[1])
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain.db")
db = sqlite3.connect(DB); db.executescript("""
PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;
CREATE TABLE IF NOT EXISTS conversations(uuid TEXT PRIMARY KEY, name TEXT, summary TEXT,
  created_at TEXT, updated_at TEXT, account TEXT, msg_count INT);
CREATE TABLE IF NOT EXISTS messages(uuid TEXT PRIMARY KEY, conv_uuid TEXT, idx INT,
  sender TEXT, created_at TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS m_conv ON messages(conv_uuid, idx);
CREATE TABLE IF NOT EXISTS projects(uuid TEXT PRIMARY KEY, name TEXT, description TEXT,
  prompt_template TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS project_docs(uuid TEXT PRIMARY KEY, project_uuid TEXT,
  filename TEXT, content TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS memories(account_uuid TEXT PRIMARY KEY,
  conversations_memory TEXT, project_memories_json TEXT);
CREATE TABLE IF NOT EXISTS handoffs(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT
  DEFAULT (datetime('now')), author TEXT, title TEXT, project TEXT, state_md TEXT,
  resumed_at TEXT);
""")
def msg_text(m):
    t = m.get("text") or ""
    if not t:
        t = "\n".join(b.get("text") or "" for b in (m.get("content") or [])
                      if isinstance(b, dict))
    for a in (m.get("attachments") or []):
        ec = a.get("extracted_content")
        if ec: t += f"\n[attachment: {a.get('file_name','?')}]\n{ec}"
    return t
def _find(*cands):
    for c in cands:
        p = os.path.join(EXPORT, c)
        if os.path.exists(p) or glob.glob(p): return p
    raise SystemExit(f"missing in export: {cands}")
try: db.execute("ALTER TABLE memories ADD COLUMN memory_files_json TEXT")
except Exception: pass
convs = json.load(open(_find("conversations.json", "conversations-000/conversations.json")))
nc = nm = 0
for c in convs:
    ms = c.get("chat_messages") or []
    db.execute("INSERT OR REPLACE INTO conversations VALUES(?,?,?,?,?,?,?)",
        (c["uuid"], c.get("name") or "", c.get("summary") or "", c.get("created_at") or "",
         c.get("updated_at") or "", (c.get("account") or {}).get("uuid",""), len(ms)))
    nc += 1
    for i, m in enumerate(ms):
        db.execute("INSERT OR REPLACE INTO messages VALUES(?,?,?,?,?,?)",
            (m["uuid"], c["uuid"], i, m.get("sender") or "", m.get("created_at") or "",
             msg_text(m)))
        nm += 1
npr = nd = 0
pglob = _find("projects/*.json", "projects-000/projects/*.json")
for pf in sorted(glob.glob(pglob)):
    p = json.load(open(pf))
    db.execute("INSERT OR REPLACE INTO projects VALUES(?,?,?,?,?,?)",
        (p["uuid"], p.get("name") or "", p.get("description") or "",
         p.get("prompt_template") or "", p.get("created_at") or "", p.get("updated_at") or ""))
    npr += 1
    for d in (p.get("docs") or []):
        db.execute("INSERT OR REPLACE INTO project_docs VALUES(?,?,?,?,?)",
            (d["uuid"], p["uuid"], d.get("filename") or "", d.get("content") or "",
             d.get("created_at") or "")); nd += 1
old_m = os.path.join(EXPORT, "memories.json")
mem_records = (json.load(open(old_m)) if os.path.exists(old_m) else
    [json.load(open(f)) for f in glob.glob(os.path.join(EXPORT, "memories-000/memories/*.json"))])
for m in mem_records:
    db.execute("INSERT OR REPLACE INTO memories VALUES(?,?,?,?)",
        (m.get("account_uuid",""), m.get("conversations_memory") or "",
         json.dumps(m.get("project_memories") or {}),
         json.dumps(m.get("memory_files") or [])))
db.executescript("""
DROP TABLE IF EXISTS messages_fts; DROP TABLE IF EXISTS docs_fts;
CREATE VIRTUAL TABLE messages_fts USING fts5(text, content='messages', content_rowid='rowid');
INSERT INTO messages_fts(rowid, text) SELECT rowid, text FROM messages;
CREATE VIRTUAL TABLE docs_fts USING fts5(filename, content, content='project_docs',
  content_rowid='rowid');
INSERT INTO docs_fts(rowid, filename, content) SELECT rowid, filename, content
  FROM project_docs;
""")
db.commit()
# eval fixtures: 3 real phrases from quantile rows, ground truth = source conv uuid
rows = db.execute("""SELECT rowid, conv_uuid, text FROM messages
  WHERE length(text) BETWEEN 400 AND 3000 ORDER BY rowid""").fetchall()
fx = []
for q in (0.25, 0.5, 0.75):
    if not rows:
        break
    r = rows[min(int(len(rows) * q), len(rows) - 1)]
    words = re.findall(r"[A-Za-z][A-Za-z'-]{2,}", r[2])
    if len(words) >= 12:
        fx.append({"conv_uuid": r[1], "phrase": " ".join(words[4:12])})
if not fx:
    print("note: no message long enough to build search-eval fixtures from "
          "(needs at least one 400-3000 char message with 12+ words) -- "
          "search_history still works, eval.py's R3 checks will just be skipped.")
json.dump(fx, open(os.path.join(os.path.dirname(DB), "eval_fixtures.json"), "w"), indent=1)
sm = db.execute("SELECT (SELECT count(*) FROM conversations),(SELECT count(*) FROM messages),\
(SELECT count(*) FROM projects),(SELECT count(*) FROM project_docs)").fetchone()
print(f"imported: source {nc}c/{nm}m -> db {sm[0]}c/{sm[1]}m | projects {sm[2]} docs {sm[3]} | fixtures {len(fx)}")
