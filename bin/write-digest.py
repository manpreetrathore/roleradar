#!/usr/bin/env python3
"""write-digest.py — deterministic Obsidian digest from job-hunt's ranked pipeline.

No LLM. Reads ~/Trials/job-hunt/data/pipeline.md (rows carry `rank: X/5 — reason`
annotations from career-ops' rank-pipeline), buckets ALL ranked roles by score,
flags roles that are new-this-run with 🆕, and writes ONE dated digest per day
(overwritten on re-run) plus updates the dashboard link index. Zero tokens.

Usage:
    python3 write-digest.py [--new "<newline-separated new role lines / urls>"]

The digest always shows the full ranked picture (every ranked pending role), so
it's useful even when today's brand-new roles aren't scored yet. New-this-run
roles are marked 🆕 in the tables and summarized at the top.
"""
import os, re, sys, datetime

JOBHUNT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPE = os.path.join(JOBHUNT, "data", "pipeline.md")
VAULT = os.environ.get("OBSIDIAN_VAULT", "").strip()
DIGESTS = os.path.join(VAULT, "Digests") if VAULT else None
DASH = os.path.join(VAULT, "Job Search Dashboard.md") if VAULT else None
NEWLOG = os.path.join(VAULT, "New Roles Log.md") if VAULT else None

ROW_RE = re.compile(r'^- \[ \] (https?://\S+)\s*\|(.*)$')
RANK_RE = re.compile(r'\|\s*rank:\s*([0-9.]+)/5\s*[—-]\s*(.*)$')

def parse_row(line, new_urls):
    m = ROW_RE.match(line.strip())
    if not m:
        return None
    url = m.group(1)
    rest = m.group(2)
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
    return dict(url=url, company=company, title=title, location=location,
                posted=posted, score=score, reason=reason, is_new=(url in new_urls))

def bucket(score):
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

def esc(s):
    return s.replace("|", "\\|").replace("[", "").replace("]", "")

