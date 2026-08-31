#!/usr/bin/env bash
# dashboard.sh — launch the career-ops Go TUI cockpit against JOB-HUNT data.
#
# The TUI (career-ops/dashboard) is a keyboard-driven terminal cockpit over your
# APPLICATIONS tracker (data/applications.md): filter/sort tabs, a funnel +
# response/interview/offer rates (Progress screen), and analytics charts
# (Stats screen: archetype bars, work-mode/location breakdowns, pay histogram,
# fit-quality & seniority pie charts). It reads the *applied* tracker, NOT the
# discovery pipeline — so it fills in as you log applications via `/career-ops apply`.
#
# Isolation: the Go BINARY is built from career-ops code, but we always point it
# at job-hunt data with --path, so it never reads/writes career-ops/data.
set -euo pipefail

JOBHUNT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="/opt/homebrew/bin:$PATH"

set -a
# shellcheck source=/dev/null
source "$JOBHUNT/career-ops.env"
set +a

ENGINE_DASH="$CAREER_OPS_CODE/dashboard"
BIN="$ENGINE_DASH/career-dashboard"

if ! command -v go >/dev/null 2>&1; then
  echo "Go toolchain not found. Install with: brew install go" >&2
  exit 1
fi

# Build once; rebuild only when the binary is missing or older than the source.
if [[ ! -x "$BIN" ]] || [[ -n "$(find "$ENGINE_DASH" -name '*.go' -newer "$BIN" -print -quit 2>/dev/null)" ]]; then
  echo "Building dashboard binary…" >&2
  (cd "$ENGINE_DASH" && go build -o career-dashboard .)
fi

# --path job-hunt root: the loader finds data/applications.md under it.
exec "$BIN" --path "$JOBHUNT" "$@"
