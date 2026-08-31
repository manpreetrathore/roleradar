#!/usr/bin/env python3
"""board-server.py — local control server for the job-hunt board.

Serves board.html over http://127.0.0.1:PORT and lets the page run an ALLOWLIST
of job-hunt commands, streaming their output back live. Zero dependencies.

    python3 bin/board-server.py [--port 8765] [--no-open]

Why a server at all: board.html opened as a file:// page cannot execute
anything. Served from here, the same page gets a Run rail. Opened as a plain
file it still works — it just renders the rail disabled.

SECURITY — this executes shell scripts on your machine, so:
  * binds 127.0.0.1 only, never 0.0.0.0
  * a session token is minted per start and injected into the served page;
    every /api/* call must present it (header for writes, query for the SSE
    stream, which cannot set headers). A cross-site POST cannot set a custom
    header without a CORS preflight, which we refuse — that is what actually
    stops another tab in your browser from driving this.
  * the Host header must be loopback (blocks DNS-rebinding)
  * NO shell. Popen(argv, shell=False) against a fixed command table. There is
    no arbitrary-command endpoint.
  * parameters are validated: engine scripts against an allowlist, --limit as a
    bounded int, and a draft URL must already exist in data/pipeline.md.

CONCURRENCY — two lanes. Everything that mutates data/pipeline.md (scan, drain,
engine scripts) shares the "pipeline" lane and is strictly one-at-a-time;
draft-role.sh has its own lane, so drafting an application during a scan is
fine. They touch different files.
"""
import os
import sys
import json
import time
import shlex
import signal
import secrets
import threading
import subprocess
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

JOBHUNT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(JOBHUNT, "bin")
DATA = os.path.join(JOBHUNT, "data")
RUNS_DIR = os.path.join(DATA, "runs")
PIPE = os.path.join(DATA, "pipeline.md")
BOARD = os.path.join(JOBHUNT, "board.html")
NEW_STATE = os.path.join(RUNS_DIR, "last-new.json")

TOKEN_PLACEHOLDER = "__BOARD_TOKEN__"
MAX_LOG_LINES = 4000          # per run, kept in memory for replay
MAX_RUN_LOGS = 60             # on disk; older run logs are pruned
# Measured 2026-08-30 against this pipeline: --limit 60 and 120 both complete
# 100% of the ask (1.48 / 1.61 s per role); --limit 200 annotates only 45% of it
# — the degradation drain-ranking.sh:29 warns about. 120 is the largest batch
# that still finishes what it starts.
RANK_CEILING = 120
MAX_AUTO_RANK_ROUNDS = 12     # ≈1440 roles per scan; a bound so a huge scan can't run all night
# Allowlisted engine scripts, each with the arguments it is MEANT to run with.
# scan.mjs matters here: bare, it has no age window and pulls every posting the
# portals list (~2600 roles in one go). scan-now.sh has always passed --since 7,
# so the dropdown must too, or the two "scan" buttons do very different things.
ENGINE_SCRIPTS = {
    "doctor.mjs": [],
    "tracker.mjs": [],
    "scan.mjs": ["--since", "7"],
    "rank-pipeline.mjs": ["--limit", "40"],
    # Portal maintenance — scan.mjs's own "FIX NEEDED" output tells you to run
    # these, so they belong on the board rather than only in a terminal.
    "verify-portals.mjs": [],       # probe ATS slugs; finds boards that 404 silently
    "validate-portals.mjs": [],     # schema-check portals.yml
    "verify-pipeline.mjs": [],      # integrity-check data/pipeline.md
    # Resolves companies that currently need a WebSearch handoff to a real
    # zero-token ATS board. Preview-only without --write, which is NOT passed
    # here — it prints what it would add to portals.yml and writes nothing.
    "discover-ats.mjs": [],
}

# scan.mjs prints its "Scanning N companies…" header (scan.mjs:2465) and then
# nothing at all until the summary (scan.mjs:2765) — the whole crawl is silent,
# there is no --verbose, and portal-health/scan-history are batched to a single
# write at the end, so no progress can be derived from side-effects either.
# Say so up front rather than leave a dead console looking like a hang.
QUIET_NOTE = ("note: scan.mjs prints nothing while it crawls the portals — expect "
              "several minutes of silence, then a summary. The header shows how long "
              "it has been quiet; 'running' there means the process is genuinely alive.")

