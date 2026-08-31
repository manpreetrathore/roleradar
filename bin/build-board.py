#!/usr/bin/env python3
"""build-board.py — self-contained HTML board of discovered job postings.

No LLM, no deps. Reads ~/Trials/job-hunt/data/pipeline.md (career-ops rank
annotations `rank: X/5 — reason`) and writes ONE static HTML file with a generic
client-side query language: field:value tokens, numeric/date operators, negation,
comma OR-lists, free text — AND-combined. Filters are reflected into the URL hash
so any custom filter is bookmarkable and survives regeneration. Regenerated every
./scan-now.sh (and manually by ./board.sh).

The page markup lives in bin/board-template.html — this script only parses the
pipeline and substitutes __DATA__ / __META__ into it. Served by board-server.py
the same file also gets a session token and a working Run rail; opened straight
off disk it stays a fully offline, dependency-free viewer with the rail disabled.

Query examples (type in the box):
    loc:india role:backend            india AND backend
    tier:strong -loc:usa              strong, not USA
    score:>=4 age:<=7                 4.0+, posted within 7 days
    loc:india,remote                  india OR remote (comma = OR within a field)
    company:anthropic why:mcp         Anthropic roles whose reason mentions mcp
    "machine learning" score:>3       phrase search, ranked >3

Usage:
    python3 build-board.py [--new "<newline-separated new role lines / urls>"]
"""
import os, re, sys, json, datetime

JOBHUNT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPE = os.path.join(JOBHUNT, "data", "pipeline.md")
OUT = os.path.join(JOBHUNT, "board.html")
RUNS = os.path.join(JOBHUNT, "data", "scan-runs.tsv")
TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board-template.html")

ROW_RE = re.compile(r'^- \[ \] (https?://\S+)\s*\|(.*)$')
RANK_RE = re.compile(r'\|\s*rank:\s*([0-9.]+)/5\s*[—-]\s*(.*)$')

# career-ops escapes square brackets in titles so a role like "[TECH] GenAI Lead"
# cannot forge pipeline.md's `- [ ]` checklist grammar. Correct in the file,
# wrong on screen — undo it for display only, and only for brackets.
UNESCAPE_RE = re.compile(r'\\([\[\]])')


def unescape(text):
    return UNESCAPE_RE.sub(r'\1', text) if text else text


def parse_row(line, new_urls):
    m = ROW_RE.match(line.strip())
    if not m:
        return None
    url, rest = m.group(1), m.group(2)
    score, reason = None, ""
    rm = RANK_RE.search(line)
    if rm:
        score = float(rm.group(1))
        reason = rm.group(2).strip()
        rest = rest[:rm.start() - line.index('|')] if '|' in line else rest
    parts = [p.strip() for p in rest.split('|')]
    company = parts[0] if len(parts) > 0 else ""
    title = parts[1] if len(parts) > 1 else ""
    location = parts[2] if len(parts) > 2 else ""
    posted = ""
    for p in parts:
        pm = re.search(r'posted:\s*([0-9-]+)', p)
        if pm:
            posted = pm.group(1)
    return dict(url=url, company=unescape(company), title=unescape(title),
                location=unescape(location), posted=posted, score=score,
                reason=unescape(reason), is_new=(url in new_urls))


def tier(score):
    if score is None: return "unranked"
    if score >= 4.0: return "strong"
    if score >= 3.0: return "good"
    if score >= 2.0: return "marginal"
    return "skip"


def load_rows(new_urls):
    rows, in_pending = [], False
    if not os.path.exists(PIPE):
        return rows
    with open(PIPE, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## Pending"):
                in_pending = True; continue
            if line.startswith("## ") and in_pending:
                break
            if in_pending and line.startswith("- [ ] http"):
                r = parse_row(line, new_urls)
                if r:
                    rows.append(r)
    return rows


def last_scan_stamp():
    try:
        with open(RUNS, encoding="utf-8") as f:
            last = [l for l in f if l.strip()][-1]
        ts = last.split("\t")[0]
        dt = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def load_template():
    with open(TEMPLATE, encoding="utf-8") as f:
        page = f.read()
    for marker in ("__DATA__", "__META__"):
        if page.count(marker) != 1:
            raise SystemExit(f"{TEMPLATE}: expected exactly one {marker}, found {page.count(marker)}")
    return page


def main():
    new_urls = set()
    if len(sys.argv) > 2 and sys.argv[1] == "--new":
        new_urls = set(re.findall(r'https?://\S+', sys.argv[2]))

    rows = load_rows(new_urls)
    for r in rows:
        r["tier"] = tier(r["score"])
    rows.sort(key=lambda x: (-(x["score"] or 0), not x["is_new"]))

    n_new = sum(1 for r in rows if r["is_new"])
    strong = sum(1 for r in rows if r["tier"] == "strong")
    good = sum(1 for r in rows if r["tier"] == "good")
    meta = dict(stamp=last_scan_stamp(), total=len(rows),
                strong=strong, good=good, new=n_new)

    # Escape '<' in embedded JSON so a stray '</script>' in any reason can't break out.
    data_json = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
    meta_json = json.dumps(meta, ensure_ascii=False).replace("<", "\\u003c")
    page = load_template().replace("__DATA__", data_json).replace("__META__", meta_json)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {OUT} ({len(rows)} roles, {strong} strong / {good} good, {n_new} new)")


if __name__ == "__main__":
    main()
