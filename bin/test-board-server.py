#!/usr/bin/env python3
"""test-board-server.py — stdlib tests for the board's local control server.

    python3 bin/test-board-server.py

Spins a real server on an ephemeral port and exercises the parts that matter:
the auth guards (a page that can run shell scripts must not be drivable by
another tab), the parameter allowlists, the two-lane concurrency rule, and the
SSE log stream. No network, no deps, no writes to pipeline.md.
"""
import os
import sys
import shutil
import tempfile
import json
import time
import unittest
import threading
import importlib.util
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

BIN = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BS = load("board_server", os.path.join(BIN, "board-server.py"))

QUICK = [sys.executable, "-c", "print('hello board')"]
SLOW = [sys.executable, "-c", "import time,sys;print('working',flush=True);time.sleep(30)"]


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Test-only commands: real argv lists, no shell, nothing that touches data.
        BS.COMMANDS["_quick"] = dict(label="quick", lane="pipeline", confirm=False, argv=QUICK)
        BS.COMMANDS["_slow"] = dict(label="slow", lane="pipeline", confirm=False, argv=SLOW)
        BS.COMMANDS["_draftlane"] = dict(label="draftish", lane="draft", confirm=False, argv=SLOW)
        # Keep test run logs out of the real data/runs/.
        cls.tmp_runs = tempfile.mkdtemp(prefix="board-test-runs-")
        BS.RUNS_DIR = cls.tmp_runs
        BS.NEW_STATE = os.path.join(cls.tmp_runs, "last-new.json")
        # Redirect the pipeline at a throwaway COPY. after_pipeline_run() writes
        # (it reorders rows), and a test calling it with before_urls=set() makes
        # every real row "new" — which is how a mutation-test run once emptied
        # the live pipeline.md. Nothing here may reach the real file.
        cls.real_pipe = BS.PIPE
        cls.tmp_pipe = os.path.join(cls.tmp_runs, "pipeline.md")
        shutil.copyfile(BS.PIPE, cls.tmp_pipe)
        cls.real_pipe_bytes = os.path.getsize(cls.real_pipe)
        BS.PIPE = cls.tmp_pipe
        BS.BB.PIPE = cls.tmp_pipe
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), BS.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.drain()
        cls.httpd.shutdown()
        # Fail loudly if anything wrote to the real pipeline despite the redirect.
        size = os.path.getsize(cls.real_pipe)
        BS.PIPE = BS.BB.PIPE = cls.real_pipe
        shutil.rmtree(cls.tmp_runs, ignore_errors=True)
        # Guard against the failure mode that actually happened: a test writing
        # through to the real pipeline and truncating it. Compare on SHRINKAGE,
        # not equality — a ranking run in another terminal legitimately grows
        # this file while the suite runs, and that must not fail the tests.
        assert size >= cls.real_pipe_bytes, (
            f"the test suite TRUNCATED the real {cls.real_pipe} "
            f"({cls.real_pipe_bytes} -> {size} bytes)")

    @staticmethod
    def drain(timeout=15):
        """Cancel every live run and WAIT for it to release its lane.

        Cancelling is asynchronous — the lane stays held until the pump thread
        drains stdout and reaps the child — so without this the next test sees
        a spurious 409."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            stuck = [r for r in BS.REG.runs.values() if r.active]
            if not stuck:
                return True
            for run in stuck:
                BS.REG.cancel(run.id)
            time.sleep(0.05)
        return False

    def tearDown(self):
        self.assertTrue(self.drain(), "a run outlived its test and still holds a lane")

    # -- helpers --
    def call(self, path, body=None, token=BS.TOKEN, origin=None, host=None, method=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method or ("POST" if data else "GET"))
        if token is not None:
            req.add_header("X-Board-Token", token)
        req.add_header("Content-Type", "application/json")
        if origin:
            req.add_header("Origin", origin)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, json.loads(res.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def run_to_completion_argv(self, payload):
        """Start a real run only to inspect the argv it built, then cancel."""
        code, body = self.call("/api/run", payload)
        self.assertEqual(code, 200, body)
        run = BS.REG.runs[body["run_id"]]
        BS.REG.cancel(run.id)
        return run

    def run_to_completion(self, cmd, timeout=20):
        code, body = self.call("/api/run", {"cmd": cmd})
        self.assertEqual(code, 200, body)
        run = BS.REG.runs[body["run_id"]]
        deadline = time.time() + timeout
        while run.active and time.time() < deadline:
            time.sleep(0.05)
        return run

    # -- auth guards --
    def test_missing_token_rejected(self):
        code, body = self.call("/api/state", token=None)
        self.assertEqual(code, 403)
        self.assertEqual(body["error"], "bad token")

    def test_wrong_token_rejected(self):
        code, _ = self.call("/api/state", token="not-the-token")
        self.assertEqual(code, 403)

    def test_cross_origin_post_rejected(self):
        code, body = self.call("/api/run", {"cmd": "_quick"}, origin="https://evil.example")
        self.assertEqual(code, 403)
        self.assertEqual(body["error"], "cross-origin")

    def test_non_loopback_host_rejected(self):
        code, body = self.call("/api/state", host="jobs.example.com")
        self.assertEqual(code, 403)
        self.assertEqual(body["error"], "non-loopback Host")

    def test_same_origin_post_allowed(self):
        code, _ = self.call("/api/run", {"cmd": "_quick"}, origin=self.base)
        self.assertEqual(code, 200)

    def test_sse_requires_token(self):
        run = self.run_to_completion("_quick")
        req = urllib.request.Request(f"{self.base}/api/logs/{run.id}?token=wrong")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 403)

    # -- parameter allowlists --
    def test_unknown_command_rejected(self):
        code, body = self.call("/api/run", {"cmd": "rm-rf"})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "unknown command")

    def test_engine_script_must_be_allowlisted(self):
        code, body = self.call("/api/run", {"cmd": "engine", "script": "../../evil.mjs"})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "script not allowlisted")

    def test_engine_limit_must_be_int_in_range(self):
        code, body = self.call("/api/run", {"cmd": "engine", "script": "doctor.mjs", "limit": "1; rm -rf /"})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "limit must be an integer")
        code, body = self.call("/api/run", {"cmd": "engine", "script": "doctor.mjs", "limit": 9999})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "limit out of range 1..200")

    def test_engine_scripts_carry_their_intended_args(self):
        """Bare scan.mjs has no age window and pulls every posting the portals
        list; scan-now.sh has always used --since 7. The dropdown must match, or
        the two scan entry points quietly do different things."""
        run = self.run_to_completion_argv({"cmd": "engine", "script": "scan.mjs"})
        self.assertIn("--since", run.argv)
        self.assertEqual(run.argv[run.argv.index("--since") + 1], "7")

    def test_engine_limit_overrides_the_default(self):
        run = self.run_to_completion_argv(
            {"cmd": "engine", "script": "rank-pipeline.mjs", "limit": 12})
        self.assertEqual(run.argv.count("--limit"), 1, run.argv)
        self.assertEqual(run.argv[run.argv.index("--limit") + 1], "12")

    def test_draft_url_must_exist_in_pipeline(self):
        code, body = self.call("/api/run", {"cmd": "draft", "url": "https://evil.example/job/1"})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "url is not in pipeline.md")

    # -- concurrency --
    def test_pipeline_lane_is_exclusive(self):
        code, body = self.call("/api/run", {"cmd": "_slow"})
        self.assertEqual(code, 200, body)
        code, body = self.call("/api/run", {"cmd": "_quick"})
        self.assertEqual(code, 409)
        self.assertIn("pipeline lane", body["error"])

    def test_draft_lane_runs_alongside_pipeline(self):
        code, a = self.call("/api/run", {"cmd": "_slow"})
        self.assertEqual(code, 200, a)
        code, b = self.call("/api/run", {"cmd": "_draftlane"})
        self.assertEqual(code, 200, b)

    def test_cancel_stops_a_run(self):
        code, body = self.call("/api/run", {"cmd": "_slow"})
        self.assertEqual(code, 200, body)
        run = BS.REG.runs[body["run_id"]]
        code, _ = self.call("/api/cancel", {"run_id": run.id})
        self.assertEqual(code, 200)
        deadline = time.time() + 15
        while run.active and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(run.active, "cancelled run should have exited")
        self.assertTrue(run.cancelled)

    def test_cancel_before_spawn_still_stops_it(self):
        """Cancelling in the gap between /api/run returning and Popen landing.

        The child is spawned on a worker thread, so a fast Cancel click can
        arrive while run.proc is still None. Before the fix that cancel was
        silently dropped and the command ran to completion anyway. The spawn is
        gated here so the window is deterministic, not a race we hope to hit."""
        gate = threading.Event()
        real_popen = BS.subprocess.Popen

        def gated_popen(*a, **kw):
            gate.wait(10)
            return real_popen(*a, **kw)

        BS.subprocess.Popen = gated_popen
        try:
            code, body = self.call("/api/run", {"cmd": "_slow"})
            self.assertEqual(code, 200, body)
            run = BS.REG.runs[body["run_id"]]
            self.assertIsNone(run.proc, "spawn gate did not hold")

            self.assertTrue(BS.REG.cancel(run.id), "cancel refused pre-spawn")
            self.assertTrue(run.cancel_requested.is_set())
            gate.set()                                  # let the spawn proceed
        finally:
            BS.subprocess.Popen = real_popen

        deadline = time.time() + 15
        while run.active and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(run.active, "a cancel issued before spawn was dropped")
        self.assertTrue(run.cancelled)
        self.assertNotEqual(run.rc, 0, "cancelled run should not report success")

    # -- auto-rank chaining --
    def _fake_finished_run(self):
        run = BS.Run("t"+str(int(time.time()*1000)), "scan", "scan", "pipeline", ["/bin/true"])
        run.finish(0)
        return run

    def test_auto_rank_chains_a_ranking_run(self):
        """A scan that adds roles should queue ranking for them, not leave them
        sitting unranked until someone remembers to drain."""
        started = {}
        real_start = BS.REG.start
        def spy(cmd_id, label, lane, argv, **kw):
            started["argv"] = argv
            return None, type("B", (), {"label": "stub", "lane": lane})()
        BS.REG.start = spy
        try:
            hook = BS.after_pipeline_run(set(), auto_rank=True)
            hook(self._fake_finished_run())
        finally:
            BS.REG.start = real_start
        self.assertIn("rank-pipeline.mjs", started.get("argv", []))
        self.assertIn("--limit", started.get("argv", []))

    def test_auto_rank_off_chains_nothing(self):
        called = {"n": 0}
        real_start = BS.REG.start
        BS.REG.start = lambda *a, **k: (called.update(n=called["n"]+1), (None, None))[1]
        try:
            BS.after_pipeline_run(set(), auto_rank=False)(self._fake_finished_run())
        finally:
            BS.REG.start = real_start
        self.assertEqual(called["n"], 0)

    def test_auto_rank_degrades_when_claude_is_missing(self):
        """No claude on PATH (or out of tokens) must not fail the scan — the
        roles are already saved; ranking is best-effort."""
        called = {"n": 0}
        real_start, real_have = BS.REG.start, BS.have_claude
        BS.have_claude = lambda: False
        BS.REG.start = lambda *a, **k: (called.update(n=called["n"]+1), (None, None))[1]
        run = self._fake_finished_run()
        try:
            BS.after_pipeline_run(set(), auto_rank=True)(run)
        finally:
            BS.REG.start, BS.have_claude = real_start, real_have
        self.assertEqual(called["n"], 0, "should not chain a run it cannot execute")
        self.assertTrue(any("auto-rank skipped" in l for l in run.lines),
                        f"expected an explanatory note, got {run.lines}")

    # -- pipeline reordering (auto-rank depends on it, and it rewrites real data) --
    def _pipeline_fixture(self):
        body = "\n".join([
            "# Pipeline — Pending URLs", "",
            "Paste job URLs below.", "",
            "## Pending", "",
            "- [ ] https://x.test/old1 | OldCo | Role A | NY | rank: 4.0/5 — fine",
            "- [ ] https://x.test/old2 | OldCo | Role B | NY",
            "- [ ] https://x.test/new1 | NewCo | Role C | SF",
            "- [ ] https://x.test/old3 | OldCo | Role D | NY",
            "- [ ] https://x.test/new2 | NewCo | Role E | SF",
            "", "## Done", "- [x] https://x.test/done | Whatever", "",
        ])
        path = os.path.join(self.tmp_runs, "pipe.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        return path

    def test_hoist_moves_new_roles_above_the_backlog(self):
        """rank-pipeline takes rows in file order from the top and scans append
        at the bottom, so without this the newly-found roles are never reached."""
        path = self._pipeline_fixture()
        real = BS.PIPE
        BS.PIPE = path
        try:
            moved = BS.hoist_to_top({"https://x.test/new1", "https://x.test/new2"})
        finally:
            BS.PIPE = real
        out = open(path, encoding="utf-8").read().split("\n")
        rows = [l for l in out if l.startswith("- [ ] ")]
        self.assertEqual(moved, 2)
        self.assertIn("new1", rows[0])
        self.assertIn("new2", rows[1])
        self.assertEqual([r.split("|")[0].strip() for r in rows][2:],
                         ["- [ ] https://x.test/old1", "- [ ] https://x.test/old2",
                          "- [ ] https://x.test/old3"],
                         "the backlog must keep its relative order")

    def test_hoist_loses_no_lines_and_keeps_other_sections(self):
        path = self._pipeline_fixture()
        before = open(path, encoding="utf-8").read().split("\n")
        real = BS.PIPE
        BS.PIPE = path
        try:
            BS.hoist_to_top({"https://x.test/new1", "https://x.test/new2"})
        finally:
            BS.PIPE = real
        after = open(path, encoding="utf-8").read().split("\n")
        self.assertEqual(sorted(before), sorted(after), "reorder only — no line may be lost or added")
        self.assertEqual(after.index("## Pending"), before.index("## Pending"))
        self.assertIn("- [x] https://x.test/done | Whatever", after)

    def test_hoist_is_a_noop_when_nothing_matches(self):
        path = self._pipeline_fixture()
        before = open(path, encoding="utf-8").read()
        real = BS.PIPE
        BS.PIPE = path
        try:
            moved = BS.hoist_to_top({"https://x.test/nothere"})
        finally:
            BS.PIPE = real
        self.assertEqual(moved, 0)
        self.assertEqual(before, open(path, encoding="utf-8").read())

    def test_auto_rank_uses_the_full_ceiling_not_a_small_batch(self):
        seen = {}
        real_start = BS.REG.start
        BS.REG.start = lambda c, l, ln, argv, **k: (seen.update(argv=argv), (None, None))[1]
        real_unranked = BS.unranked_among
        BS.unranked_among = lambda urls: 500
        try:
            BS.chain_rank({"u"}, rounds_left=3)
        finally:
            BS.REG.start, BS.unranked_among = real_start, real_unranked
        self.assertEqual(seen["argv"][seen["argv"].index("--limit") + 1], str(BS.RANK_CEILING))

    def test_chain_rank_stops_when_a_round_makes_no_progress(self):
        """Out of tokens, or rows it cannot parse — either way, don't spin."""
        calls = {"n": 0}
        real_start = BS.REG.start
        BS.REG.start = lambda *a, **k: (calls.update(n=calls["n"] + 1), (None, None))[1]
        real_unranked = BS.unranked_among
        BS.unranked_among = lambda urls: 50
        try:
            BS.chain_rank({"u"}, rounds_left=5, last_remaining=50)
        finally:
            BS.REG.start, BS.unranked_among = real_start, real_unranked
        self.assertEqual(calls["n"], 0)

    # -- streaming --
    def test_sse_streams_output_then_done(self):
        code, body = self.call("/api/run", {"cmd": "_quick"})
        self.assertEqual(code, 200, body)
        req = urllib.request.Request(
            f"{self.base}/api/logs/{body['run_id']}?token={BS.TOKEN}")
        lines, saw_done = [], False
        with urllib.request.urlopen(req, timeout=20) as res:
            for raw in res:
                text = raw.decode().rstrip("\n")
                if text.startswith("data: "):
                    lines.append(json.loads(text[6:]))
                if text == "event: done":
                    saw_done = True
                if saw_done and text.startswith("data: "):
                    break
        self.assertTrue(saw_done, "stream should end with a done event")
        self.assertTrue(any("hello board" in str(l) for l in lines),
                        f"expected command output in stream, got {lines}")

    def test_run_writes_a_log_file(self):
        run = self.run_to_completion("_quick")
        self.assertTrue(os.path.exists(run.log_path))
        with open(run.log_path, encoding="utf-8") as f:
            self.assertIn("hello board", f.read())

    # -- board payload --
    def test_data_endpoint_shape(self):
        code, body = self.call("/api/data")
        self.assertEqual(code, 200)
        self.assertIn("rows", body)
        self.assertIn("meta", body)
        for key in ("stamp", "total", "strong", "good", "new"):
            self.assertIn(key, body["meta"])
        if body["rows"]:
            for key in ("url", "company", "title", "score", "tier", "is_new"):
                self.assertIn(key, body["rows"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