CHILD_ENV = dict(os.environ)
CHILD_ENV["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + CHILD_ENV.get("PATH", "")

# --- command table -----------------------------------------------------------
# Every runnable thing is here. argv is a list — never a shell string.
COMMANDS = {
    "scan": dict(
        label="./scan-now.sh", lane="pipeline", confirm=True,
        note="Crawl portals, rank new roles, rewrite the digest. Takes ~35 min.",
        quiet_note=QUIET_NOTE,
        argv=[os.path.join(JOBHUNT, "scan-now.sh")]),
    "rebuild": dict(
        label="build-board.py", lane="pipeline", confirm=False,
        note="Regenerate the static board.html from pipeline.md.",
        argv=[sys.executable, os.path.join(BIN, "build-board.py")]),
    "drain": dict(
        label="./bin/drain-ranking.sh", lane="pipeline", confirm=True,
        note="Rank every un-annotated role. Spends Claude tokens; can run long.",
        argv=[os.path.join(BIN, "drain-ranking.sh")]),
    "dashboard": dict(
        label="./dashboard.sh", lane=None, confirm=False, detach=True,
        note="Open the applications TUI in a new Terminal window.",
        argv=["/usr/bin/open", "-a", "Terminal", os.path.join(JOBHUNT, "dashboard.sh")]),
    "engine": dict(
        label="./cops-jobhunt", lane="pipeline", confirm=True, param="script",
        note="Run one career-ops engine script against job-hunt data."),
    "draft": dict(
        label="./draft-role.sh", lane="draft", confirm=True, param="url",
        note="Evaluate a role and draft the application artifacts."),
}


def load_board_module():
    """Import build-board.py for its pipeline parser (hyphenated name)."""
    spec = importlib.util.spec_from_file_location("build_board", os.path.join(BIN, "build-board.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BB = load_board_module()


def pipeline_urls():
    try:
        return {r["url"] for r in BB.load_rows(set())}
    except Exception:
        return set()


def read_new_urls():
    try:
        with open(NEW_STATE, encoding="utf-8") as f:
            return set(json.load(f).get("urls", []))
    except Exception:
        return set()


def write_new_urls(urls):
    os.makedirs(RUNS_DIR, exist_ok=True)
    tmp = NEW_STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"urls": sorted(urls), "at": time.time()}, f)
    os.replace(tmp, NEW_STATE)


def prune_run_logs():
    """Keep only the newest MAX_RUN_LOGS logs — a daily scan would otherwise
    leave one file per run forever."""
    try:
        logs = [os.path.join(RUNS_DIR, f) for f in os.listdir(RUNS_DIR) if f.endswith(".log")]
    except OSError:
        return
    for path in sorted(logs, key=os.path.getmtime, reverse=True)[MAX_RUN_LOGS:]:
        try:
            os.remove(path)
        except OSError:
            pass


def board_payload():
    """Rows + meta straight from pipeline.md — same shape build-board.py emits."""
    rows = BB.load_rows(read_new_urls())
    for r in rows:
        r["tier"] = BB.tier(r["score"])
    rows.sort(key=lambda x: (-(x["score"] or 0), not x["is_new"]))
    meta = dict(stamp=BB.last_scan_stamp(), total=len(rows),
                strong=sum(1 for r in rows if r["tier"] == "strong"),
                good=sum(1 for r in rows if r["tier"] == "good"),
                new=sum(1 for r in rows if r["is_new"]))
    return {"rows": rows, "meta": meta}


# --- runs --------------------------------------------------------------------
class Run:
    """One child process, its buffered output, and everyone watching it."""

    def __init__(self, run_id, cmd_id, label, lane, argv, prelude=()):
        self.id = run_id
        self.cmd = cmd_id
        self.label = label
        self.lane = lane
        self.argv = argv
        self.prelude = list(prelude)
        self.started = time.time()
        self.ended = None
        self.rc = None
        self.cancelled = False
        # Set the moment a cancel is asked for. Popen happens on a worker
        # thread, so a cancel can land before there is a process to signal —
        # _pump checks this as soon as it has one.
        self.cancel_requested = threading.Event()
        self.lines = []
        self.cv = threading.Condition()
        self.proc = None
        self.log_path = os.path.join(RUNS_DIR, f"{time.strftime('%Y%m%d-%H%M%S')}-{cmd_id}.log")

    def append(self, line):
        with self.cv:
            self.lines.append(line)
            if len(self.lines) > MAX_LOG_LINES:
                del self.lines[:len(self.lines) - MAX_LOG_LINES]
            self.cv.notify_all()

    def finish(self, rc):
        with self.cv:
            self.rc = rc
            self.ended = time.time()
            self.cv.notify_all()

    @property
    def active(self):
        return self.ended is None

    def state(self):
        return dict(id=self.id, cmd=self.cmd, label=self.label, lane=self.lane,
                    started=self.started, ended=self.ended, rc=self.rc,
                    cancelled=self.cancelled, active=self.active,
                    argv=" ".join(shlex.quote(a) for a in self.argv))


class Registry:
    def __init__(self):
        self.lock = threading.Lock()
        self.runs = {}          # run_id -> Run
        self.lanes = {}         # lane -> run_id currently holding it
        self.order = []

    def active_in(self, lane):
        with self.lock:
            rid = self.lanes.get(lane)
            run = self.runs.get(rid) if rid else None
            return run if (run and run.active) else None

    def start(self, cmd_id, label, lane, argv, on_done=None, prelude=()):
        with self.lock:
            if lane:
                held = self.runs.get(self.lanes.get(lane))
                if held and held.active:
                    return None, held
            run_id = secrets.token_hex(8)
            run = Run(run_id, cmd_id, label, lane, argv, prelude)
            self.runs[run_id] = run
            self.order.append(run_id)
            if lane:
                self.lanes[lane] = run_id
        threading.Thread(target=self._pump, args=(run, on_done), daemon=True).start()
        return run, None

    def _pump(self, run, on_done):
        os.makedirs(RUNS_DIR, exist_ok=True)
        run.append(f"$ {' '.join(shlex.quote(a) for a in run.argv)}")
        for line in run.prelude:
            run.append(line)
        log = open(run.log_path, "w", encoding="utf-8", buffering=1)
        try:
            run.proc = subprocess.Popen(
                run.argv, cwd=JOBHUNT, env=CHILD_ENV,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, text=True, bufsize=1,
                start_new_session=True)
        except Exception as exc:
            run.append(f"failed to start: {exc}")
            log.write(f"failed to start: {exc}\n")
            log.close()
            run.finish(127)
            return
        if run.cancel_requested.is_set():
            self._terminate(run)   # cancelled during spawn
        for line in run.proc.stdout:
            line = line.rstrip("\n")
            run.append(line)
            log.write(line + "\n")
        rc = run.proc.wait()
        log.close()
        run.append("")
        run.append(f"— exited {rc} after {int(time.time() - run.started)}s —")
        run.finish(rc)
        prune_run_logs()
        if on_done:
            try:
                on_done(run)
            except Exception as exc:
                run.append(f"post-run hook failed: {exc}")

    def cancel(self, run_id):
        run = self.runs.get(run_id)
        if not run or not run.active:
            return False
        if run.cancel_requested.is_set():
            return True                      # already asked; let it land
        run.cancelled = True
        run.append("— cancelling —")
        run.cancel_requested.set()
        if run.proc:
            self._terminate(run)
        # else: still spawning — _pump terminates it as soon as it has a pid
        return True

    def _terminate(self, run):
        """SIGTERM the whole process group, SIGKILL if it hasn't gone in 5s.

        The group matters: scan-now.sh and drain-ranking.sh spawn node and
        claude children, and signalling only the shell would orphan them."""
        try:
            os.killpg(os.getpgid(run.proc.pid), signal.SIGTERM)
        except Exception:
            try:
                run.proc.terminate()
            except Exception:
                return

        def hard_kill():
            time.sleep(5)
            if run.proc.poll() is None:
                try:
                    os.killpg(os.getpgid(run.proc.pid), signal.SIGKILL)
                except Exception:
                    try:
                        run.proc.kill()
                    except Exception:
                        pass
        threading.Thread(target=hard_kill, daemon=True).start()

    def snapshot(self):
        with self.lock:
            recent = [self.runs[r].state() for r in self.order[-12:]]
            lanes = {}
            for lane, rid in self.lanes.items():
                run = self.runs.get(rid)
                lanes[lane] = rid if (run and run.active) else None
        return dict(runs=recent, lanes=lanes)


REG = Registry()
TOKEN = secrets.token_urlsafe(32)


def have_claude():
    for d in CHILD_ENV["PATH"].split(os.pathsep):
        candidate = os.path.join(d, "claude")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return True
    return False


def unranked_among(urls):
    """How many of these URLs still carry no rank annotation."""
    return sum(1 for r in BB.load_rows(set()) if r["url"] in urls and r["score"] is None)


def hoist_to_top(urls):
    """Move these rows to the head of ## Pending.

    rank-pipeline selects un-annotated rows in FILE ORDER from the top
    (selectBatch -> entries.slice(0, n) — there is no URL filter), and a scan
    appends new roles at the BOTTOM. So with any backlog ahead of them, newly
    found roles would never be reached by ranking. Putting them first is what
    makes "rank new postings as they arrive" actually true.

    Reorder only: every line is preserved, and the write is atomic."""
    with open(PIPE, encoding="utf-8") as f:
        lines = f.read().split("\n")
    try:
        head = next(i for i, l in enumerate(lines) if l.startswith("## Pending"))
    except StopIteration:
        return 0
    moved, kept = [], []
    for i, line in enumerate(lines):
        if i > head and line.startswith("- [ ] http") and any(u in line for u in urls):
            moved.append(line)
        else:
            kept.append(line)
    if not moved:
        return 0
    at = next(i for i, l in enumerate(kept) if l.startswith("## Pending")) + 1
    while at < len(kept) and not kept[at].strip():   # keep the blank line after the header
        at += 1
    merged = kept[:at] + moved + kept[at:]
    # This is a REORDER. If the output isn't a permutation of the input, the
    # logic is wrong and writing would destroy the pipeline — refuse instead.
    if sorted(merged) != sorted(lines):
        raise RuntimeError(
            f"hoist_to_top would not preserve pipeline.md "
            f"({len(lines)} lines in, {len(merged)} out) — refusing to write")
    tmp = PIPE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(merged))
    os.replace(tmp, PIPE)
    return len(moved)


