#!/usr/bin/env bash
# draft-role.sh — one-command per-role application drafter for the "job-hunt" hunt.
#
#   ./draft-role.sh [--yes] [--eval-only] <job-url>
#
# Runs the career-ops pipeline for a single role, in order, and STOPS before
# submitting. Nothing is ever auto-applied — you review the artifacts and click
# apply yourself.
#
#   --yes        skip the interactive "continue?" prompt (for the board's Draft
#                button, which asks in the UI instead). Without it the prompt
#                behaves exactly as it always has.
#   --eval-only  run stage 1 (oferta) and stop — evaluation report only.
#
#   1. oferta     → A–G evaluation + report (reports/) ; decides if worth continuing
#   2. latex-tex  → tailor resume.tex to this JD (in place, formatting preserved)
#   3. pdf        → ATS-optimized PDF (output/)
#   4. cover      → tailored cover letter (if the role likely needs one)
#   5. contacto   → find referral + draft LinkedIn outreach
#
# CODE:  ~/Trials/career-ops (read-only) ; DATA: ~/Trials/job-hunt (all artifacts)
# Each stage runs as a `claude -p` worker with the mode + your profile as the
# system prompt — the same supported non-interactive path career-ops' batch
# runner uses.
set -uo pipefail

JOBHUNT_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

ASSUME_YES=0
EVAL_ONLY=0
URL=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes|-y)    ASSUME_YES=1 ;;
    --eval-only) EVAL_ONLY=1 ;;
    -*)          echo "unknown option: $1" >&2
                 echo "usage: ./draft-role.sh [--yes] [--eval-only] <job-url>" >&2
                 exit 1 ;;
    *)           URL="$1" ;;
  esac
  shift
done

if [ -z "$URL" ]; then
  echo "usage: ./draft-role.sh [--yes] [--eval-only] <job-url>"
  exit 1
fi

if ! command -v claude >/dev/null 2>&1; then
  echo "ERROR: 'claude' CLI not found on PATH." >&2
  exit 1
fi

# Redirect all career-ops data paths into job-hunt/ + load engine-mirror settings.
set -a
# shellcheck source=/dev/null
source "$JOBHUNT_HOME/career-ops.env"
set +a
# Run from the .engine mirror so any scripts the modes invoke (generate-pdf,
# latex extraction, etc.) read/write JOBHUNT data. .engine/modes already prefers
# job-hunt's _profile.md/_custom.md via symlinks.
cd "$JOBHUNT_ENGINE"

# Build a system prompt = _shared + _profile + _custom + the named mode file,
# all resolved through .engine/modes (job-hunt's user-layer files win there).
build_sysprompt() {  # $1 = mode name (file under modes/)
  local mode="$1" f
  for f in "modes/_shared.md" "modes/_profile.md" "modes/_custom.md" "modes/${mode}.md"; do
    [ -f "$f" ] && { printf '\n\n===== %s =====\n\n' "$f"; cat "$f"; }
  done
  printf '\n\n===== Runtime personalization: %s =====\n\n' "$CAREER_OPS_PROFILE"
  [ -f "$CAREER_OPS_PROFILE" ] && sed 's/^/    /' "$CAREER_OPS_PROFILE"
}

run_mode() {  # $1 = mode name, $2 = task instruction
  local mode="$1" task="$2" sp
  sp="$(mktemp)"
  build_sysprompt "$mode" > "$sp"
  echo ""
  echo "════════════════════════════════════════════════════════════"
  echo "▶ career-ops ${mode}"
  echo "════════════════════════════════════════════════════════════"
  claude -p --dangerously-skip-permissions \
         --append-system-prompt-file "$sp" "$task"
  local rc=$?
  rm -f "$sp"
  return $rc
}

echo "draft-role: $URL"
echo "artifacts → $JOBHUNT_HOME/reports , $JOBHUNT_HOME/output"
echo "NOTE: this drafts only — it never submits. You review + apply yourself."

# 1) Evaluate. This also writes the report + slug used by later stages.
run_mode "oferta" "Evaluate this job posting end to end and write the report to reports/: ${URL}. If the posting is dead/closed or scores below the recommend threshold, say so clearly and STOP (do not tailor a CV for a dead or poor-fit role)." || {
  echo "oferta stage failed; stopping." ; exit 1 ; }

echo ""
if [ "$EVAL_ONLY" = "1" ]; then
  echo "--eval-only: stopped after evaluation. Report is in $JOBHUNT_HOME/reports/."
  exit 0
fi
if [ "$ASSUME_YES" = "1" ]; then
  echo "--yes: continuing to CV tailoring + PDF + cover + outreach."
else
  read -r -p "Continue to CV tailoring + PDF + cover + outreach for this role? [Y/n] " ans
  case "${ans:-Y}" in
    [nN]*) echo "Stopped after evaluation. Report is in $JOBHUNT_HOME/reports/." ; exit 0 ;;
  esac
fi

# 2) Tailor the LaTeX CV in place to this JD.
run_mode "latex-tex" "Tailor my resume.tex (config/profile.yml -> latex.source) to the job at ${URL}, using the evaluation report just written for this role. Preserve all formatting/macros; only rewrite bullet/skill prose. Report which bullets changed."

# 3) Build the ATS PDF.
run_mode "pdf" "Generate an ATS-optimized PDF CV tailored to the job at ${URL} (use the report for this role). Write the PDF into output/ and tell me the exact path."

# 4) Cover letter.
run_mode "cover" "Write a tailored cover letter for the job at ${URL}, using this role's evaluation report as the starting draft. Save it under output/ and print the path."

# 5) Outreach / referral.
run_mode "contacto" "For the job at ${URL}, identify the best referral/hiring-manager/recruiter contact and draft a short LinkedIn connection message tied to this application. Print the target(s) and the message."

echo ""
echo "════════════════════════════════════════════════════════════"
echo "✓ Drafting complete — NOTHING was submitted."
echo "  Review artifacts in:"
echo "    reports/ (evaluation)   $JOBHUNT_HOME/reports/"
echo "    output/  (CV PDF, cover) $JOBHUNT_HOME/output/"
echo "    resume.tex (tailored in place) $JOBHUNT_HOME/resume.tex"
echo "  Then apply yourself. To log it afterward, open Claude and run /career-ops apply."
echo "════════════════════════════════════════════════════════════"
