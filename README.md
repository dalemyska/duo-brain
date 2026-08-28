# duo-brain

Run two Claude accounts side by side on one Mac — for overflow capacity when you hit your
weekly limit, or to split heavy Claude Code work from everything else — without either
account being an amnesiac stranger to the other.

## The problem

If you're a heavy Claude user, you eventually hit a wall Anthropic doesn't have a clean
answer for:

- **A second account starts from zero.** No conversations, no projects, no memory, no MCP
  servers. Claude.ai lets you *export* your data but has no *import* — the export is a
  one-way door.
- **Claude Team merges you into one org.** It gets you shared projects, but two personal
  accounts become two seats under one organization — a bigger change than "I need overflow
  capacity this week."
- **There's no continuity when you switch.** Nothing tells account B what account A was
  doing five minutes ago.

duo-brain is a small, local, zero-dependency system that closes these gaps using only your
own exported data and your own machine. No server to run, no third-party service, nothing
leaves your computer except the (optional, clearly-flagged) project replication step.

## What it actually does

| Problem | What duo-brain does |
|---|---|
| Second account has no history | Indexes your claude.ai data export into a local, full-text-searchable SQLite database, reachable from **both** accounts via one MCP server |
| No continuity when you switch accounts | A `save_handoff` / `resume_handoff` tool pair — write your session state from one account, read it back from the other, in real time |
| Projects don't transfer | An optional script that replicates project instructions and knowledge docs into a second account (see [the caveat](#the-honest-caveat-on-project-replication) below) |
| Memory doesn't transfer | Formats your exported memory for claude.ai's native memory-import flow |

## How it works

Claude Desktop is Electron, and Electron apps honor `--user-data-dir`. Point two instances
at two different profile directories and they run **concurrently**, each signed into a
different account, each with its own MCP server config. That's the whole trick for running
two accounts at once — everything else in this repo is about what they share.

The "brain" itself is a single SQLite database (`brain.db`, built from your export, never
committed anywhere) with an FTS5 full-text index, served over stdio as an MCP server. Both
Desktop profiles point at the same server. No network, no daemon, no accounts of its own.

```
duo-brain/
├── duo-launch.sh        launch a new, isolated Claude Desktop profile/account
├── register.py          add duo-brain to an EXISTING (e.g. your main) profile's config
├── import_export.py     build/refresh brain.db from a claude.ai data export
├── server.py            the MCP server (stdlib only — sqlite3, json, no pip installs)
├── eval.py              verifies the whole system end to end, including cross-process
│                        continuity (two live server processes, one writes a handoff,
│                        the other reads it back)
├── make_paste_pack.py   cuts your memory into paste-sized chunks for accounts whose
│                        memory-import box has a character limit
└── replicate_projects.js   optional: copy project instructions + docs into a second
                             account (browser console script, see caveat below)
```

## Quickstart

**Requirements:** macOS, Claude Desktop, Python 3.9+ (stdlib only — nothing to `pip install`).

1. **Export your data.** claude.ai → Settings → Privacy → Export data. You'll get an email
   with a manifest and five download links (conversations, projects, memories,
   light_metadata, design_chats). **Each link works once** — download and let each finish
   before starting the next, or you'll have to re-request.

2. **Build the index.**
   ```bash
   python3 import_export.py ~/Downloads/<your-export-folder>
   python3 eval.py            # 13 checks; should all pass
   ```

3. **Register it in your main (already signed-in) account.**
   ```bash
   python3 register.py
   ```
   Restart Claude Desktop. Ask it to `list recent handoffs` — if it answers, you're wired up.

4. **Launch a second account.**
   ```bash
   ./duo-launch.sh work        # any name you want; creates an isolated profile
   ```
   A second Desktop window opens, signed out. Sign in with an **email code** — a browser-based
   sign-in flow (Google, etc.) can complete via a `claude://` deep link, which macOS routes to
   whichever instance is registered as the default handler, not necessarily the one you meant.
   Email-code sign-in stays entirely inside the window you're using.

5. **Use it.** In either account:
   - `search_history("what we discussed about X")` — full-text search across everything in
     your export
   - `save_handoff(title, state)` when you finish a session or need to switch accounts
   - `resume_handoff()` in the other account to pick up exactly where you left off

## The eight tools

| Tool | Purpose |
|---|---|
| `search_history` | Full-text search across every conversation in your export |
| `get_conversation` | Read one conversation in full, paginated |
| `search_projects` | Search knowledge docs across all your projects |
| `get_project` | Load a project's instructions and docs |
| `save_handoff` | Save session state for another instance to pick up |
| `resume_handoff` | Load the latest (or a specific) saved handoff |
| `list_handoffs` | See what's queued |
| `get_memory_seed` | Format your exported memory for import into another account |

## Keeping it current

Nothing here is a live sync — it's a local index of a point-in-time export. New
conversations are invisible until you refresh:

```bash
python3 import_export.py ~/Downloads/<new-export-folder>   # idempotent, upserts by uuid
```

Handoffs are the one thing that's genuinely real-time — they're written and read from the
same local database, so continuity between accounts doesn't depend on re-exporting.

## The honest caveat on project replication

`replicate_projects.js` reads project instructions and knowledge docs out of `brain.db` and
writes them into a second account using claude.ai's own internal API — the same calls the
web app itself makes when you create a project or add a doc. It works, and it's your own
data moving between your own accounts. But:

- **It's undocumented and unofficial.** It can change or break without notice, and using it
  is a judgment call about your own accounts, not something this project can vouch for
  going forward.
- **It doesn't run itself.** You paste it into a signed-in browser tab's console, pointed at
  the *target* account. Read it before you run it. It creates projects and adds docs; it does
  not delete or overwrite anything that already exists — it skips any project name that's
  already present.
- **Uploaded binaries (PDFs, images) don't transfer.** They're not in the data export in the
  first place, so there's nothing to replicate.

If that's not a trade-off you want to make, skip this file entirely — `search_history` and
`search_projects` already make every project's content reachable from a second account
without copying anything.

## What this doesn't do

- **No live sync of new conversations.** Re-export and re-run `import_export.py` to refresh.
- **No cross-account memory sync.** `get_memory_seed` is a one-time formatted export; each
  account's memory evolves independently after that.
- **No web/mobile support.** This is Desktop-only — reaching claude.ai in a browser would
  need a public HTTPS endpoint with OAuth, which is a different, larger project.
- **Projects can drift.** If you replicate a project and then edit it in *both* accounts,
  the two copies diverge. Pick one account as the source of truth for anything you migrate.

## Security notes

- `brain.db` contains your full conversation history in plaintext SQLite. Never commit it,
  never share the file. `.gitignore` in this repo already excludes it.
- Each Desktop profile keeps its own MCP server config — don't hand-copy a config containing
  API tokens from one profile to another; let each account hold only what it needs.
- `duo-launch.sh` seeds a **fresh** profile with only `duo-brain` registered. It never touches
  or reads your main profile's existing config.

## License

MIT — see [LICENSE](LICENSE).
