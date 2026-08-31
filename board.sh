#!/usr/bin/env bash
# board.sh — rebuild the discovered-postings board and serve it locally.
#
# The board is a dependency-free page over your DISCOVERY pipeline
# (data/pipeline.md): client-side search, saved views, per-column filters,
# sortable columns; click a role to open the posting.
#
# Served from here (rather than opened as a file://) it also gets a Run rail:
# Scan now / Rebuild / Drain ranking / Dashboard / career-ops engine scripts,
# and a per-role Draft button — each streaming its output into the console pane
# at the bottom. See bin/board-server.py for the command allowlist and the
# security model.
#
#   ./board.sh              build, serve on 127.0.0.1:8765, open the browser
#   ./board.sh --port 9000  use a different port
#   ./board.sh --no-open    don't open a browser
#
# Ctrl-C stops the server. board.html on disk stays a working offline viewer —
# opened directly, it renders and filters exactly the same, with the rail
# disabled because a file:// page cannot execute anything.
set -euo pipefail
JOBHUNT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

python3 "$JOBHUNT/bin/build-board.py"
exec python3 "$JOBHUNT/bin/board-server.py" "$@"
