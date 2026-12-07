"""HTTP tests: runs server.py on a throwaway unix socket. Run: python3 -m unittest -v"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import treefix  # noqa: E402
FIXTURES = os.path.join(HERE, "fixtures", "projects")


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=10)
        self.sock_path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(self.sock_path)


def fake_claude(tmp, root):
    """A stand-in for `claude agents --json` and one transcript, so the 会话 page has something to show."""
    tdir = os.path.join(tmp, "transcripts", "-x-demo")
    os.makedirs(tdir, exist_ok=True)
    sid = "11111111-2222-3333-4444-555555555555"
    rows = [{"type": "user", "cwd": os.path.join(root, "demo"), "timestamp": "2026-11-24T01:00:00.000Z"},
            {"customTitle": "demo·f1-metric"},
            {"type": "assistant", "timestamp": "2026-11-24T01:00:05.000Z",
             "message": {"model": "claude-opus-5-5", "usage": {"input_tokens": 10, "cache_read_input_tokens": 40000,
                                                               "cache_creation_input_tokens": 2000, "output_tokens": 300}}}]
    with open(os.path.join(tdir, sid + ".jsonl"), "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
    os.utime(os.path.join(tdir, sid + ".jsonl"))
    bin_ = os.path.join(tmp, "fake-claude")
    live = [{"pid": 1, "cwd": os.path.join(root, "demo"), "kind": "interactive", "startedAt": 1795000000000,
             "sessionId": sid, "name": "demo·f1-metric", "status": "idle"}]
    with open(bin_, "w") as f:
        f.write("#!/bin/sh\necho '%s'\n" % json.dumps(live))
    os.chmod(bin_, 0o755)
    return {"claude_bin": bin_, "transcripts": os.path.join(tmp, "transcripts"), "interval_seconds": 3600}   # claude_bin goes to the top


def write_config(tmp, root, servers=()):
    cfg = os.path.join(tmp, "config.json")
    sess = fake_claude(tmp, root)
    with open(cfg, "w") as f:
        json.dump({"projects_root": root, "servers": list(servers), "state_dir": os.path.join(tmp, "state"),
                   "claude_bin": sess.pop("claude_bin"), "sessions": sess,
                   "console": {"name": "测试控制台", "socket": os.path.join(tmp, "run", "t.sock"), "projects_interval_seconds": 3600}}, f)
    return cfg


class Liveness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        os.environ["RESEARCH_BOARD_CONFIG"] = write_config(cls.tmp, cls.tmp)
        sys.path.insert(0, os.path.join(REPO, "platform"))
        import server
        cls.S = server

    @classmethod
    def tearDownClass(cls):
        del os.environ["RESEARCH_BOARD_CONFIG"]
        shutil.rmtree(cls.tmp)

    def srv(self, procs_by_gpu, status="ok"):
        return {"status": status, "gpus": [{"index": i, "procs": procs} for i, procs in procs_by_gpu.items()]}

    def test_site_js(self):
        cfg = {"console": {"name": "实验室</script><b>"}, "projects_root": "/p", "home_server": "gpu-a100",
               "servers": [{"name": "gpu-h200", "host": "h"}, {"name": "gpu-a100", "host": "a"}]}
        js = self.S.site_js(cfg)
        self.assertNotIn("</script>", js)                                     # nothing in the configuration can close the script
        self.assertTrue(js.startswith("const SITE = ") and js.rstrip().endswith(";"))
        site = json.loads(js[len("const SITE = "):].rstrip().rstrip(";"))
        self.assertEqual((site["name"], site["servers"], site["short"]), ("实验室</script><b>", ["gpu-h200", "gpu-a100"], {"gpu-h200": "h200", "gpu-a100": "a100"}))

    def test_waiting_part_of_the_poll(self):
        """T3.7: records of live sessions only, oldest first; the GPU part reads as before; bad lines are skipped."""
        rec = lambda sid, pid, since: json.dumps({"session": sid, "pid": pid, "since": since, "what": "Read /x", "extra": "dropped"})
        gpu = ("@@@BEGIN\n0, GPU-a, NVIDIA A100, 100, 80000, 5, 30\n@@@\nGPU-a, 4242, 90\n@@@\n 4242 me 60 python train.py\n")
        wait = ("@@@WAIT\n%s\n%s\n%s\nnot json\n{\"session\": 5, \"pid\": 3}\n@@@PIDS  77  4242 99 \n@@@ENDWAIT\n"
                % (rec("new", 99, "2026-11-25T05:00:00Z"), rec("dead", 1234, "2026-11-25T01:00:00Z"), rec("old", 77, "2026-11-25T03:28:06Z")))
        out = "Last login: somewhere\n" + gpu.replace("@@@BEGIN\n", "@@@BEGIN\n" + wait, 1)
        waiting, rest = self.S.parse_waiting(out)
        self.assertEqual([w["session"] for w in waiting], ["old", "new"])
        self.assertEqual(sorted(waiting[0]), sorted(self.S.WAIT_FIELDS))
        self.assertEqual(self.S.parse(rest), self.S.parse(gpu))
        self.assertEqual(self.S.parse(rest)[0]["procs"][0]["pid"], 4242)
        self.assertEqual(self.S.parse_waiting(gpu), ([], gpu))              # a server polled with the old script

    def test_a_gpu_driver_failure_does_not_hide_the_waiting(self):
        """A reachable server whose nvidia-smi fails still reports its waiting sessions; the GPU part is an error."""
        out = ("@@@BEGIN\n@@@WAIT\n%s\n@@@PIDS 77\n@@@ENDWAIT\n@@@GPUERROR NVIDIA-SMI has failed because it couldn't communicate\n"
               % json.dumps({"session": "abcdef12-3456", "pid": 77, "since": "2026-11-25T03:28:06Z"}))
        waiting, rest = self.S.parse_waiting(out)
        self.assertEqual([w["session"] for w in waiting], ["abcdef12-3456"])
        self.assertEqual(self.S.gpu_error(rest), "nvidia-smi 出错：NVIDIA-SMI has failed because it couldn't communicate")
        self.assertIsNone(self.S.gpu_error("@@@BEGIN\n0, GPU-a, A100, 1, 2, 3, 4\n@@@\n@@@\n"))
        fake = tempfile.mkdtemp(dir=self.tmp)        # the remote script itself, with an nvidia-smi that fails
        with open(os.path.join(fake, "nvidia-smi"), "w") as f:
            f.write("#!/bin/sh\necho 'NVIDIA-SMI has failed because it could not talk to the driver'\nexit 9\n")
        os.chmod(os.path.join(fake, "nvidia-smi"), 0o755)
        p = subprocess.run(["bash", "-s"], input=self.S.REMOTE, capture_output=True, text=True, timeout=20,
                           env=dict(os.environ, PATH=fake + ":" + os.environ["PATH"], HOME=fake))
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.S.gpu_error(self.S.parse_waiting(p.stdout)[1]), "nvidia-smi 出错：NVIDIA-SMI has failed because it could not talk to the driver")

    def test_waiting_part_runs_for_real(self):
        """The remote script's waiting part, run here with a made-up home: finds what board waiting writes."""
        home = tempfile.mkdtemp(dir=self.tmp)
        sys.path.insert(0, os.path.join(REPO, "skill", "research-board", "scripts"))
        import boardtool
        wdir = os.path.join(home, boardtool.WAITING_DIR[2:])
        os.makedirs(wdir)
        with open(os.path.join(wdir, "abcdef12-3456.json"), "w") as f:
            json.dump({"session": "abcdef12-3456", "pid": os.getpid(), "since": "2026-11-25T03:28:06Z"}, f)
        part = self.S.REMOTE.split("nvidia-smi", 1)[0]
        p = subprocess.run(["bash", "-s"], input=part, capture_output=True, text=True, env=dict(os.environ, HOME=home), timeout=20)
        self.assertEqual([w["session"] for w in self.S.parse_waiting(p.stdout)[0]], ["abcdef12-3456"])

    def test_cases(self):
        L, me = self.S.liveness, "me"
        run = {"server": "gpu-h200", "gpus": [2, 3], "pid": 999999}
        other = [{"pid": 11, "user": "someone"}]
        self.assertEqual(L(run, self.srv({2: other, 3: []}), me), "absent")
        self.assertEqual(L(run, self.srv({0: [{"pid": 999999, "user": "me"}]}), me), "running")  # pid anywhere
        self.assertEqual(L(run, self.srv({3: [{"pid": 5, "user": "me"}]}), me), "running")  # child on its GPU
        self.assertEqual(L(run, self.srv({0: [{"pid": 5, "user": "me"}]}), me), "absent")  # other GPU
        self.assertEqual(L(run, self.srv({2: []}, status="error"), me), "unreachable")  # server not reachable
        self.assertIsNone(L(run, None, me))                                         # server not polled
        self.assertIsNone(L(dict(run, gpus=[]), self.srv({}), me))                  # no GPUs: can't tell
        self.assertIsNone(L(dict(run, gpus=None, pid=None), self.srv({}), me))
        self.assertEqual(L({"server": "x", "gpus": ["2"], "pid": "999999"},
                           self.srv({2: [{"pid": 999999, "user": "x"}]}), me), "running")  # strings tolerated


