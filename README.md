# RoleRadar

A self-contained job search for **Manpreet Rathore**, targeting SDE2/SWE-III
(current level, highest match), SDE3/Senior/Staff, AI-Agent-Platform, Senior
Backend, and Research/Applied-Research Engineer roles **worldwide**
(sponsorship-friendly).

RoleRadar is a data-isolation layer + local board UI on top of the
**career-ops** engine — scanning, ranking, evaluation, CV/cover generation
are all career-ops' own code. This repo holds only your data plus a few thin
convenience wrappers, checked out as career-ops' sibling directory (see
*Getting Started* below). **Nothing here writes to the career-ops repo.**

> This particular checkout's local folder is still named `job-hunt/` on disk.
> That's fine — every path in this repo is self-locating, so the folder can
> be named anything, `roleradar/` included; nothing depends on it.

> **You run everything manually.** There is no scheduler and no background
> automation — you trigger a scan when you want one and read the results in
> Obsidian or `data/pipeline.md`. (A Hermes cron once did this at 8am; it was
> removed by choice. See *Re-enabling automation* at the end if you want it back.)

---

## Getting Started

This repo is **not standalone** — it's a thin data-isolation layer over
[career-ops](https://github.com/santifer/career-ops), which does all the actual
scanning/ranking/evaluation/CV work. You need **both repos, checked out as
sibling directories**, before anything here will run:

```
~/Trials/career-ops/     ← the engine (shared, read-only from here)
~/Trials/job-hunt/       ← this repo (your data + a few wrapper scripts)
```

They don't have to live at `~/Trials/` specifically — any parent directory
works, as long as the two repos are siblings inside it. `.engine/` and
`career-ops.env` resolve the sibling path automatically; only set
`export CAREER_OPS_CODE=/path/to/career-ops` yourself if your career-ops
checkout lives somewhere else entirely (not a sibling).

### Quick setup — as close to one command as this gets

```bash
mkdir -p ~/dev && cd ~/dev \
  && npx @santifer/career-ops init \
  && git clone <ROLERADAR_REPO_URL> roleradar \
  && cd roleradar \
  && mkdir -p data output reports \
  && ./cops-jobhunt doctor.mjs
```

Replace `<ROLERADAR_REPO_URL>` with wherever you push this repo (e.g.
`git@github.com:<you>/roleradar.git`). `npx @santifer/career-ops init` is
career-ops' own installer — it clones career-ops into `./career-ops` and
installs its dependencies (it may prompt you for a couple of choices; see
career-ops' docs if you want a fully non-interactive install). Everything
after that is this repo's own wiring. `doctor.mjs`'s output tells you exactly
what's still missing (your `cv.md`, `config/profile.yml`, etc.) — that's
*Bring your own identity*, step 4 below; nothing above can do that part for
you, since it's your data.

If you'd rather understand (or troubleshoot) each piece individually, the
same setup broken into steps:

### Prerequisites

- **Node.js** (career-ops requires ≥18, ≥22.5 recommended) and **npm**.
- **Python 3** (stdlib only — the board and digest scripts have zero
  dependencies).
- An AI CLI career-ops can drive: **Claude Code** (what this repo's wrappers
  assume — `claude` on your `PATH`), or Codex/OpenCode/Gemini/etc. (career-ops
  is multi-CLI; you'd adapt `claude-here.sh`/`draft-role.sh` accordingly).
- Optional: **Go** (only for `dashboard.sh`'s TUI), **poppler**'s `pdfinfo`
  via `brew install poppler` (only for `bin/check-cv-pages.sh`'s page-count
  check), an **Obsidian** vault (only for the daily digest).

### 1. Get career-ops

Follow career-ops' own Quick Start to get it cloned as the sibling directory
above and its dependencies installed — see its `README.md` or
`docs/SETUP.md` for the current install command (`npx`/global-install/manual
`git clone` options) and CLI login/billing setup. Once it's installed, you
should have `~/Trials/career-ops` with `node_modules/` already populated.

### 2. Get this repo (roleradar)

Clone/place this repo as career-ops' sibling, per the layout above.

### 3. Validate the wiring

```bash
cd roleradar   # or whatever you named the local folder
mkdir -p data output reports   # see note below — do this before running doctor
./cops-jobhunt doctor.mjs
```

> **Why the `mkdir` first:** `.engine/data`, `.engine/output`, and
> `.engine/reports` are symlinks back into this repo's own `data/`, `output/`,
> `reports/` — which don't exist yet on a fresh clone (git doesn't track empty
> directories, and these hold generated data anyway — see `.gitignore`).
> `doctor.mjs` tries to auto-create them, but it runs from inside `.engine`,
> where the path already "exists" as a dangling symlink — so its own
> auto-create fails with a `✗`. Creating the three real directories once,
> directly in this repo's root, sidesteps that; the symlinks resolve
> immediately after.

This runs career-ops' own setup-validation checklist (`doctor.mjs`) through
the `.engine` mirror, so it checks *your job-hunt data*, not career-ops'
internal defaults: Node version, CLI/billing detection, dependencies
installed, `config/profile.yml` present, `portals.yml` ATS slugs resolve,
`data/` writable, and more. Everything else it flags (missing `cv.md`,
`config/profile.yml`, `modes/_profile.md`) is expected at this point —
that's step 4, next.

### 4. Bring your own identity

career-ops needs to know who you are and what you're targeting. Two ways to
do this — pick one, or start manual and refine via chat later:

**Manual:**
```bash
cp config/profile.yml.example config/profile.yml   # then edit by hand
cp .engine/modes/_custom.template.md  modes/_custom.md
cp .engine/modes/_profile.template.md modes/_profile.md
```
Then add your own `cv.md` (markdown CV — see the existing structure for the
expected shape), `resume.tex` (LaTeX source, if you use the `latex-tex`
tailoring path), and `documents/` (resume PDF, LinkedIn export — these feed
the profile-building interview below).

**Chat-driven (recommended for a first pass):**
```bash
./claude-here.sh
```
then inside the session:
```
/career-ops interview
```
This is career-ops' interactive onboarding interview — it asks you about
your target roles, achievements, and metrics one question at a time, and
writes `cv.md`, `config/profile.yml`, and `modes/_profile.md` for you. It
won't touch `resume.tex` or `modes/_custom.md` (house rules), so still copy/
fill those two yourself.

All of the above are gitignored — none of it leaves your machine if you push
this repo.

### 5. Spin up the actual working server

Optional first: if you want the daily digest written into an Obsidian vault,
set `OBSIDIAN_VAULT` near the bottom of `career-ops.env` to your vault's
folder path. Leave it blank (the default) to skip the digest — nothing else
depends on it.

```bash
./board.sh
```

Rebuilds the board from `data/pipeline.md` and serves it at
`http://127.0.0.1:8765` with a live Run rail (Scan / Rebuild / Drain ranking /
Dashboard / Draft). On a brand-new setup `data/pipeline.md` doesn't exist yet,
so the board opens empty — that's expected until your first scan.

```bash
./scan-now.sh              # first pipeline refresh: scan → rank → digest
./draft-role.sh <job-url>  # draft a full application for one role
./claude-here.sh           # interactive career-ops session on your data
./dashboard.sh             # optional: Go TUI over data/applications.md
```

See *TL;DR* below for the day-to-day version of this once you're set up.

### Troubleshooting

- Re-run `./cops-jobhunt doctor.mjs` any time something seems off — it's the
  fastest way to tell "my setup is broken" from "career-ops itself has an
  issue."
- career-ops' own `docs/FAQ.md`, `docs/SETUP.md`, `docs/RUNNING_ON_A_BUDGET.md`
  (cheap/free-tier models) are mirrored at `.engine/docs/` — read them there
  rather than duplicating them here, since they cover career-ops internals
  this repo doesn't own.
- If a `.engine/*` symlink is broken (career-ops added/removed files since
  this mirror was captured), see *Rebuilding the `.engine` mirror* further
  down.

---

## TL;DR — the two commands you actually use

```bash
# 1. Refresh the pipeline: scan new roles → rank them → update the Obsidian digest
cd ~/Trials/job-hunt && ./scan-now.sh

# 2. Draft a full application for one role (stops before you submit)
cd ~/Trials/job-hunt && ./draft-role.sh <job-url>
# non-interactive variants (what the board's Draft button uses):
#   ./draft-role.sh --eval-only <url>   evaluation report only, then stop
#   ./draft-role.sh --yes <url>         full chain, no [Y/n] prompt

# 3. Work interactively in Claude Code (career-ops skill on your data)
cd ~/Trials/job-hunt && ./claude-here.sh      # then use /career-ops in the session (e.g. /career-ops scan, /career-ops oferta <url>)
```

Then read results in **Obsidian** (Job Search → today's *Job Digest*, or *New
Roles Log* for what's new) or directly in `~/Trials/job-hunt/data/pipeline.md`.

---

## What this is (and what career-ops already gives you)

Be clear on the split, so you know what's "yours" vs. what's just career-ops:

| Capability | Provided by |
|---|---|
| Crawl job portals | **career-ops** `scan.mjs` |
| Score/rank each role (`rank: X/5 — reason`) | **career-ops** `rank-pipeline.mjs` |
| Evaluate a role (A–G), tailor CV/cover/PDF, outreach | **career-ops** modes (`oferta`/`latex-tex`/`cover`/`contacto`) |
| Application tracker, follow-ups, rejection patterns | **career-ops** (`tracker`/`followup`/`patterns`) |
| **Data isolation** (this hunt vs. manual career-ops runs) | **this folder** (`.engine` mirror + `career-ops.env`) |
| **Convenience wrappers** (one command to scan+rank+digest, or draft a full app) | **this folder** (`scan-now.sh`, `draft-role.sh`) |
| **Obsidian digest** (pretty view of the ranked pipeline) | **this folder** (`bin/write-digest.py`) |

Honest summary: career-ops does all the heavy lifting. This folder adds **data
isolation** (the one piece with real engineering value) plus **convenience
scripts** and a **nicer Obsidian view**. If you ever want less, you can run
career-ops' commands directly and read `data/pipeline.md` — you lose only the
convenience and the Obsidian formatting, not any capability.

---

## Folder layout

```
~/Trials/career-ops     ← ENGINE CODE (shared, read-only, never modified)
~/Trials/job-hunt       ← THIS instance: all data + wrappers
  ├── config/profile.yml   your profile (targets, comp, location, visa)
  ├── modes/_profile.md     your target-role framing (job-hunt's copy; overrides repo's)
  ├── modes/_custom.md      your house rules for generated content
  ├── cv.md                 CV source of truth (used for scoring/tailoring)
  ├── resume.tex            your Overleaf LaTeX CV (tailored in place by draft-role)
  ├── portals.yml           which companies/boards get scanned
  ├── documents/            source PDFs (SDE2 resume, LinkedIn export)
  ├── data/                 pipeline.md (roles + rank annotations), scan-history, applications ← auto
  ├── reports/              per-role A–G evaluations ← auto
  ├── output/               tailored CV PDFs + cover letters ← auto
  ├── .engine/              symlink mirror (isolation — see below)
  ├── bin/
  │   ├── scan-rank-digest.sh   the full pipeline (scan → rank → digest)
  │   ├── write-digest.py       deterministic Obsidian digest writer (no LLM)
  │   ├── build-board.py        renders board.html from pipeline.md + the template (no LLM)
  │   ├── board-template.html   the board's markup/CSS/JS (edit the page here)
  │   ├── board-server.py       local control server — serves the board, runs commands
  │   ├── test-board-server.py  tests for the server's guards, lanes and streaming
  │   └── drain-ranking.sh      rank every remaining un-annotated role
  ├── career-ops.env        env: CAREER_OPS_* paths + engine-mirror settings
  ├── scan-now.sh           → runs bin/scan-rank-digest.sh
  ├── draft-role.sh         one-command per-role drafter (eval→CV→PDF→cover→outreach)
  ├── dashboard.sh          launch the Go TUI cockpit over data/applications.md
  ├── board.sh              rebuild + SERVE the board at 127.0.0.1:8765 (with Run rail)
  ├── cops-jobhunt          run any career-ops script against job-hunt data
  └── README.md             this file
```

---

## How isolation works (the `.engine` mirror) — read this once

**Purpose:** keep this automated hunt's data completely separate from any manual
career-ops runs you do in `~/Trials/career-ops`, so the two never collide.

Two mechanisms together:

1. **`CAREER_OPS_*` env vars** (in `career-ops.env`) — career-ops reads these to
   locate its data. We point `PIPELINE`, `PROFILE`, `CV`, `REPORTS`, etc. at
   `~/Trials/job-hunt`. Most scripts (`scan.mjs`, the modes) honor them.

2. **`.engine/` symlink mirror** — **some career-ops scripts (notably
   `rank-pipeline.mjs`) ignore the env vars** and hardcode paths relative to their
   own file location. Left alone, `rank-pipeline` would write to
   `career-ops/data/pipeline.md` regardless of env vars (this actually happened
   during setup and polluted the career-ops data — now reverted). `.engine/`
   fixes it: it symlinks the career-ops **code**, but points
   `data / cv.md / config / portals.yml / resume.tex / documents / reports /
   output / modes(_profile,_custom)` at **job-hunt's** real files. Scripts run
   from `.engine` with `node --preserve-symlinks-main --preserve-symlinks`, which
   makes `import.meta.url` resolve inside `.engine` (i.e. job-hunt) instead of the
   real career-ops location. All wrappers do this automatically.

**Is that all `.engine` does?** Yes — it's purely a targeted workaround for
career-ops scripts that don't respect env-var path overrides. Nothing else.

**One maintenance note:** the `.engine` symlinks are **absolute paths**. If
career-ops gains or removes top-level files (e.g. after `hermes update` or
`npm update` in the repo), rebuild the mirror. Ask the agent to "rebuild the
job-hunt .engine mirror", or see the rebuild recipe at the bottom.

---

## Your workflow (all manual)

### 1. Refresh the pipeline

```bash
cd ~/Trials/job-hunt && ./scan-now.sh
```

This runs three steps, zero tokens except the ranking:
- **scan** (`scan.mjs`) — crawls portals, appends new roles to `data/pipeline.md`.
- **rank** (`rank-pipeline.mjs`) — career-ops scores un-annotated rows `rank: X/5 —
  reason` (uses the `claude` CLI; ~30 roles/run, bounded to 20 min so it can't hang).
- **digest** (`bin/write-digest.py`) — writes ONE note per day to Obsidian:
  `Job Search/Digests/{date} Job Digest.md`, showing the full ranked picture
  (⭐ Strong 4.0+ / Good 3.0–3.9 / Marginal / Skip), with new-this-run roles
  flagged 🆕. Also updates the `Job Search Dashboard` index.

Run it a few times to drain the unranked backlog (only ~30 rank per run).

### 2. Read the results

- **Obsidian (recommended):** open `Job Search → Job Search Dashboard`. The hub now
  shows, refreshed on every scan: an **At a glance** stats table (last scan, totals,
  strong/good/marginal counts, new-this-run) and a **Top roles right now** table (the
  best Strong/Good 3.0+ roles, clickable, highest score first). Drill into today's
  *Job Digest* for the full ranked lists (marginal/skip/unranked too). The digest index
  uses Dataview if enabled, with a plain-text fallback list underneath.
- **Or raw:** `~/Trials/job-hunt/data/pipeline.md` — every role line ends with its
  `rank: X/5 — reason`. Same data, no formatting.

### 2a. Browse discovered postings in the HTML board

```bash
cd ~/Trials/job-hunt && ./board.sh    # rebuild + serve at http://127.0.0.1:8765
```

The board is a dependency-free page over the DISCOVERY pipeline (`data/pipeline.md`)
— all ~600 roles with a **generic query box**, saved views, per-column filters and
sortable columns. Click a role to open the posting. Regenerated automatically on
every `./scan-now.sh`, so **bookmark it and reload daily**. Zero tokens.

**Served by `./board.sh` it also gets a Run rail** — the terminal commands, on the
page, streaming their output into a console pane at the bottom:

| Rail item | Runs | Key |
|---|---|---|
| Scan now | `./scan-now.sh` (~35 min) | `S` |
| Rebuild board | `bin/build-board.py` | `R` |
| Drain ranking | `bin/drain-ranking.sh` | `D` |
| Dashboard | `./dashboard.sh` in a new Terminal window | `T` |
| engine dropdown | `./cops-jobhunt <script>` — doctor, tracker, `scan.mjs --since 7`, `rank-pipeline.mjs --limit 40`, verify-portals, discover-ats (preview), validate-portals, verify-pipeline | |
| **Draft** (per row) | `./draft-role.sh` for that role — *Evaluate only* or *Full draft* | |

Close the tab mid-scan and come back: the console replays the log and reattaches.
When a run finishes the table refreshes in place, keeping your filter and scroll.
Ctrl-C in the terminal stops the server.

**Auto-rank.** A checkbox in the rail (on by default) scores new roles right after a
scan finds them. Two things make it work: the new rows are first **hoisted to the top of
`## Pending`** — `rank-pipeline` selects in file order from the top (`selectBatch`) and
scans append at the bottom, so otherwise a backlog would keep them from ever being
reached — and then ranking runs in rounds of up to 200 (rank-pipeline's own
`LIMIT_CEILING`) until they are all done, up to 12 rounds.

Best-effort by design: with no `claude` on PATH — or if a round fails, runs out of
tokens, or makes no progress — it stops and says so in the console. The scan's results
are already saved, so nothing fails. The hoist is a pure reorder and refuses to write
unless the output is a permutation of the input.

**Ranking cost and batch size** (measured 2026-08-30 against a 2490-row backlog):

| `--limit` | ranked | rate | completes the ask? |
|---|---|---|---|
| 60 | 60/60 | 1.48 s/role | yes |
| **120** | **120/120** | **1.61 s/role** | **yes — largest that does** |
| 200 | 90/200 | 1.88 s/role | no, 45% — the degradation warned about in the script |

So `drain-ranking.sh` uses **120** and takes `--batch N` / `--max-rounds N` to override.
It also stops early if a round annotates nothing, which is what running out of tokens
looks like. Budget roughly **1.6s per role** — ~40 min per 1500 roles. The Drain button's
confirm quotes the live unranked count and an estimate rather than "can run long".

**Runtimes.** `scan.mjs` prints nothing while it crawls — the console shows `quiet MM:SS`
so silence doesn't read as a hang. `verify-portals.mjs` probes all 311 tracked companies
**sequentially**, and every unreachable portal costs the full 10s fetch timeout
(`providers/_http.mjs:10`), so budget **8–12 minutes** for a full sweep.

**Concurrency.** `scan`, `drain` and the engine scripts all mutate `pipeline.md`, so
they share one lane — start one and the others grey out. Drafting has its own lane,
so you can draft an application while a scan runs.

**Offline.** `board.html` on disk stays a working static viewer: open it directly and
it renders, filters and sorts exactly the same, with the Run rail disabled (a
`file://` page cannot execute anything). Still syncs to your phone via iCloud/Obsidian.

**Security** (it runs shell scripts, so this matters — see `bin/board-server.py`):
binds `127.0.0.1` only; a session token minted per start is required on every API
call as a header, so another tab in your browser cannot drive it; the `Host` header
must be loopback; there is **no shell and no arbitrary-command endpoint** — commands
come from a fixed table, engine scripts from an allowlist, and a Draft URL must
already exist in `pipeline.md`. Run `python3 bin/test-board-server.py` to verify.

**Query language** (type in the box; tokens are AND-combined, prefix `-` to negate):

| Token | Meaning |
|---|---|
| `role:backend` | title contains "backend" (aliases `title:` `job:`) |
| `loc:india` | location contains "india" (aliases `location:` `place:`) |
| `loc:india,remote` | comma = **OR** within a field (india OR remote) |
| `company:anthropic` | company contains … (alias `co:`) |
| `why:mcp` | rank reason contains … (aliases `reason:` `note:`) |
| `score:>=4` | numeric ops `> >= < <= =` (bare `score:4` means ≥4) |
| `tier:strong` | strong / good / marginal / skip / unranked |
| `age:<=7` | posted within N days |
| `posted:>=2026-08-20` | posted on/after a date |
| `is:new` `is:ranked` | flags (`-is:new` to exclude) |
| `"machine learning"` | quote multi-word phrases |
| bare words | search company + role + location + why |

Examples: `loc:india role:backend` · `tier:strong -loc:usa` · `score:>=4 age:<=7` ·
`loc:india,remote score:>3`. **Your filter is saved in the page URL** — bookmark it
(or click 🔗 Copy link) to reload the exact same view every day. In-page `?` expander
documents the full syntax.

Also on the board:
- **Per-column filter dropdowns** — every column header (Score, Company, Role,
  Location, Posted) has a ▾ button that opens a checklist of that column's distinct
  values, each with a count and a search box. Tick the values you want; combine across
  columns (all AND together) and with the query box. The ▾ shows a badge when active;
  "Clear all" resets everything. This is the spreadsheet-style "show me the list of
  companies/locations" view.
- **📋 Copy URLs** — copies every currently-visible posting URL (one per line) to the
  clipboard, so you can paste your filtered shortlist anywhere.

Both the query text AND the column filters are saved in the page URL — bookmark it
(or click 🔗 Copy link) to reload the exact same view every day.

This is the best surface for skimming/searching discovered roles; the Obsidian hub's
*Top roles* table is the quick-glance subset, the digest notes are the full bucketed
lists.





### 2b. Track applications in the terminal TUI (optional)

```bash
cd ~/Trials/job-hunt && ./dashboard.sh
```

A keyboard-driven Go TUI cockpit over your **applications** tracker
(`data/applications.md`) — filter/sort tabs, a Progress screen (funnel +
response/interview/offer rates), and a Stats screen (archetype bars,
work-mode/location breakdowns, pay histogram, fit-quality & seniority pie charts).

Notes:
- It reads the **applied** tracker, not the discovery pipeline — so it fills in as you
  log applications (`/career-ops apply`). Empty until you've logged some.
- Requires Go (`brew install go`). `dashboard.sh` builds the binary from career-ops
  code once (rebuilds only when the Go source changes) and always runs it with
  `--path ~/Trials/job-hunt`, so it **never touches career-ops/data**.
- Distinct from `npm run serve:dashboard` in career-ops, which points at the
  career-ops repo's own tracker — use `./dashboard.sh` here instead.

### 3. Apply to a role (nothing auto-submits)

Pick a Strong/Good role, copy its URL:

```bash
cd ~/Trials/job-hunt && ./draft-role.sh <job-url>
# non-interactive variants (what the board's Draft button uses):
#   ./draft-role.sh --eval-only <url>   evaluation report only, then stop
#   ./draft-role.sh --yes <url>         full chain, no [Y/n] prompt
```

Runs the full pipeline for that one role and **stops before submission**:
1. `oferta`    → A–G evaluation + report in `reports/`. If the role is dead or a
   poor fit it says so and stops (asks you before tailoring anything).
2. `latex-tex` → tailors `resume.tex` to the JD (formatting preserved).
3. `pdf`       → ATS-optimized PDF into `output/`.
4. `cover`     → tailored cover letter into `output/`.
5. `contacto`  → finds a referral/hiring-manager contact + drafts LinkedIn outreach.

Then **you** review the artifacts and submit the application yourself.

### 4. Use it from Claude Code (interactive career-ops)

This is the richest way to work — the career-ops engine driven by an interactive
Claude session, operating on YOUR job-hunt data (not the career-ops repo's).

**Easiest — the launcher:**
```bash
cd ~/Trials/job-hunt && ./claude-here.sh
```
That's it. `claude-here.sh` sources the env, `cd`s into the `.engine` mirror, and
opens Claude Code already wired to job-hunt's pipeline / cv / resume / reports.

**Manual equivalent** (if you prefer to see the steps):
```bash
cd ~/Trials/job-hunt && set -a; source career-ops.env; set +a
cd .engine && claude
```

**How to invoke career-ops inside the session:**
career-ops is a **user-invocable skill**, so in interactive Claude Code (v2.1+) it
shows up as a **`/career-ops` slash command** — type `/career-ops` and pick/pass a
mode. You can also just ask in plain language; the skill auto-triggers on intent.
Both work:

| You want to… | Slash command | …or just say |
|---|---|---|
| Show the menu | `/career-ops` | "run career-ops" |
| Scan portals | `/career-ops scan` | "run career-ops scan" |
| Evaluate a role | `/career-ops oferta https://…` | "evaluate this JD with career-ops: https://…" |
| Tailor your CV to a JD | `/career-ops latex-tex` | "career-ops latex-tex for https://…" |
| Cover letter | `/career-ops cover` | "career-ops cover for https://…" |
| Find a referral + outreach | `/career-ops contacto` | "career-ops contacto for {company}" |
| Log an application you submitted | `/career-ops apply` | "career-ops apply" |
| View tracker | `/career-ops tracker` | "career-ops tracker" |
| Weekly follow-up nudges | `/career-ops followup` | "career-ops followup" |
| Rejection-pattern analysis | `/career-ops patterns` | "career-ops patterns" |

> Note: the `/career-ops` slash command appears in **interactive** Claude Code.
> In headless/`-p` mode it's exposed as a skill the model calls rather than a
> visible `/` command — same behavior, different surface.

Everything writes to `~/Trials/job-hunt/` (reports, tailored resume.tex, output
PDFs, tracker). The `~/Trials/career-ops` repo is never touched.

> **Why `.engine` and not just `cd ~/Trials/job-hunt`?** The career-ops skill
> and all the engine scripts live in the career-ops repo. `.engine` mirrors that
> code but redirects data to job-hunt — so Claude Code finds the skill AND reads
> your data. Running `claude` from `~/Trials/job-hunt` directly would NOT find the
> career-ops skill (the skill files aren't there). Always use `.engine` (the
> launcher does this for you).

### Plain engine scripts (no AI)

```bash
cd ~/Trials/job-hunt
./cops-jobhunt tracker.mjs               # view application tracker
./cops-jobhunt rank-pipeline.mjs --limit 40   # rank more pending rows
./cops-jobhunt doctor.mjs                # health check (confirms job-hunt paths)
```

---

## Your targeting (encoded in config/profile.yml + modes/_profile.md)

- **Level:** currently SDE2. **Highest-match = lateral roles at your level** —
  SDE2 / SWE III (Google) / Software Engineer II / L4 / E4. SDE3/Senior are
  desirable stretch-ups. Junior/New-grad/SDE1/L3 = below level. **Staff /
  Principal / Distinguished / Fellow are EXCLUDED** (need ~7-8+ YOE) — filtered
  out in `portals.yml`. Lead is kept (often IC-senior).
- **Archetypes (all primary):** SDE2/SWE-III lateral · AI/Agent Platform Engineer ·
  Senior Backend · Senior SWE · Research/Applied-Research/ML-Systems
  Engineer. (Pure PhD-gated Research Scientist = stretch.)
- **Comp:** INR 70–100 LPA target, 50 LPA walk-away. **Notice: 30 days** (lead with it).
- **Location:** anywhere — global remote, India, or relocation with sponsorship.
  Authorized in India only; needs sponsorship elsewhere (US-only-no-sponsorship
  roles are auto-filtered by `portals.yml`).

To retune: edit `config/profile.yml` (comp/level/location), `modes/_profile.md`
(role framing), or `portals.yml` (companies scanned + title filters).

---

## career-ops capabilities & token cost

Which features exist, what each does, and whether it spends model tokens. "Zero
tokens" = pure Node/HTTP or deterministic scripts; "Tokens" = drives an LLM (your
Claude subscription). All are reached via `/career-ops <mode>` in a `./claude-here.sh`
session, or the wrapper scripts noted.

| Capability | Mode / command | Tokens? | What it does |
|---|---|---|---|
| **Scan portals** | `scan` · `./scan-now.sh` | **Zero** | Crawls ATS boards' public APIs, appends new roles to `pipeline.md` |
| **Rank / triage** | `rank-pipeline.mjs` (in `scan-now.sh`) | **Tokens** | Scores each role `rank: X/5 — reason` vs. your profile (small `claude` calls) |
| **Write Obsidian digest** | `bin/write-digest.py` | **Zero** | Deterministic — buckets ranked roles, writes the digest + New Roles Log |
| **Evaluate a role (A–G)** | `oferta` | **Tokens** | Deep evaluation of one JD: fit score, gaps, comp, legitimacy, cover seed → `reports/` |
| **Tailor CV to a JD** | `latex-tex` | **Tokens** | Rewrites `resume.tex` bullets/skills for the JD (formatting preserved) |
| **Generate PDF** | `pdf` | **Tokens** | Builds an ATS-optimized CV PDF → `output/` |
| **Cover letter** | `cover` | **Tokens** | Tailored cover letter from the role's report → `output/` |
| **Referral + outreach** | `contacto` | **Tokens** | Finds hiring manager/recruiter, drafts a LinkedIn message |
| **Full per-role draft** | `./draft-role.sh <url>` | **Tokens** | Chains oferta→latex-tex→pdf→cover→contacto; **stops before submit** |
| **Live application help** | `apply` | **Tokens** | Reads a form, drafts answers; also logs a submitted application |
| **Compare offers** | `ofertas` | **Tokens** | Ranks multiple offers against each other |
| **Application tracker** | `tracker` · `./cops-jobhunt tracker.mjs` | **Zero** | Shows application statuses from `data/applications.md` |
| **Follow-up cadence** | `followup` | **Tokens** | Flags stale applications, drafts nudge messages |
| **Rejection patterns** | `patterns` | **Tokens** | Analyzes rejections to sharpen targeting |
| **Skill-gap / upskill** | `upskill` | **Tokens** | Aggregates skill gaps across your evaluated reports |
| **Company deep research** | `deep` | **Tokens** | Deep-research prompt about a company |
| **Interview prep** | `interview-prep` · `interview/plan` · `interview/practice` · `interview/debrief` | **Tokens** | Company-specific prep, practice Q&A, debriefs |
| **Discover new boards** | `discover` | **Zero** | Resolves a company list to scannable ATS boards, appends to `portals.yml` |
| **Health check** | `./cops-jobhunt doctor.mjs` | **Zero** | Verifies paths/setup |
| **Force-rank backlog** | `bin/drain-ranking.sh` | **Tokens** | Loops the ranker until every pending role is scored |

Rule of thumb: **finding and organizing roles is free** (scan, digest, tracker,
discover); **anything that reasons about a specific role or writes prose spends
tokens** (rank, oferta, tailoring, cover, outreach, interview prep).

---

## Companies career-ops can reach

career-ops knows **236 companies** + **22 job-board/VC-portfolio sources**. Of the
enabled companies, the scanner handles most for free and flags a handful it can't.
Numbers below are from the scanner's own dry-run (they shift slightly as boards
change). To see the live split any time:
`cd ~/Trials/job-hunt && ./cops-jobhunt scan.mjs --dry-run` (first summary line).

**Latest dry-run:** ~194 companies scanned (zero-token) · 23 skipped (no supported
provider) · 22 flagged for optional Agent/WebSearch handoff · 19 disabled.

### ✅ Scanned automatically (zero-token, ~189 companies via Greenhouse / Ashby / Lever / SmartRecruiters / Workable / etc.)

1Password, Abridge, Ada, Adyen, Airbnb, Airtable, Airwallex, Alan, Aleph Alpha, Algolia, Amplemarket, Amplitude, Anthropic, Anyscale, Arize AI, Asana, AssemblyAI, Atlan, Attio, Baseten, Bayut, Black Forest Labs, Bland AI, Bolt, Boomi, Braze, CRED, Canva, Careem, Causaly, Celonis, Clarity AI, Clay Labs, Clerk, ClickHouse, Cloudflare, Cohere, Coinbase, ComplyAdvantage, Confluent, Contentful, Corti, Coursera, Cradle, Databricks, Datadog, Dataiku, Decagon, DeepL, Deepgram, Deliveroo, Deputy, Diabolocom, Doctolib, Doist, Dropbox, Druva, Duolingo, Elastic, ElevenLabs, Faculty, Faire, Figma, Forto, Freshworks, GetYourGuide, GitLab, Glacis AI, Glean, GoCardless, Grab, Groww, Harvey, HelloFresh, Helsing, Hightouch, Hootsuite, Hotjar, Hugging Face, Hume AI, Immutable, InMobi, Inngest, Innovaccer, Intercom, Isomorphic Labs, Jobber, Klue, Lakera, LangChain, Later, Ledger, Legora, Lindy, LlamaIndex, Lovable, Meesho, Mindtickle, Miro, Mistral AI, MoEngage, Mollie, MongoDB, N26, Navi, Neon, Netlify, Netradyne, Nium, Nortal, Notion, Nutanix, Nuvei, PagerDuty, Palantir, Parloa, Paytm, Pennylane, Perplexity, Personio, PhonePe, Photoroom, PhysicsX, Pigment, Pinecone, PlanetScale, Pleo, PolyAI, Postman, Qonto, Quantexa, Rapido, Razorpay, Resend, Rokt, Rubrik, RunPod, Runway, Safari AI, SafetyCulture, Sanctuary AI, Scandit, Semios, ServiceNow, Shopee, Sierra, Skyflow, Slice, Snowflake, Sorare, Speechmatics, Spotify, Stability AI, Stripe, SumUp, Supabase, Swiggy, Swile, Synthesia, Tabby, Tamara, Templafy, Temporal, Thought Machine, Thunes, Tinybird, Toggl, Trade Republic, Trainline, Travelperk, Unacademy, Vapi, Vercel, Wayve, Wealthsimple, Weaviate, Weights & Biases (CoreWeave), Whatfix, Wise, Wolt, WorkOS, Writer, Xendit, Xero, Zapier, Zepto, Zeta, Zscaler, n8n

Plus **1 zero-token job board** actively scanned (SolidJobs Engineering), with 21
other job-board / VC-portfolio sources known (Atomico, Cherry Ventures, Earlybird,
Founderful, HV Capital, Insight Partners, Point Nine, Speedinvest, b2venture, Glints
& Jobstreet Indonesia, JustJoin.it, NoFluffJobs, joinup.ch, and other SolidJobs
verticals).

### ⚠️ Known but NOT auto-scanned (no supported ATS provider — need the Agent/WebSearch handoff or a `discover` pass)

These are enabled but the scanner can't read them for free — career-ops flags them
for an optional token-spending Agent/WebSearch lookup, or you can add a scannable
board via `discover`:

Aiven, Allianz, Aspire, BMW Group, Bosch, CARIAD (Volkswagen), Cognigy, Dialpad, Factorial, Genesys, Gong, Klarna, Langfuse, LivePerson, Make.com (Celonis), Maxim AI, MessageBird, OpenAI, Retool, Revolut, Salesforce, Shopify, Talkdesk, Tiqets, Twilio, Uber, Vinted, Zendesk, Zep AI

> **Uber** sits here on purpose: it runs its own careers portal (no Greenhouse/
> Ashby/Lever API), so the zero-token `./scan-now.sh` can't fetch it. It's enabled
> with `scan_method: websearch`, so it comes in via the agent handoff — run
> `/career-ops scan` in a `./claude-here.sh` session to pull Uber roles (spends
> tokens; verify liveness as always).

### 🚫 Disabled (in the catalog but turned off — mostly Turkey/MENA/Africa regional, off your target)

Akbank Tech, Andela, Craftgate, Dream Games, Garanti BBVA Technology, Getir, Hepsiburada, Insider, Iyzico (PayU), Jumia, Moniepoint, Papara, Peak Games (Zynga), Sahibinden.com, Trendyol, Turkcell, Yemeksepeti (Delivery Hero), n11.com (Doğuş)

> **Full capability = union of Scanned + Not-auto-scanned + Disabled** (all 236
> known companies). To enable a disabled one: set `enabled: true` on its entry in
> `portals.yml`. To make a not-auto-scanned company scannable: run `/career-ops
> discover {company}` or add its ATS board URL to `portals.yml`.

---

## Session learnings (why things are built this way)

Captured so future-you (or a future agent) doesn't repeat the mistakes:

1. **career-ops has no scheduler of its own.** Its `docs/AUTOMATION.md` explicitly
   says scheduling is left to the OS. So "run scan daily" = cron/launchd/manual,
   not a career-ops feature.

2. **`rank-pipeline.mjs` (and some other scripts) ignore `CAREER_OPS_*` env vars.**
   They resolve `data/pipeline.md` and `cv.md` relative to their own file via
   `import.meta.url`. This silently wrote to `career-ops/data` even with env vars
   set — the reason the `.engine` mirror + `--preserve-symlinks` exists. If you add
   more career-ops scripts to the pipeline, check whether they honor env vars; if
   not, run them from `.engine`.

3. **Node dereferences symlinks for `import.meta.url` by default.** You must pass
   `--preserve-symlinks-main --preserve-symlinks` or the mirror is useless (Node
   resolves back to the real career-ops path). This was the key fix.

4. **Formatting the digest doesn't need an LLM.** The first design used a Hermes
   agent turn to format ranked roles and it failed with "HTTP 200: Overloaded".
   Rewritten as `write-digest.py` — pure parsing of career-ops' `rank: X/5` scores.
   Zero tokens, immune to model outages. Lesson: don't put an LLM where the data
   already has the answer.

5. **macOS has no `timeout` command.** The pipeline uses a portable
   `run_bounded()` bash helper (background + watchdog kill) so a hung `claude` CLI
   or slow portal can't stall the whole run (an earlier run hit the 3600s ceiling
   and failed).

6. **One digest per day beats a split.** An earlier design wrote a thin "new roles
   only" note plus a separate "backlog" note — confusing, and the daily note looked
   empty when new roles weren't ranked yet. Now: one `{date} Job Digest.md` showing
   the full ranked picture with 🆕 flags.

7. **Auto-submitting applications is a trap.** Logins, captchas, screening
   questions — `draft-role.sh` deliberately stops before submit. career-ops' own
   `apply` mode is draft-only too. Keep the human in the loop at submit.

8. **Directory renamed twice** (apple → apply → job-hunt). If you find a stale
   reference anywhere, it's a leftover; the canonical name is **job-hunt**.

---

## Re-enabling automation later (optional)

If you later want unattended daily scans, two options:

**A. Plain macOS launchd (no Hermes)** — career-ops' own recipe. Point a launchd
agent at `~/Trials/job-hunt/scan-now.sh`, daily. Survives sleep, fires missed runs
on wake. See `~/Trials/career-ops/docs/AUTOMATION.md`.

**B. Hermes cron (was here before, removed by choice)** — recreate a `no_agent`
cron job running `~/Trials/job-hunt/bin/scan-rank-digest.sh` (the script still
lives at `~/.hermes/scripts/career-ops-scan.sh` too). Ask the agent: "recreate the
job-hunt daily cron."

For the bigger step — an agent that *reasons* on a schedule (auto-drafts the top
new strong roles overnight, notifies you on Telegram only for ≥4.5 roles, weekly
rejection-pattern synthesis) — that's the part where Hermes actually adds value
over a plain script. Ask when you want it.

---

## Rebuilding the `.engine` mirror (if career-ops files change)

```bash
cd ~/Trials/job-hunt && rm -rf .engine && mkdir -p .engine
CODE=~/Trials/career-ops ; JH=~/Trials/job-hunt
for e in "$CODE"/*; do b=$(basename "$e"); case "$b" in
  data|cv.md|config|portals.yml|resume.tex|documents|reports|output|modes) continue;; esac
  ln -s "$e" ".engine/$b"; done
for p in data cv.md config portals.yml resume.tex documents reports output; do ln -s "$JH/$p" ".engine/$p"; done
mkdir .engine/modes
for m in "$CODE"/modes/*; do b=$(basename "$m"); case "$b" in _profile.md|_custom.md) continue;; esac
  ln -s "$m" ".engine/modes/$b"; done
ln -s "$JH/modes/_profile.md" .engine/modes/_profile.md
ln -s "$JH/modes/_custom.md"  .engine/modes/_custom.md
# Dotfile dirs — REQUIRED for Claude Code to discover the /career-ops skill:
for d in .claude .agents .claude-plugin; do ln -sfn "$CODE/$d" ".engine/$d"; done
```

> The `.claude` / `.agents` / `.claude-plugin` symlinks are what make the
> career-ops **skill** visible to Claude Code from inside `.engine`. Without them,
> `./claude-here.sh` opens Claude but career-ops won't be available. The `*` glob
> skips dotfiles, hence the explicit loop.

---

## Quick reference

| I want to… | Command |
|---|---|
| Scan + rank + update digest | `cd ~/Trials/job-hunt && ./scan-now.sh` |
| Draft a full application for a role | `cd ~/Trials/job-hunt && ./draft-role.sh <url>` |
| Read ranked roles (raw) | open `~/Trials/job-hunt/data/pipeline.md` |
| Read ranked roles (pretty) | Obsidian → Job Search → today's *Job Digest* |
| Use career-ops interactively (Claude Code) | `cd ~/Trials/job-hunt && ./claude-here.sh` — then `/career-ops <mode>` in the session |
| View application tracker | `cd ~/Trials/job-hunt && ./cops-jobhunt tracker.mjs` |
| Health check | `cd ~/Trials/job-hunt && ./cops-jobhunt doctor.mjs` |