def table(rows):
    out = ["| Score | New | Company | Role | Location | Posted | Why |",
           "|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda x: (-(x["score"] or 0), not x["is_new"])):
        role = f'[{esc(r["title"]) or "role"}]({r["url"]})'
        new = "🆕" if r["is_new"] else ""
        sc = f'{r["score"]:.1f}' if r["score"] is not None else "—"
        out.append(f'| {sc} | {new} | {esc(r["company"])} | {role} | '
                   f'{esc(r["location"])} | {r["posted"]} | {esc(r["reason"])} |')
    return "\n".join(out)

def append_new_log(new_rows):
    """Append a timestamped run entry to the vault's New Roles Log so you have a
    persistent history of WHEN roles were added, without eyeballing it.

    - Always logs the run (even 0 new) so you can see the last time you scanned.
    - Newest entries on top (prepended under the header)."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if new_rows:
        lines = [f"### {now} — {len(new_rows)} new"]
        for r in new_rows:
            sc = f"{r['score']:.1f}" if r["score"] is not None else "unranked"
            lines.append(f"- ({sc}) {esc(r['company'])} — "
                         f"[{esc(r['title'])}]({r['url']}) — {esc(r['location'])}")
        lines.append("")
    else:
        lines = [f"### {now} — 0 new (scan ran, nothing new since last time)", ""]
    entry = "\n".join(lines) + "\n"

    header = ("# 🆕 New Roles Log\n\n"
              "Every `./scan-now.sh` run appends here — newest first. This is your "
              "running history of when roles were discovered, so you never have to "
              "figure it out manually. Full details for any run are in that day's "
              "[[Job Search Dashboard|digest]].\n\n"
              "Back to [[Job Search Dashboard]]\n\n---\n\n")
    if os.path.exists(NEWLOG):
        with open(NEWLOG, encoding="utf-8") as f:
            old = f.read()
        # Split off existing header (everything up to and including the first ---).
        marker = "\n---\n\n"
        idx = old.find(marker)
        tail = old[idx + len(marker):] if idx != -1 else old
        content = header + entry + tail
    else:
        content = header + entry
    with open(NEWLOG, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"appended New Roles Log ({len(new_rows)} new)")


def last_scan_stamp():
    """Best-effort 'YYYY-MM-DD HH:MM' of the most recent scan from scan-runs.tsv;
    falls back to today's date if the file is missing/unreadable."""
    runs = os.path.join(JOBHUNT, "data", "scan-runs.tsv")
    try:
        with open(runs, encoding="utf-8") as f:
            last = [l for l in f if l.strip()][-1]
        ts = last.split("\t")[0]  # ISO8601 UTC, e.g. 2026-08-29T15:36:40.893Z
        dt = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def hub_stats_block(n, ranked, by, n_new):
    """Compact at-a-glance metrics table injected into the hub between
    <!-- STATS --> markers. Refreshed every scan; no data thrown away —
    it summarizes the same pipeline the digests detail in full."""
    return ("| Metric | Value |\n| --- | --- |\n"
            f"| 🗓 Last scan | {last_scan_stamp()} |\n"
            f"| 📥 Total pending | {n} |\n"
            f"| ✅ Ranked | {ranked} |\n"
            f"| ⭐ Strong (4.0+) | {len(by['strong'])} |\n"
            f"| 👍 Good (3.0–3.9) | {len(by['good'])} |\n"
            f"| 🟡 Marginal (2.0–2.9) | {len(by['marginal'])} |\n"
            f"| 🆕 New this scan | {n_new} |")


def hub_top_table(rows, limit=12):
    """Top Strong/Good roles (score >= 3.0), newest-first within score, injected
    into the hub between <!-- TOP-ROLES --> markers so the command center itself
    shows the ranked picture — no click into a digest required."""
    top = sorted((r for r in rows if (r["score"] or 0) >= 3.0),
                 key=lambda x: (-(x["score"] or 0), not x["is_new"]))[:limit]
    if not top:
        return ("_No Strong/Good (3.0+) roles in the current pipeline yet. "
                "Run `cd ~/Trials/job-hunt && ./scan-now.sh`._")
    out = ["| Score | 🆕 | Company | Role | Location |",
           "| --- | --- | --- | --- | --- |"]
    for r in top:
        role = f'[{esc(r["title"]) or "role"}]({r["url"]})'
        new = "🆕" if r["is_new"] else ""
        out.append(f'| {r["score"]:.1f} | {new} | {esc(r["company"])} | '
                   f'{role} | {esc(r["location"])} |')
    return "\n".join(out)


def replace_block(text, tag, content):
    """Replace the body between <!-- TAG --> / <!-- /TAG --> markers, leaving the
    markers in place. Returns text unchanged if the markers aren't present, so an
    older hub note (without a given block) is never corrupted."""
    pat = re.compile(rf'(<!-- {tag} -->\n)(.*?)(\n<!-- /{tag} -->)', re.S)
    m = pat.search(text)
    if m:
        return text[:m.start()] + m.group(1) + content + m.group(3) + text[m.end():]
    return text


def main():
    if not VAULT:
        print("write-digest: OBSIDIAN_VAULT not set (see career-ops.env) — skipping digest.")
        return

    new_urls = set()
    if len(sys.argv) > 2 and sys.argv[1] == "--new":
        new_urls = set(re.findall(r'https?://\S+', sys.argv[2]))

    rows = load_rows(new_urls)
    by = {"strong": [], "good": [], "marginal": [], "skip": [], "unranked": []}
    for r in rows:
        by[bucket(r["score"])].append(r)
    n = len(rows)
    n_new = sum(1 for r in rows if r["is_new"])
    ranked = n - len(by["unranked"])

    today = datetime.datetime.now().strftime("%Y-%m-%d")
    os.makedirs(DIGESTS, exist_ok=True)
    path = os.path.join(DIGESTS, f"{today} Job Digest.md")

    fm = ["---", "type: job-digest", "subtype: daily",
          f"date: {today}", "tags: [job-search, digest]",
          f"total: {n}", f"ranked: {ranked}", f"new_today: {n_new}",
          f"strong: {len(by['strong'])}", f"good: {len(by['good'])}",
          "---", ""]
    body = [f"# {today} — Job Digest", "",
            f"**{n_new} new today** · {n} total pending · {ranked} ranked "
            f"({len(by['strong'])} strong, {len(by['good'])} good, "
            f"{len(by['marginal'])} marginal, {len(by['skip'])} skip) · "
            f"{len(by['unranked'])} not yet ranked.", "",
            "_🆕 = added in the latest scan. Full ranked picture below — "
            "career-ops scores each role `rank: X/5`._", ""]
    if by["strong"]:
        body += ["## ⭐ Strong (4.0+)", "", table(by["strong"]), ""]
    if by["good"]:
        body += ["## Good (3.0–3.9)", "", table(by["good"]), ""]
    if by["marginal"]:
        body += [f"## Marginal (2.0–2.9) — {len(by['marginal'])} roles", "",
                 "<details><summary>show</summary>", "", table(by["marginal"]),
                 "", "</details>", ""]
    if by["skip"]:
        body += [f"## Skip (<2.0) — {len(by['skip'])} roles", "",
                 "<details><summary>show</summary>", "", table(by["skip"]),
                 "", "</details>", ""]
    if by["unranked"]:
        u = by["unranked"]
        newu = [r for r in u if r["is_new"]]
        body += [f"## Not yet ranked — {len(u)} roles ({len(newu)} new today)", ""]
        # Show new-today unranked in full (you care about these); others as count.
        show = newu if newu else u[:8]
        body += [f"- {'🆕 ' if r['is_new'] else ''}{esc(r['company'])} — "
                 f"[{esc(r['title'])}]({r['url']}) — {esc(r['location'])}" for r in show]
        if not newu and len(u) > 8:
            body += [f"- …and {len(u)-8} more."]
        body += ["", "_Ranking drains ≤~30/run from the top of the queue. "
                 "Run `cd ~/Trials/job-hunt && ./scan-now.sh` a few times to rank the rest._", ""]
    body += ["## Next actions", "",
             "For Strong/Good roles, draft the whole application (stops before submit):",
             "```bash", "cd ~/Trials/job-hunt && ./draft-role.sh <job-url>", "```",
             "Artifacts land in `~/Trials/job-hunt/reports/` and `~/Trials/job-hunt/output/`. "
             "Prioritize the highest-scored India-based roles (no visa friction).", "",
             "Back to [[Job Search Dashboard]]", ""]

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(fm + body))
    print(f"wrote {path} ({n} total, {ranked} ranked, {n_new} new, "
          f"{len(by['strong'])} strong / {len(by['good'])} good)")

    # Persistent run history of new roles (always logs, even 0 new).
    new_rows = [r for r in rows if r["is_new"]]
    append_new_log(new_rows)

    if os.path.exists(DASH):
        with open(DASH, encoding="utf-8") as f:
            dash = f.read()
        # Inject the live at-a-glance blocks (no-ops if the markers are absent).
        dash = replace_block(dash, "STATS", hub_stats_block(n, ranked, by, n_new))
        dash = replace_block(dash, "TOP-ROLES", hub_top_table(rows))
        link = (f"- [[{today} Job Digest]] — {n_new} new · "
                f"{len(by['strong'])} strong / {len(by['good'])} good "
                f"({ranked}/{n} ranked)")
        m = re.search(r'(<!-- DIGEST-LINKS -->\n)(.*?)(\n<!-- /DIGEST-LINKS -->)', dash, re.S)
        if m:
            existing = [l for l in m.group(2).splitlines()
                        if l.strip() and f"[[{today} Job Digest]]" not in l
                        and "none yet" not in l.lower()]
            newblock = m.group(1) + "\n".join([link] + existing) + m.group(3)
            dash = dash[:m.start()] + newblock + dash[m.end():]
            dash = re.sub(r'(?m)^updated:.*$', f'updated: {today}', dash)
            with open(DASH, "w", encoding="utf-8") as f:
                f.write(dash)
            print("updated dashboard index")

if __name__ == "__main__":
    main()
