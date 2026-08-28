#!/bin/bash
# Launch an isolated Claude Desktop profile that can run alongside your main instance,
# signed into a different account. Usage: ./duo-launch.sh <profile-name>
set -euo pipefail
NAME="${1:?usage: duo-launch.sh <profile-name>   e.g. duo-launch.sh work}"
PROFILE_DIR="$HOME/.claude-duo/profiles/$NAME"
BRAIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLAUDE_APP="/Applications/Claude.app/Contents/MacOS/Claude"
[ -x "$CLAUDE_APP" ] || { echo "Claude Desktop not found at $CLAUDE_APP" >&2; exit 1; }
mkdir -p "$PROFILE_DIR"
CONFIG="$PROFILE_DIR/claude_desktop_config.json"
if [ ! -f "$CONFIG" ]; then
  PY3="$(command -v python3)"
  cat > "$CONFIG" <<JSON
{
  "mcpServers": {
    "duo-brain": { "command": "$PY3", "args": ["$BRAIN_DIR/server.py"],
                   "env": { "DUO_INSTANCE": "$NAME" } }
  }
}
JSON
  echo "seeded new profile: $PROFILE_DIR"
fi
export DUO_INSTANCE="$NAME"
exec "$CLAUDE_APP" --user-data-dir="$PROFILE_DIR" "$@"
