#!/usr/bin/env bash
# scan-now.sh — run the full job-hunt pipeline manually, on demand.
#
#   scan (crawl portals) → rank (career-ops rank-pipeline) → write Obsidian digest
#
# Zero-token, no Hermes required. Everything reads/writes ~/Trials/job-hunt only.
# After it finishes, review results in Obsidian (Job Search → today's digest) or
# directly in ~/Trials/job-hunt/data/pipeline.md.
exec bash "$(dirname "$0")/bin/scan-rank-digest.sh"