def start_rank(limit, on_done=None):
    label = f"./cops-jobhunt rank-pipeline.mjs --limit {limit}"
    return REG.start("engine", label, "pipeline",
                     [os.path.join(JOBHUNT, "cops-jobhunt"),
                      "rank-pipeline.mjs", "--limit", str(limit)],
                     on_done=on_done)


def chain_rank(fresh, rounds_left, last_remaining=None):
    """Rank the new roles, continuing across runs until they are all done.

    rank-pipeline's own ceiling is 200 per invocation (LIMIT_CEILING), so a big
    scan needs several — each round chains the next from its completion hook.
    Stops when nothing is left, when a round makes no progress (out of tokens,
    or rows it cannot parse), or when the round budget runs out."""
    remaining = unranked_among(fresh)
    if remaining <= 0 or rounds_left <= 0:
        return
    if last_remaining is not None and remaining >= last_remaining:
        return                       # no progress — don't spin
    limit = min(remaining, RANK_CEILING)
    run, _ = start_rank(limit, on_done=lambda r: chain_rank(
        fresh, rounds_left - 1, remaining) if not r.cancelled else None)
    if run:
        run.append(f"note: auto-rank — {remaining} new role(s) left to score, "
                   f"{rounds_left - 1} round(s) budgeted after this one.")


