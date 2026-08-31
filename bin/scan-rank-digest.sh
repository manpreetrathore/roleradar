#!/usr/bin/env bash
# scan-rank-digest.sh — scan + native rank + Obsidian digest for the job-hunt instance.
#
# CODE:  ~/Trials/career-ops       (read-only, shared — never written to)
# DATA:  ~/Trials/job-hunt            (all inputs + outputs)
# MIRROR:~/Trials/job-hunt/.engine    (symlinks code, points data at job-hunt/)
#
# Runs everything from the .engine mirror with node --preserve-symlinks so even
# scripts that hardcode paths relative to their own file (rank-pipeline.mjs)
# read/write JOBHUNT data, not career-ops/data.
#
# Two career-ops-native steps, no custom grading logic:
#   1. scan.mjs        — crawl portals, append new roles to job-hunt/data/pipeline.md
#   2. rank-pipeline.mjs — career-ops' own re-ranker annotates `rank: X/5 — reason`
set -euo pipefail

# Absolute path to this script's own directory (job-hunt/bin), captured BEFORE any
# cd, so we can find the co-located write-digest.py after we cd into .engine.
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
JOBHUNT_HOME="$(cd "$SELF_DIR/.." && pwd)"

# node + claude CLI on PATH for launchd/cron non-login shells.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

# Load segregated paths + engine-mirror settings.
set -a
# shellcheck source=/dev/null
source "$JOBHUNT_HOME/career-ops.env"
set +a

# Run from the engine mirror; preserve-symlinks makes import.meta.url resolve here.
cd "$JOBHUNT_ENGINE"
# shellcheck disable=SC2206
NODE_FLAGS=($JOBHUNT_NODE_FLAGS)

# Portable timeout (macOS has no `timeout`): run "$@" but kill it after $1 secs.
# Returns 124 on timeout, else the command's exit code. Prevents a hung claude
# CLI or slow portal from stalling the whole cron job (which previously timed out
# after the scheduler's 3600s limit).
run_bounded() {  # $1 = seconds, $2.. = command
  local secs="$1"; shift
  "$@" &
  local cmd_pid=$!
  ( sleep "$secs"; kill -0 "$cmd_pid" 2>/dev/null && kill -TERM "$cmd_pid" 2>/dev/null; \
    sleep 5; kill -0 "$cmd_pid" 2>/dev/null && kill -KILL "$cmd_pid" 2>/dev/null ) &
  local watch_pid=$!
  local rc=0
  wait "$cmd_pid" 2>/dev/null || rc=$?
  kill "$watch_pid" 2>/dev/null || true
  wait "$watch_pid" 2>/dev/null || true
  return $rc
}

PIPE="$CAREER_OPS_PIPELINE"
echo "=== job-hunt scan + rank: $(date '+%Y-%m-%d %H:%M %Z') ==="
echo "PIPELINE=$PIPE"

before_file="$(mktemp)"
grep '^- \[ \] http' "$PIPE" 2>/dev/null | sort > "$before_file" || true
before=$(wc -l < "$before_file" | tr -d ' ')

# STEP 1 — scan (pure Node, zero tokens). Bounded to 15 min; a hung portal must
# not stall the job. On timeout we still proceed to rank+digest with whatever
# roles are already in the pipeline.
if ! run_bounded 900 node "${NODE_FLAGS[@]}" scan.mjs --since 7 --quiet > /tmp/jobhunt-scan.out 2>&1; then
  echo "SCAN_WARN: scan.mjs failed or timed out (proceeding with existing pipeline)"
fi
tail -3 /tmp/jobhunt-scan.out 2>/dev/null || true

after_file="$(mktemp)"
grep '^- \[ \] http' "$PIPE" 2>/dev/null | sort > "$after_file" || true
after=$(wc -l < "$after_file" | tr -d ' ')

new_file="$(mktemp)"
comm -13 "$before_file" "$after_file" > "$new_file" || true
new=$(wc -l < "$new_file" | tr -d ' ')

echo "PENDING_BEFORE=$before PENDING_AFTER=$after NEW_THIS_RUN=$new"

# STEP 2 — rank un-annotated rows with career-ops' own re-ranker (uses claude CLI).
# rank-pipeline annotates from the top of ## Pending; ceiling 200/run. New roles
# append at the bottom, so on a large unranked backlog they may not be reached in
# one run — the daily cadence + re-runs drain it.
# Bounded to 20 min: the claude CLI can hang in a headless launchd env, which is
# what timed the whole job out before. If it exceeds the bound we keep whatever
# annotations it already wrote and move on to the digest — never fatal.
rank_limit=$(( new + 30 ))
[ "$rank_limit" -lt 30 ] && rank_limit=30
[ "$rank_limit" -gt 120 ] && rank_limit=120
echo "--- ranking up to $rank_limit un-annotated rows (career-ops rank-pipeline, ≤20min) ---"
if ! run_bounded 1200 node "${NODE_FLAGS[@]}" rank-pipeline.mjs --limit "$rank_limit" > /tmp/jobhunt-rank.out 2>&1; then
  echo "RANK_WARN: rank-pipeline failed or timed out (digest uses annotations written so far)"
fi
tail -4 /tmp/jobhunt-rank.out 2>/dev/null || true

# Emit today's NEWLY-ADDED rows WITH any rank annotation now present (match by URL).
new_rows_out="$(mktemp)"
echo "--- NEW ROLES THIS RUN (with rank) ---"
if [ "$new" -gt 0 ]; then
  while IFS= read -r line; do
    url=$(printf '%s' "$line" | grep -oE 'https?://[^ |]+' | head -1)
    [ -z "$url" ] && continue
    grep -F "$url" "$PIPE" | head -1
  done < "$new_file" | tee "$new_rows_out"
else
  echo "(no new roles since last scan)"
fi

# STEP 3 — write the Obsidian digest deterministically (no LLM, zero tokens).
# Always writes the FULL ranked picture; new-this-run roles are flagged 🆕.
echo "--- writing Obsidian digest ---"
python3 "$SELF_DIR/write-digest.py" --new "$(cat "$new_rows_out")" 2>&1 || echo "DIGEST_WARN: write-digest failed"

# STEP 3b — regenerate the self-contained HTML board of discovered postings.
# Same source (pipeline.md), same 🆕 new-run flags. Open ~/Trials/job-hunt/board.html.
echo "--- writing HTML board ---"
python3 "$SELF_DIR/build-board.py" --new "$(cat "$new_rows_out")" 2>&1 || echo "BOARD_WARN: build-board failed"

rm -f "$before_file" "$after_file" "$new_file" "$new_rows_out"
