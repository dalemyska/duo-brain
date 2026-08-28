#!/usr/bin/env python3
"""Register duo-brain in an EXISTING Claude Desktop profile's MCP config (e.g. your main,
already-signed-in account). Takes a full backup before writing. Never touches secrets already
in that config -- it only adds/overwrites the 'duo-brain' entry.
Usage: python3 register.py [path-to-claude_desktop_config.json]"""
import json, os, shutil, sys, datetime

DEFAULT = os.path.expanduser(
    "~/Library/Application Support/Claude/claude_desktop_config.json")
path = os.path.expanduser(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
if not os.path.exists(path):
    sys.exit(f"not found: {path}")
here = os.path.dirname(os.path.abspath(__file__))
stamp = datetime.date.today().isoformat()
backup = f"{path}.bak-{stamp}"
if not os.path.exists(backup):
    shutil.copy2(path, backup)
    print(f"backup written: {backup}")
cfg = json.load(open(path))
cfg.setdefault("mcpServers", {})["duo-brain"] = {
    "command": sys.executable, "args": [os.path.join(here, "server.py")],
    "env": {"DUO_INSTANCE": os.environ.get("DUO_INSTANCE", "main")}}
json.dump(cfg, open(path, "w"), indent=2)
print(f"duo-brain registered in {path}")