def after_pipeline_run(before_urls, auto_rank=False):
    """Record roles this run added, and optionally rank them straight away.

    Best-effort by design: with no `claude` on PATH — or if ranking fails or
    runs out of tokens — the scan's results are already written, so we log the
    reason and stop rather than failing anything."""
    def hook(run):
        if run.rc != 0 and run.cmd not in ("scan", "drain", "engine"):
            return
        after = pipeline_urls()
        fresh = after - before_urls
        if not fresh:
            return
        write_new_urls(fresh)
        if not auto_rank or run.cancelled:
            return
        if not have_claude():
            run.append("note: auto-rank skipped — no `claude` on PATH. "
                       "The new roles are saved and will rank on the next run that can.")
            return
        moved = hoist_to_top(fresh)
        rounds = min(MAX_AUTO_RANK_ROUNDS, -(-len(fresh) // RANK_CEILING))
        run.append(f"note: auto-rank — moved {moved} new role(s) to the top of the "
                   f"pipeline so ranking reaches them first, then scoring all "
                   f"{len(fresh)} across up to {rounds} round(s).")
        chain_rank(fresh, rounds)
    return hook
    return hook


# --- HTTP --------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "jobhunt-board"

    def log_message(self, fmt, *args):
        pass  # the console output is the run log, not an access log

    # -- guards --
    def loopback_host(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost", "[::1]", "::1")

    def origin_ok(self):
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # same-origin GET/EventSource, or a non-browser client
        host = urlparse(origin).hostname
        return host in ("127.0.0.1", "localhost", "::1")

    def token_ok(self, allow_query=False):
        if secrets.compare_digest(self.headers.get("X-Board-Token", ""), TOKEN):
            return True
        if allow_query:
            q = parse_qs(urlparse(self.path).query)
            return secrets.compare_digest((q.get("token") or [""])[0], TOKEN)
        return False

    def deny(self, code, msg):
        body = json.dumps({"error": msg}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # -- routes --
    def do_GET(self):
        if not self.loopback_host():
            return self.deny(403, "non-loopback Host")
        path = urlparse(self.path).path
        if path in ("/", "/board.html"):
            return self.serve_board()
        if path == "/api/state":
            if not self.token_ok():
                return self.deny(403, "bad token")
            # engine_scripts ships the live allowlist so the page can build its
            # dropdown from it. Hardcoding the options in the HTML let a served
            # page offer scripts an older still-running server would reject with
            # "script not allowlisted"; sourcing them here makes that drift
            # impossible — a stale server simply offers its own older list.
            return self.reply(dict(
                REG.snapshot(),
                commands={k: {kk: vv for kk, vv in v.items() if kk != "argv"}
                          for k, v in COMMANDS.items()},
                engine_scripts=[{"script": k, "label": " ".join([k] + v)}
                                for k, v in ENGINE_SCRIPTS.items()]))
        if path == "/api/data":
            if not self.token_ok():
                return self.deny(403, "bad token")
            return self.reply(board_payload())
        if path.startswith("/api/logs/"):
            return self.stream_logs(path.rsplit("/", 1)[-1])
        return self.deny(404, "not found")

    def do_POST(self):
        if not self.loopback_host():
            return self.deny(403, "non-loopback Host")
        if not self.origin_ok():
            return self.deny(403, "cross-origin")
        if not self.token_ok():
            return self.deny(403, "bad token")
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self.deny(400, "bad json")
        if path == "/api/run":
            return self.start_run(payload)
        if path == "/api/cancel":
            ok = REG.cancel(payload.get("run_id", ""))
            return self.reply({"cancelled": ok}, 200 if ok else 404)
        return self.deny(404, "not found")

    def serve_board(self):
        try:
            with open(BOARD, encoding="utf-8") as f:
                page = f.read()
        except FileNotFoundError:
            return self.deny(404, "board.html missing — run build-board.py")
        page = page.replace(TOKEN_PLACEHOLDER, TOKEN)
        body = page.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def start_run(self, payload):
        cmd_id = payload.get("cmd")
        spec = COMMANDS.get(cmd_id)
        if not spec:
            return self.deny(400, "unknown command")

        argv, label = spec.get("argv"), spec["label"]
        if spec.get("param") == "script":
            script = (payload.get("script") or "").strip()
            if script not in ENGINE_SCRIPTS:
                return self.deny(400, "script not allowlisted")
            extras = list(ENGINE_SCRIPTS[script])
            limit = payload.get("limit")
            if limit is not None:
                try:
                    n = int(limit)
                except (TypeError, ValueError):
                    return self.deny(400, "limit must be an integer")
                if not 1 <= n <= 200:
                    return self.deny(400, "limit out of range 1..200")
                if "--limit" in extras:
                    extras[extras.index("--limit") + 1] = str(n)
                else:
                    extras += ["--limit", str(n)]
            argv = [os.path.join(JOBHUNT, "cops-jobhunt"), script] + extras
            label = " ".join(["./cops-jobhunt", script] + extras)
        elif spec.get("param") == "url":
            url = (payload.get("url") or "").strip()
            if url not in pipeline_urls():
                return self.deny(400, "url is not in pipeline.md")
            argv = [os.path.join(JOBHUNT, "draft-role.sh"), "--yes"]
            if payload.get("eval_only"):
                argv.append("--eval-only")
            argv.append(url)
            label = ("evaluate " if payload.get("eval_only") else "draft ") + url

        if spec.get("detach"):
            try:
                subprocess.Popen(argv, cwd=JOBHUNT, env=CHILD_ENV,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as exc:
                return self.deny(500, f"could not launch: {exc}")
            return self.reply({"detached": True, "label": label})

        prelude = []
        quiet = spec.get("quiet_note")
        if cmd_id == "engine" and payload.get("script") == "scan.mjs":
            quiet = QUIET_NOTE
        if quiet:
            prelude.append(quiet)

        # Only a scan can add roles, so only a scan is worth chaining a rank to.
        scans = cmd_id == "scan" or (cmd_id == "engine" and payload.get("script") == "scan.mjs")
        auto_rank = scans and bool(payload.get("auto_rank"))
        if auto_rank:
            prelude.append("note: auto-rank is on — new roles will be ranked when this finishes.")

        before = pipeline_urls() if spec["lane"] == "pipeline" else set()
        hook = (after_pipeline_run(before, auto_rank=auto_rank)
                if spec["lane"] == "pipeline" else None)
        run, busy = REG.start(cmd_id, label, spec["lane"], argv,
                              on_done=hook, prelude=prelude)
        if run is None:
            return self.deny(409, f"{busy.label} is already running in the {busy.lane} lane")
        return self.reply({"run_id": run.id, "label": label})

    def stream_logs(self, run_id):
        if not self.token_ok(allow_query=True):
            return self.deny(403, "bad token")
        run = REG.runs.get(run_id)
        if not run:
            return self.deny(404, "no such run")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        sent = 0
        try:
            while True:
                with run.cv:
                    while sent >= len(run.lines) and run.active:
                        run.cv.wait(timeout=15)
                        if sent >= len(run.lines) and run.active:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                    batch = run.lines[sent:]
                    sent = len(run.lines)
                    done = not run.active
                for line in batch:
                    self.wfile.write(b"event: line\ndata: " + json.dumps(line).encode() + b"\n\n")
                if batch:
                    self.wfile.flush()
                if done and sent >= len(run.lines):
                    self.wfile.write(b"event: done\ndata: " + json.dumps(run.state()).encode() + b"\n\n")
                    self.wfile.flush()
                    return
        except (BrokenPipeError, ConnectionResetError):
            return  # the tab went away; the run keeps going


def main():
    port = 8765
    do_open = True
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
        elif a == "--no-open":
            do_open = False

    os.makedirs(RUNS_DIR, exist_ok=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{port}/"
    print(f"job-hunt board  →  {url}")
    print(f"  data   {PIPE}")
    print(f"  logs   {RUNS_DIR}")
    print("  ctrl-c to stop")
    if do_open:
        subprocess.Popen(["/usr/bin/open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping…")
        for run in REG.runs.values():
            if run.active:
                REG.cancel(run.id)
        httpd.shutdown()


if __name__ == "__main__":
    main()
