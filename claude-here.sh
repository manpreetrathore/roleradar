#!/usr/bin/env bash
# claude-here.sh — open a Claude Code session wired to job-hunt's data.
#
# Launches `claude` from the .engine mirror with job-hunt's env loaded, so the
# career-ops skill operates on YOUR job-hunt data (pipeline, cv, reports, resume)
# and never touches ~/Trials/career-ops/data.
#
# Inside the session, career-ops is a user-invocable skill, so use the
# /career-ops slash command (or just ask naturally). Examples:
#   /career-ops scan
#   /career-ops oferta https://…
#   /career-ops tracker   ·   /career-ops followup   ·   /career-ops apply
#
# Any extra args are passed through to claude (e.g. ./claude-here.sh --model opus).
set -euo pipefail

JOBHUNT_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

set -a
# shellcheck source=/dev/null
source "$JOBHUNT_HOME/career-ops.env"
set +a

cd "$JOBHUNT_ENGINE"
echo "career-ops (job-hunt data) — use /career-ops in the session (e.g. /career-ops scan,"
echo "/career-ops oferta <url>). Data: $JOBHUNT_HOME  (career-ops repo untouched)."
exec claude "$@"