class ServerCase(unittest.TestCase):
    """server.py on a throwaway unix socket, serving a copy of the fixtures (plus what prepare adds to the copy)."""
    prepare = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.root = os.path.join(cls.tmp, "projects")
        shutil.copytree(FIXTURES, cls.root, symlinks=True)
        if cls.prepare:
            cls.prepare(cls.root)
        secret = os.path.join(cls.tmp, "secret.png")
        with open(secret, "w") as f:
            f.write("outside")
        r001 = os.path.join(cls.root, "demo", "board", "runs", "r001")
        os.symlink(secret, os.path.join(r001, "leak.png"))
        with open(os.path.join(r001, "big.png"), "wb") as f:
            f.truncate(11 * 1024 * 1024)  # sparse, over the 10 MB limit
        figs = os.path.join(cls.root, "demo", "board", "figures")
        os.symlink("../legacy-site/index.html", os.path.join(figs, "via-link.html"))  # inside board/, but not a figure
        with open(os.path.join(figs, "big.html"), "wb") as f:
            f.write(b"<title>big</title>")
            f.truncate(11 * 1024 * 1024)
        cfg = write_config(cls.tmp, cls.root)
        cls.sock = os.path.join(cls.tmp, "run", "t.sock")
        cls.log = open(os.path.join(cls.tmp, "server.log"), "w")
        cls.proc = subprocess.Popen([sys.executable, os.path.join(REPO, "platform", "server.py")],
                                    env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg), stdout=cls.log, stderr=cls.log)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                if cls.get_json("/api/projects")["scan"]["finished"]:
                    break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("server did not finish its first scan")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(5)
        cls.log.close()
        shutil.rmtree(cls.tmp)

    @classmethod
    def get(cls, path):
        c = UnixHTTP(cls.sock)
        try:
            c.request("GET", path)
            r = c.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            c.close()

    @classmethod
    def post(cls, path, body, headers=None):
        h = {"Host": "localhost:8765", "Content-Type": "application/json", "X-Board-Write": "1",
             "Origin": "http://localhost:8765"}
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        c = UnixHTTP(cls.sock)
        try:
            c.putrequest("POST", path, skip_host=True)
            for k, v in h.items():
                c.putheader(k, v)
            c.putheader("Content-Length", str(len(data)))
            c.endheaders(data)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    @classmethod
    def get_json(cls, path):
        status, _, body = cls.get(path)
        assert status == 200, (path, status)
        return json.loads(body)


