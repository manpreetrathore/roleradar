#!/usr/bin/env bash
# check-cv-pages.sh — enforce a page-count budget on a rendered CV PDF.
#
# job-hunt-owned equivalent of career-ops' generate-pdf.mjs --max-pages/
# --strict-pages, for the latex-tex/resume.tex path: that path compiles via
# tectonic/pdflatex directly and has no built-in page-count check (unlike the
# cv.md -> HTML -> generate-pdf.mjs path, which does). This script is called
# from modes/_custom.md's house rule after every latex-tex run.
#
#   ./bin/check-cv-pages.sh <pdf-path> [max-pages]   (default max-pages: 1)
#
# Exit 0 and print the page count if within budget.
# Exit 1 with trimming guidance if over budget.
# Exit 2 if the PDF or pdfinfo can't be read.
set -euo pipefail

PDF="${1:-}"
MAX="${2:-1}"

if [ -z "$PDF" ]; then
  echo "usage: ./bin/check-cv-pages.sh <pdf-path> [max-pages]" >&2
  exit 2
fi
if [ ! -f "$PDF" ]; then
  echo "check-cv-pages: no such file: $PDF" >&2
  exit 2
fi
if ! command -v pdfinfo >/dev/null 2>&1; then
  echo "check-cv-pages: pdfinfo not found on PATH (brew install poppler)" >&2
  exit 2
fi

PAGES="$(pdfinfo "$PDF" 2>/dev/null | awk -F': *' '/^Pages:/ {print $2}')"
if [ -z "$PAGES" ]; then
  echo "check-cv-pages: could not read a page count from $PDF" >&2
  exit 2
fi

if [ "$PAGES" -le "$MAX" ]; then
  echo "check-cv-pages: OK — $PDF is $PAGES page(s), within the $MAX-page budget."
  exit 0
fi

echo "check-cv-pages: OVERFLOW — $PDF is $PAGES pages; the budget is $MAX." >&2
echo "  Trim lower-priority bullets, older roles, or secondary skills; or tighten" >&2
echo "  resume.tex spacing (\\setstretch, margins, font size), then re-run latex-tex." >&2
exit 1
