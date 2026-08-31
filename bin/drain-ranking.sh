#!/usr/bin/env bash
# drain-ranking.sh — rank ALL remaining un-annotated roles in the pipeline.
# Loops career-ops rank-pipeline (via .engine) until nothing is left unranked.
set -uo pipefail

JOBHUNT_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
set -a; source "$JOBHUNT_HOME/career-ops.env"; set +a
cd "$JOBHUNT_ENGINE"
# shellcheck disable=SC2206
NODE_FLAGS=($JOBHUNT_NODE_FLAGS)
PIPE="$CAREER_OPS_PIPELINE"

count_unranked() {
  grep '^- \[ \] http' "$PIPE" 2>/dev/null | grep -vc 'rank:'
}

BATCH=120
MAX_ROUNDS=200
while [ "$#" -gt 0 ]; do
  case "$1" in
    --batch)      BATCH="$2"; shift ;;
    --max-rounds) MAX_ROUNDS="$2"; shift ;;
    *) echo "usage: drain-ranking.sh [--batch N] [--max-rounds N]" >&2; exit 1 ;;
  esac
  shift
done

round=0
while : ; do
  un=$(count_unranked)
  echo ">>> round $round: $un unranked remaining ($(date '+%H:%M:%S'))"
  [ "$un" -le 0 ] && { echo "ALL RANKED."; break; }
  round=$((round+1))
  # Batch size is measured, not guessed (2026-08-30, 2490-row backlog):
  #   --limit 60  -> 60/60  ranked, 1.48s/role
  #   --limit 120 -> 120/120 ranked, 1.61s/role   <- largest that still completes
  #   --limit 200 -> 90/200  ranked, 1.88s/role   <- degrades, as warned below
  # Override with:  ./bin/drain-ranking.sh --batch N --max-rounds N
  node "${NODE_FLAGS[@]}" rank-pipeline.mjs --limit "$BATCH" 2>&1 | tail -3
  # No-progress guard: if a round annotates nothing (out of tokens, unparseable
  # rows), stop rather than burn the remaining rounds on the same failure.
  now=$(count_unranked)
  if [ "$now" -ge "$un" ]; then
    echo "STOP: round $round made no progress ($now still unranked) — likely out of tokens."
    break
  fi
  [ "$round" -ge "$MAX_ROUNDS" ] && { echo "STOP: hit $MAX_ROUNDS rounds, $(count_unranked) still unranked"; break; }
done
echo "FINAL unranked: $(count_unranked)"