class Http(ServerCase):

    def test_projects_list(self):
        d = self.get_json("/api/projects")
        self.assertEqual([p["name"] for p in d["projects"]], ["broken", "demo", "minimal"])
        demo = d["projects"][1]
        self.assertEqual(demo["active_runs"][0]["id"], "r002")
        self.assertIsNone(demo["active_runs"][0]["liveness"])            # gpu-h200 is not polled here
        self.assertEqual(demo["active_runs"][0]["state"], "状态未知")       # no heartbeat, no probe
        self.assertEqual([t["id"] for t in demo["tasks_open"]], ["f1-metric", "report-r1"])
        self.assertEqual([x["id"] for x in demo["decisions_candidate"]], ["broken-dec", "scale-later"])
        self.assertEqual(demo["latest_onepager"][0]["so"], "预热有用，并入主线。")
        self.assertIsNone(d["scan"]["error"])

    def test_project_detail(self):
        d = self.get_json("/api/project/demo")
        runs = {r["id"]: r for r in d["runs"]}
        self.assertIsNone(runs["r002"]["liveness"])
        self.assertEqual(runs["r002"]["state"], "状态未知")
        self.assertIsNone(runs["r001"]["liveness"])  # finished runs are not checked
        self.assertEqual(runs["r001"]["state"], "已结束")
        self.assertEqual(d["decision_states"]["old-plan"], "已替代")
        self.assertEqual(len(d["attempts"]), 7)
        self.assertIn("scan", d)

    def test_unknown_or_invalid_project(self):
        for p in ["/api/project/nope", "/api/project/_shared", "/api/project/.hidden",
                  "/api/project/..%2Fdemo", "/api/project/", "/api/project/noboard"]:
            with self.subTest(p=p):
                self.assertEqual(self.get(p)[0], 404)

    def test_files_ok_and_headers(self):
        status, h, body = self.get("/files/demo/runs/r001/curve.svg")
        self.assertEqual((status, h["Content-Type"]), (200, "image/svg+xml"))
        self.assertIn("sandbox", h["Content-Security-Policy"])
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.get("/files/demo/runs/r001/tiny.png")[1]["Content-Type"], "image/png")
        status, h, body = self.get("/files/demo/plan.md")
        self.assertEqual((status, h["Content-Type"]), (200, "text/plain; charset=utf-8"))
        self.assertIn(b"<script>", body)  # served as inert text
        quoted = "/files/demo/attempts/2026-11-15-focal.md".replace("-", "%2D")
        self.assertEqual(self.get(quoted)[0], 200)  # percent-encoded paths are decoded first
        status, h, body = self.get("/files/demo/figures/lr-warmup.html")      # a figure is a page that may run its own scripts
        self.assertEqual((status, h["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertEqual(h["Content-Security-Policy"], "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                                       "img-src data: blob:; font-src data:; sandbox allow-scripts")
        self.assertNotIn("same-origin", h["Content-Security-Policy"])         # no origin: the console's page, storage and API stay out of reach
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertIn(b"postMessage", body)

    def test_files_rejected(self):
        for p in ["/files/demo/../minimal/board/project.json",
                  "/files/demo/%2e%2e/%2e%2e/minimal/board/project.json",
                  "/files/demo/runs/r001/..%2F..%2F..%2Fminimal%2Fboard%2Fproject.json",
                  "/files/demo/runs/r001/leak.png", "/files/demo/legacy-site/index.html",
                  "/files/demo/attempts/notes.txt", "/files/_shared/project.json",
                  "/files/demo//etc/passwd", "/files/demo/runs/r001/missing.png", "/files/demo",
                  "/files/demo/figures/sub/nested.html", "/files/demo/figures/.draft.html", "/files/demo/figures/readme.txt",
                  "/files/demo/figures/via-link.html", "/files/demo/docs/lr-plan-v1.html"]:
            with self.subTest(p=p):
                self.assertEqual(self.get(p)[0], 404)
        self.assertEqual(self.get("/files/demo/runs/r001/big.png")[0], 413)
        self.assertEqual(self.get("/files/demo/figures/big.html")[0], 413)

    def test_guide_and_entries(self):
        status, h, body = self.get("/guide.md")
        self.assertEqual((status, h["Content-Type"]), (200, "text/plain; charset=utf-8"))
        self.assertIn("rc-start", body.decode())
        self.assertIsInstance(self.get_json("/api/projects")["entries"], list)

    def demo_summary(self):
        return next(p for p in self.get_json("/api/projects")["projects"] if p["name"] == "demo")

    def test_reply_to_todo(self):
        status, body = self.post("/api/answer", {"project": "demo", "id": "t3", "answer": "现在补", "text": "用 h200\x07"})
        self.assertEqual(status, 200, body)
        t3 = next(t for t in self.demo_summary()["todos"] if t["id"] == "t3")
        self.assertEqual((t3["answer"]["answer"], t3["answer"]["text"]), ("现在补", "用 h200"))   # visible at once, control chars dropped
        self.assertEqual(t3["options"], ["现在补", "先不补"])
        with open(os.path.join(self.root, "demo", "board", "answers.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(l) for l in f]
        self.assertEqual(rows[-1]["id"], "t3")
        self.assertEqual(rows[-1]["by"], "console")
        self.post("/api/answer", {"project": "demo", "id": "t3", "answer": "先不补"})          # changing a reply: last row wins
        t3 = next(t for t in self.demo_summary()["todos"] if t["id"] == "t3")
        self.assertEqual(t3["answer"]["answer"], "先不补")

    def test_confirm_attempt(self):
        status, body = self.post("/api/answer", {"project": "demo", "id": "a:2026-11-15-focal", "answer": "失败", "text": ""})
        self.assertEqual(status, 200, body)
        focal = next(a for a in self.demo_summary()["pending"] if a["id"] == "2026-11-15-focal")
        self.assertEqual((focal["answer"]["answer"], focal["proposed"]), ("失败", "失败"))
        self.assertEqual(self.post("/api/answer", {"project": "demo", "id": "a:2026-11-15-focal", "answer": "大成功"})[0], 400)
        self.assertEqual(self.post("/api/answer", {"project": "demo", "id": "a:2026-11-10-lr-sweep", "answer": "成功"})[0], 404)

    def test_adopt_decision(self):
        """Agreed case 8 (part): adopting twice counts once; only 候选 decisions can be answered."""
        for _ in range(2):
            status, body = self.post("/api/answer", {"project": "demo", "id": "d:scale-later", "answer": "采纳", "text": ""})
            self.assertEqual(status, 200, body)
        d = self.get_json("/api/project/demo")
        self.assertEqual(d["decision_states"]["scale-later"], "采纳")
        self.assertEqual(d["answers"]["d:scale-later"]["answer"], "采纳")
        self.assertEqual(self.post("/api/answer", {"project": "demo", "id": "d:scale-later", "answer": "随便"})[0], 400)
        self.assertEqual(self.post("/api/answer", {"project": "demo", "id": "d:warmup-first", "answer": "采纳"})[0], 404)
        self.assertEqual(self.post("/api/answer", {"project": "demo", "id": "d:ghost", "answer": "采纳"})[0], 404)
        self.post("/api/answer", {"project": "demo", "id": "d:scale-later", "answer": "不采纳"})   # changing a reply: last row wins
        self.assertEqual(self.get_json("/api/project/demo")["decision_states"]["scale-later"], "不采纳")

    def test_sessions(self):
        deadline = time.time() + 10
        while time.time() < deadline:
            d = self.get_json("/api/sessions")
            if d["sessions"]:
                break
            time.sleep(0.2)
        s = d["sessions"][0]
        self.assertEqual((s["project"], s["task"], s["live"], s["status"]), ("demo", "f1-metric", True, "idle"))
        self.assertEqual((s["context"], s["calls_7d"] >= 0, s["resumable"]), (42010, True, True))
        self.assertNotIn("message", json.dumps(d))                      # metadata only

    def test_reply_rejected(self):
        ok = {"project": "demo", "id": "t2", "answer": None, "text": "好"}
        cases = [
            ({}, {"X-Board-Write": None}, 403),                       # plain cross-site form posts lack the header
            ({}, {"Host": "evil.example:8765"}, 403),                 # DNS rebinding
            ({}, {"Origin": "http://evil.example"}, 403),             # another site's page
            ({}, {"Sec-Fetch-Site": "cross-site"}, 403),
            ({}, {"Content-Type": "text/plain"}, 403),
            ({"id": "t1"}, {}, 404),                                  # already done
            ({"project": "nope"}, {}, 404),
            ({"project": "../demo"}, {}, 404),
            ({"text": "", "answer": None}, {}, 400),                  # empty
            ({"answer": "随便"}, {}, 400),                            # t2 has no options
            ({"text": "x" * 2001}, {}, 400),
        ]
        for change, headers, code in cases:
            with self.subTest(change=change, headers=headers):
                self.assertEqual(self.post("/api/answer", dict(ok, **change), headers)[0], code)
        self.assertEqual(self.post("/api/answer", b"x" * 20000)[0], 413)
        self.assertEqual(self.post("/api/answer", b"[1]")[0], 400)
        self.assertEqual(self.post("/api/other", ok)[0], 404)
        self.assertEqual(self.post("/api/answer", ok, {"Origin": None})[0], 200)  # no Origin (same-origin GET-like) is fine

    def test_site_js_is_served_from_the_configuration(self):
        c = UnixHTTP(self.sock)
        c.request("GET", "/site.js")
        r = c.getresponse()
        body = r.read().decode()
        self.assertEqual((r.status, r.getheader("Content-Type")), (200, "text/javascript; charset=utf-8"))
        self.assertIn('"name": "测试控制台"', body)

    def test_mark_documents(self):
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "docs/lr-plan-v1.md", "mark": "确认"})[0], 200)
        m = self.get_json("/api/project/demo")["marks"]["docs/lr-plan-v1.md"]
        self.assertEqual(m["mark"], "确认")                                    # shows at once
        self.assertIsInstance(m["mtime"], float)                               # the document's mtime, to spot later edits
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "docs/lr-plan-v1.md", "mark": None})[0], 200)
        self.assertNotIn("docs/lr-plan-v1.md", self.get_json("/api/project/demo")["marks"])   # cleared
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "NOTES.md", "mark": "看过"})[0], 200)
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "plan.md", "mark": "看过"})[0], 200)
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "figures/lr-warmup.html", "mark": "确认"})[0], 200)   # figures too
        self.assertEqual(self.get_json("/api/project/demo")["marks"]["figures/lr-warmup.html"]["mark"], "确认")
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "figures/readme.txt", "mark": "看过"})[0], 404)
        for body, code in [({"file": "docs/nope.md", "mark": "看过"}, 404), ({"file": "../demo/board/project.json", "mark": "看过"}, 404),
                           ({"file": "NOTES.md", "mark": "喜欢"}, 400), ({"project": "nope", "file": "NOTES.md", "mark": "看过"}, 404)]:
            with self.subTest(body=body):
                self.assertEqual(self.post("/api/mark", dict({"project": "demo"}, **body))[0], code)
        self.assertEqual(self.post("/api/mark", {"project": "demo", "file": "NOTES.md", "mark": "看过"},
                                   {"Origin": "http://evil.example"})[0], 403)

    def test_set_a_version_aside(self):
        board = os.path.join(self.root, "demo", "board")
        def unchanged():
            out = []
            for rel in ("project.json", "versions/v1.md", "versions/v2.md", "docs/lr-plan-v1.md"):
                with open(os.path.join(board, rel), "rb") as f:
                    out.append(f.read())
            return out
        before = unchanged()
        d = self.get_json("/api/project/demo")
        self.assertEqual(d["archived_versions"], [])
        self.assertEqual({x["file"]: x["version"] for x in d["docs"] if x["file"] in ("docs/lr-plan-v1.md", "docs/2026-11-20-discussion.md", "NOTES.md")},
                         {"docs/lr-plan-v1.md": "v1", "docs/2026-11-20-discussion.md": "v2", "NOTES.md": None})
        code, got = self.post("/api/mark", {"project": "demo", "version": "v1", "mark": "存档"})
        got = json.loads(got)
        self.assertEqual((code, got["row"]["version"], got["row"]["mark"], got["row"]["by"]), (200, "v1", "存档", "console"))
        self.assertEqual(self.get_json("/api/project/demo")["archived_versions"], ["v1"])   # shows at once
        self.assertEqual(self.get_json("/api/project/demo")["project"]["status"], "进行中")  # the project itself is as it was
        self.assertEqual(self.post("/api/mark", {"project": "demo", "version": "v1", "mark": None})[0], 200)
        self.assertEqual(self.get_json("/api/project/demo")["archived_versions"], [])       # taken back
        code, got = self.post("/api/mark", {"project": "demo", "version": "v2", "mark": "存档"})
        self.assertEqual(code, 409)                                                           # the current version stays
        self.assertIn("当前版本", json.loads(got)["error"])
        self.assertEqual(self.post("/api/mark", {"project": "demo", "version": "v2", "mark": None})[0], 200)   # taking a mark off is always allowed
        for body, code in [({"version": "v9", "mark": "存档"}, 404), ({"version": "v1", "mark": "看过"}, 400), ({"version": 1, "mark": "存档"}, 400),
                           ({"version": "v1", "file": "NOTES.md", "mark": "存档"}, 400), ({"project": "nope", "version": "v1", "mark": "存档"}, 404)]:
            with self.subTest(body=body):
                self.assertEqual(self.post("/api/mark", dict({"project": "demo"}, **body))[0], code)
        self.assertEqual(self.post("/api/mark", {"project": "demo", "version": "v1", "mark": "存档"}, {"Origin": "http://evil.example"})[0], 403)
        with open(os.path.join(board, "marks.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if '"version"' in x]
        self.assertEqual([(r["version"], r["mark"]) for r in rows], [("v1", "存档"), ("v1", None), ("v2", None)])   # only what was accepted
        self.assertEqual(unchanged(), before)                                                # no record is rewritten

    def test_tick_papers(self):
        path = os.path.join(self.root, "demo", "board", "marks.jsonl")
        self.assertEqual(self.post("/api/paper-mark", {"project": "demo", "paper": "radam", "mark": "读过"})[0], 200)
        with open(path, encoding="utf-8") as f:
            row = json.loads(f.read().splitlines()[-1])
        self.assertEqual((row["paper"], row["mark"], row["by"]), ("radam", "读过", "console"))
        d = self.get_json("/api/project/demo")
        self.assertEqual(d["paper_marks"]["radam"]["mark"], "读过")              # shows at once, before the next scan
        self.assertIn("focal-loss", d["paper_marks"])                            # the earlier ticks are still there
        self.assertEqual(d["papers_elsewhere"], {})                              # no other fixture project lists these papers
        self.assertEqual(self.post("/api/paper-mark", {"project": "demo", "paper": "radam", "mark": None})[0], 200)
        self.assertNotIn("radam", self.get_json("/api/project/demo")["paper_marks"])   # cleared
        with open(path, encoding="utf-8") as f:
            before = f.read()
        for body, headers, code in [
                ({"paper": "nope", "mark": "读过"}, {}, 404),
                ({"paper": "old-survey", "mark": "读过"}, {}, 404),                # dropped from the list
                ({"paper": "radam", "mark": "看过"}, {}, 400),                     # a paper is only 读过
                ({"paper": 3, "mark": "读过"}, {}, 400),
                ({"project": "nope", "paper": "radam", "mark": "读过"}, {}, 404),
                ({"paper": "radam", "mark": "读过"}, {"X-Board-Write": None}, 403),
                ({"paper": "radam", "mark": "读过"}, {"Origin": "http://evil.example"}, 403)]:
            with self.subTest(body=body, headers=headers):
                self.assertEqual(self.post("/api/paper-mark", dict({"project": "demo"}, **body), headers)[0], code)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)                                   # nothing written by refused requests

    def test_rename(self):
        self.assertEqual(self.post("/api/name", {"project": "demo", "name": "演示"})[0], 200)
        row = self.demo_summary()
        self.assertEqual((row["title"], row["full_title"]), ("演示", "演示项目"))
        p = self.get_json("/api/project/demo")["project"]
        self.assertEqual((p["title"], p["full_title"]), ("演示", "演示项目"))
        self.assertEqual(self.post("/api/name", {"project": "demo", "name": "x" * 25})[0], 400)
        self.assertEqual(self.post("/api/name", {"project": "nope", "name": "x"})[0], 404)
        self.assertEqual(self.post("/api/name", {"project": "demo", "name": ""})[0], 200)  # back to the original
        self.assertEqual(self.demo_summary()["title"], "演示项目")
        self.assertNotIn("full_title", self.demo_summary())

    def test_gpu_api_unchanged(self):
        d = self.get_json("/api/status")
        self.assertEqual(d["servers"], [])
        self.assertTrue(d["me"])                                     # the GPU page marks this user's cards
        self.assertEqual(self.get("/")[0], 200)


if __name__ == "__main__":
    unittest.main()


class Cards(ServerCase):
    """Claim cards over HTTP: the user confirms in the console, and a card whose review has not passed is
    confirmed only with the user's own words."""

    @staticmethod
    def prepare(root):
        board = treefix.make_tree(root)
        treefix.add_card(board, "thin", question="length", samples=treefix.CARD_SAMPLES[:1])   # fails the samples check
        treefix.add_card(board, "draft", question="length", status="起草")
        for aid, core in (("2026-11-11-core", "core: true\n"), ("2026-11-11-plain", "")):   # the same record, core or not
            treefix.write(os.path.join(board, "attempts", aid + ".md"),
                          "---\nid: %s\ntitle: 下了结论的实验\ntrack: t1\ndate: 2026-11-11\nstatus: 待确认\nproposed: 成功\n%s---\n"
                          "## 一页纸\n- 想回答：有用吗？\n- 怎么做：跑一次。\n- 预期：有用。\n- 结果：准确率高了 2%%。\n- 所以：有用。\n\n"
                          "## 例子\n一条样例。\n\n## 结论和原因\n有用。\n" % (aid, core))

    def answer(self, cid, answer, text="", **more):
        status, body = self.post("/api/answer", dict({"project": "tree", "id": "c:" + cid, "answer": answer, "text": text}, **more))
        return status, json.loads(body)

    def rows(self):
        path = os.path.join(self.root, "tree", "board", "answers.jsonl")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(l) for l in f]

    def test_1_the_project_page_gets_the_tree(self):
        d = self.get_json("/api/project/tree")
        self.assertEqual({k: v["status"] for k, v in d["question_states"].items()}, {"stable": "没开始", "warmup": "待确认", "length": "待确认"})
        self.assertEqual(d["claim_states"], {"warmup-helps": "待确认", "thin": "待确认", "draft": "起草"})
        self.assertTrue(d["claim_reviews"]["warmup-helps"]["pass"])
        self.assertFalse(d["claim_reviews"]["thin"]["pass"])
        demo = self.get_json("/api/project/demo")
        self.assertEqual((demo["question_states"], demo["claim_states"], demo["questions"], demo["claims"]), ({}, {}, [], []))

    def test_2_a_card_that_passes_is_confirmed(self):
        status, out = self.answer("warmup-helps", "确认", override=True)       # nothing to override: not recorded
        self.assertEqual(status, 200, out)
        d = self.get_json("/api/project/tree")
        card = next(c for c in d["claims"] if c["meta"]["id"] == "warmup-helps")
        self.assertEqual(self.rows()[-1], dict(out["row"], digest=card["digest"]))
        self.assertNotIn("override", out["row"])
        self.assertEqual((d["claim_states"]["warmup-helps"], d["question_states"]["warmup"]["status"]), ("确认", "已回答"))
        self.assertEqual(card["meta"]["status"], "待确认")                      # the file is the session's to change

    def test_3_a_card_that_fails_needs_the_users_own_words(self):
        status, out = self.answer("thin", "确认")
        self.assertEqual((status, out["need"], out["failed"]), (409, "override", ["samples"]))
        self.assertIn("样本原文", out["error"])
        self.assertEqual(self.answer("thin", "确认", override=True)[0], 400)   # no words
        self.assertFalse([r for r in self.rows() if r["id"] == "c:thin"])     # nothing written so far
        status, out = self.answer("thin", "确认", "照样确认：样本我在别处看过了", override=True)
        self.assertEqual(status, 200, out)
        row = self.rows()[-1]
        self.assertEqual((row["override"], row["failed"], row["text"]), (True, ["samples"], "照样确认：样本我在别处看过了"))
        got = self.get_json("/api/project/tree")["answers"]["c:thin"]
        self.assertEqual((got["override"], got["failed"]), (True, ["samples"]))

    def test_4_objecting_and_what_cannot_be_answered(self):
        self.assertEqual(self.answer("thin", "有意见")[0], 400)                # says what
        self.assertEqual(self.answer("thin", "有意见", "反例太少")[0], 200)
        d = self.get_json("/api/project/tree")
        self.assertEqual((d["claim_states"]["thin"], d["question_states"]["length"]["status"]), ("有异议", "有异议"))
        thin = next(c for c in d["claims"] if c["meta"]["id"] == "thin")
        self.assertEqual(d["answers"]["c:thin"]["digest"], thin["digest"])     # the objection is to this text
        self.assertEqual(self.answer("thin", None, "嗯")[0], 400)
        self.assertEqual(self.answer("thin", "成功")[0], 400)
        self.assertEqual(self.answer("draft", "确认")[0], 404)                 # a draft is not up for confirmation
        self.assertEqual(self.answer("ghost", "确认")[0], 404)
        self.assertEqual(self.answer("thin", "确认", "x", override="yes")[0], 400)

    def test_5_browsing_a_runs_samples(self):
        got = self.get_json("/api/samples/tree/r2")
        self.assertEqual((got["total"], got["matched"], [r["id"] for r in got["rows"]]), (3, 3, ["s1", "s2", "s3"]))
        self.assertEqual(got["facets"]["gold"], [["a", 2], ["b", 1]])
        got = self.get_json("/api/samples/tree/r2?where=gold%3Aa&offset=1&limit=1")
        self.assertEqual((got["matched"], got["offset"], [r["id"] for r in got["rows"]]), (2, 1, ["s2"]))
        got = self.get_json("/api/samples/tree/r2?where=id%3As3%3Bgold%3Ab")
        self.assertEqual([r["id"] for r in got["rows"]], ["s3"])
        for bad in ("/api/samples/tree/r9", "/api/samples/nope/r2", "/api/samples/tree/..", "/api/samples/tree/r2?offset=x"):
            self.assertEqual(self.get(bad)[0], 404, bad)

    def test_6_looked_at_marks_where_changes_are_counted_from(self):
        d = self.get_json("/api/project/tree")
        self.assertEqual((d["seen_at"], d["changes"]["since"]), (None, None))
        self.assertEqual(sorted(d["changes"]["cards_new"]), ["thin", "warmup-helps"])       # never looked: everything past drafting
        status, body = self.post("/api/mark", {"project": "tree", "seen": "home"})
        self.assertEqual(status, 200, body)
        d = self.get_json("/api/project/tree")
        self.assertEqual(d["seen_at"], json.loads(body)["row"]["at"])
        self.assertEqual((d["changes"]["cards_new"], d["changes"]["runs_done"], d["changes"]["since"]), ([], [], d["seen_at"]))
        self.assertEqual(d["marks"], {})                                                    # not a document mark
        self.assertEqual(self.post("/api/mark", {"project": "tree", "seen": "all"})[0], 400)
        self.assertEqual(self.post("/api/mark", {"project": "nope", "seen": "home"})[0], 404)

    def test_7_a_core_attempt_is_not_called_a_success_past_a_failed_review(self):
        post = lambda aid, answer, text="", **more: self.post("/api/answer", dict({"project": "tree", "id": "a:" + aid, "answer": answer, "text": text}, **more))
        d = self.get_json("/api/project/tree")
        self.assertEqual(sorted(d["attempt_reviews"]), ["2026-11-11-core"])
        self.assertEqual([i["key"] for i in d["attempt_reviews"]["2026-11-11-core"]["items"] if not i["ok"]], ["numbers", "error"])
        status, body = post("2026-11-11-core", "成功")
        self.assertEqual((status, json.loads(body)["failed"]), (409, ["numbers", "error"]))
        self.assertEqual(post("2026-11-11-core", "部分成功", override=True)[0], 400)            # no words
        self.assertEqual(post("2026-11-11-core", "失败")[0], 200)                               # a failure is not held back
        status, body = post("2026-11-11-core", "成功", "照样确认：数字我核对过", override=True)
        self.assertEqual(status, 200, body)
        row = json.loads(body)["row"]
        self.assertEqual((row["override"], row["failed"], "digest" in row), (True, ["numbers", "error"], False))
        self.assertEqual(post("2026-11-11-plain", "成功")[0], 200)                              # not core: as before
        pending = {p["id"]: p for p in next(x for x in self.get_json("/api/projects")["projects"] if x["name"] == "tree")["pending"]}
        self.assertEqual(pending["2026-11-11-core"]["failed"], ["一页纸「结果」里的数字都引用运行记录", "总体图有误差范围"])
        self.assertEqual(pending["2026-11-11-plain"]["failed"], [])
