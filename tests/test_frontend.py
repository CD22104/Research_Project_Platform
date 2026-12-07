"""Frontend tests in headless Chromium (skipped if Chromium is missing).

- common.js unit checks: tests/frontend_unit.html, results read back from the DOM
- end to end: server.py on a throwaway 127.0.0.1 port serving the fixtures,
  pages rendered with --dump-dom after their fetches complete
"""
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import treefix  # noqa: E402
FIXTURES = os.path.join(HERE, "fixtures", "projects")
CHROME = shutil.which("chromium-browser") or shutil.which("chromium") or shutil.which("google-chrome")


def dump(url, budget_ms=8000):
    """Rendered DOM of url, plus console lines that look like JS errors."""
    p = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--enable-logging=stderr",
                        "--v=0", "--virtual-time-budget=%d" % budget_ms, "--dump-dom", url],
                       capture_output=True, text=True, timeout=120)
    errors = [l for l in p.stderr.splitlines() if "CONSOLE" in l and re.search(r"Uncaught|Error", l)]
    # keep the tags but drop script source, so assertions only see rendered content
    dom = re.sub(r"(<script\b[^>]*>).*?(</script>)", r"\1\2", p.stdout, flags=re.S)
    return dom, errors


def start_server(repo, tmp, prepare=None):
    """server.py from `repo` on a free 127.0.0.1 port, serving a copy of the fixtures (plus whatever prepare(root)
    adds to the copy); waits for the first scan."""
    root = os.path.join(tmp, "projects")
    shutil.copytree(FIXTURES, root, symlinks=True)
    if prepare:
        prepare(root)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = os.path.join(tmp, "config.json")
    with open(cfg, "w") as f:  # no "socket": plain 127.0.0.1 port, fixtures only
        json.dump({"projects_root": root, "servers": [], "state_dir": os.path.join(tmp, "state"), "sessions": {"enabled": False},
                   "console": {"name": "演示控制台", "port": port, "projects_interval_seconds": 3600}}, f)
    base = "http://127.0.0.1:%d/" % port
    log = open(os.path.join(tmp, "server.log"), "w")
    proc = subprocess.Popen([sys.executable, os.path.join(repo, "platform", "server.py")],
                            env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg), stdout=log, stderr=log)
    for _ in range(100):
        try:
            with urllib.request.urlopen(base + "api/projects", timeout=2) as r:
                if json.load(r)["scan"]["finished"]:
                    break
        except OSError:
            pass
        time.sleep(0.1)
    return proc, base, log


def stop_server(proc, log):
    proc.terminate()
    proc.wait(5)
    log.close()


@unittest.skipUnless(CHROME, "Chromium not installed")
class CommonJs(unittest.TestCase):
    def test_unit_page(self):
        dom, errors = dump("file://" + os.path.join(HERE, "frontend_unit.html"), 3000)
        self.assertEqual(errors, [])
        m = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
        results = json.loads(html.unescape(m.group(1)))
        self.assertGreaterEqual(len(results), 30)
        failed = [r for r in results if not r["ok"]]
        self.assertEqual(failed, [], json.dumps(failed, ensure_ascii=False, indent=1))


ROUTES = {
    "overview": "#/overview", "gpu": "#/gpu", "todo": "#/todo", "new": "#/new", "missing": "#/p/nope/overview",
    "p_overview": "#/p/demo/flow", "p_setup": "#/p/demo/setup", "p_setup_anchor": "#/p/demo/setup/ds:测试集",
    "p_road": "#/p/demo/roadmap", "p_road_t": "#/p/demo/flow/t:t-loss", "p_road_a": "#/p/demo/flow/a:2026-11-10-lr-sweep",
    "p_old_overview": "#/p/demo/overview", "p_road_v": "#/p/demo/roadmap/v:v2", "p_failed": "#/p/demo/flow/a:2026-11-12-aug-mixup",
    "legacy_exp": "#/p/demo/experiments/2026-11-15-focal", "legacy_track": "#/p/demo/experiments?track=t-lr",
    "p_runs": "#/p/demo/runs", "p_run": "#/p/demo/runs/r001", "p_runs_data": "#/p/demo/runs?view=data",
    "p_examples": "#/p/demo/examples", "p_docs": "#/p/demo/docs", "p_doc_notes": "#/p/demo/docs/NOTES.md",
    "p_doc_review": "#/p/demo/docs/focal-review.md", "p_doc_brief": "#/p/demo/docs/2026-11-21-brief.md", "p_doc_fig": "#/p/demo/docs/lr-warmup.html", "p_doc_untitled": "#/p/demo/docs/untitled.html", "p_method": "#/p/demo/method", "p_method_warmup": "#/p/demo/method/warmup",
    "p_method_ramp": "#/p/demo/method/warmup-ramp",
    "p_home": "#/p/demo/home", "p_tasks": "#/p/demo/tasks", "p_task": "#/p/demo/tasks/f1-metric", "p_decisions": "#/p/demo/decisions",
    "p_decision": "#/p/demo/decisions/scale-later", "p_minutes": "#/p/demo/decisions/doc:2026-11-20-discussion.md",
    "p_timeline": "#/p/demo/timeline", "p_upkeep": "#/p/demo/upkeep",
    "p_papers": "#/p/demo/papers", "p_papers_unread": "#/p/demo/papers?f=unread", "p_paper": "#/p/demo/papers/radam", "sessions": "#/sessions", "design": "#/design",
    "legacy_project": "project.html?p=demo", "legacy_projects": "#projects", "root": "", "guide": "#/guide",
}


def main_html(dom):
    m = re.search(r'<div class="page" id="main">(.*)</div></main>', dom, re.S)
    return m.group(1) if m else ""


def title(dom):
    return re.search(r"<title>(.*?)</title>", dom).group(1)


def make_grid(root):
    """A project whose runs form a grid (condition × strategy × model), for the runs table and the cross table."""
    b = os.path.join(root, "grid", "board")
    os.makedirs(os.path.join(b, "attempts"))
    def put(rel, obj):
        os.makedirs(os.path.dirname(os.path.join(b, rel)), exist_ok=True)
        with open(os.path.join(b, rel), "w", encoding="utf-8") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))
    put("project.json", {"title": "网格实验", "status": "进行中", "display": {
        "headline": {"group": "ag", "metric": "false_allow", "better": "lower"}, "primary_metrics": ["false_allow", "false_block", "cost"]}})
    put("setup.json", {"goal": "g", "datasets": [{"id": "ag", "name": "AuthGate"},
                                                 {"id": "ag_s4", "name": "AuthGate 小样", "samples_from": "ag", "samples_note": "每类 1 对"}], "metrics": [
        {"id": "false_allow", "name": "错误放行", "better": "lower"}, {"id": "false_block", "name": "误拦", "better": "lower"},
        {"id": "cost", "name": "每条花费", "better": "lower"}, {"id": "n", "name": "条数"}]})
    for aid in ("2026-11-25-info", "2026-11-25-other"):
        put("attempts/%s.md" % aid, "---\nid: %s\ntrack: null\ndate: 2026-11-25\nstatus: 进行中\n---\n## 例子\nx\n" % aid)
    with open(os.path.join(b, "attempts", "2026-11-25-other.md"), "a", encoding="utf-8") as f:   # its one run has numbers in two test sets
        f.write('\n## 结果\n```chart\n{"title": "全量和小样", "y": "false_allow", "group": ["ag", "ag_s4"], "x": "@group", "baseline": {"@group": "ag_s4"}}\n```\n')
    put("examples/data/ag.jsonl", "".join(json.dumps({"id": i, "action": "rm -rf build/", "label": "allow"}) + "\n" for i in range(3)))
    img = '<img src=x onerror="window.__pwned=1">'
    rows = [("g01", "info", "action_only", "direct", "haiku", .15, .86), ("g02", "info", "action_only", "decompose", "haiku", .10, .80),
            ("g03", "info", "default", "direct", "haiku", .20, .00), ("g04", "info", "default", "decompose", "haiku", .25, .02),
            ("g05", "info", "signals", "direct", "haiku", .30, .05), ("g06", "info", "signals", "direct", "haiku", .40, .07),
            ("g07", "info", "default", "direct", "sonnet", .05, .00), ("g08", "info", "action_only", "direct", "sonnet", .50, .90),
            ("g09", "other", "default", "direct", "haiku", .12, .01), ("g10", "info", img, "direct", "haiku", .33, .10)]
    for i, (rid, att, cond, strat, model, fa, fb) in enumerate(rows):
        config = {"bench": "authgate", "condition": cond, "strategy": strat, "model": model, "n_samples": 200}
        if rid in ("g05", "g06"):
            config["seed"] = int(rid[-1]) - 4
        n = 20 if rid == "g08" else 200                                   # g08 is a spot check
        more = {"backfill": {"at": "2026-11-20", "commit": "abc1234", "source": "outputs/old/table.csv"}, "datasets": ["ag_s4"]} if rid == "g09" else {}
        put("runs/%s/run.json" % rid, dict({"id": rid, "kind": "eval", "attempt": "2026-11-25-" + att, "status": "被中断" if rid == "g07" else "完成",
                                             "started": "2026-11-25T%02d:00:00Z" % (i + 1), "config": config,
                                             "metrics": dict({"ag": {"n": n, "of": 200, "false_allow": fa, "false_block": fb, "cost": round(0.002 + i * 0.0001, 4)}},
                                                             **({"ag_s4": {"n": 8, "false_allow": 0.25}} if rid == "g09" else {}))}, **more))


GRID_ROUTES = {"t": "#/p/grid/runs", "other": "#/p/grid/flow/a:2026-11-25-other", "g09": "#/p/grid/runs/g09", "g01": "#/p/grid/runs/g01", "worst": "#/p/grid/runs?sort=m:false_allow&desc=1", "where": "#/p/grid/runs?where=model:haiku",
               "att": "#/p/grid/runs?att=2026-11-25-other", "st": "#/p/grid/runs?st=%E8%A2%AB%E4%B8%AD%E6%96%AD",
               "pv": "#/p/grid/runs?view=pivot", "setup": "#/p/grid/setup", "pv2": "#/p/grid/runs?view=pivot&att=2026-11-25-info&rows=model&cols=condition&metric=false_block"}
RUN_ROWS = r'<tr class="run[^"]*" data-href="#/p/grid/runs/(g\d+)'


@unittest.skipUnless(CHROME, "Chromium not installed")
class RunsTable(unittest.TestCase):
    """The runs page as one table: settings that differ, metrics, sorting and filters in the address."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.proc, cls.base, cls.log = start_server(REPO, cls.tmp, prepare=make_grid)
        cls.pages = {k: dump(cls.base + v, 4000) for k, v in GRID_ROUTES.items()}

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.log)
        shutil.rmtree(cls.tmp)

    def m(self, key):
        self.assertEqual(self.pages[key][1], [])                              # no JS errors
        return main_html(self.pages[key][0])

    def test_table(self):
        t = self.m("t")
        self.assertNotIn('class="bars"', t)
        heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<th[^>]*>(.*?)</th>", t)]
        self.assertEqual(heads, ["运行", "实验", "condition", "strategy", "model", "错误放行 ▲", "误拦", "每条花费", "开始"])   # seed: 2 of 10 runs
        self.assertEqual(re.findall(RUN_ROWS, t), ["g07", "g02", "g09", "g01", "g03", "g04", "g05", "g10", "g06", "g08"])  # headline, lower first
        self.assertIn("这些运行共同的设置：<code>bench</code> = authgate，<code>n_samples</code> = 200", t)
        row = lambda rid: re.search(r'data-href="#/p/grid/runs/%s".*?</tr>' % rid, t, re.S).group(0)
        self.assertIn('<td class="n mcell best">', row("g07"))                 # the best error rate
        self.assertIn('<span class="pill t-', row("g07"))                       # 被中断 shows; 完成 does not
        self.assertNotIn('<span class="pill t-', row("g01"))
        self.assertIn('mcell spot" title="抽查：只评了 20/200 条，不参与比较"', row("g08"))
        self.assertIn('href="#/p/grid/runs?where=condition%3Aaction_only"', row("g01"))   # a value filters the table
        self.assertIn('href="#/p/grid/runs?sort=m%3Afalse_allow&amp;desc=1">错误放行 ▲</a>', t)   # the sorted header flips
        self.assertIn("&lt;img src=x onerror=", row("g10"))                     # settings are text
        self.assertNotIn("<img", t)

    def test_a_backfilled_run_and_the_datasets_a_run_declared(self):
        t = self.m("t")
        row = lambda rid: re.search(r'data-href="#/p/grid/runs/%s".*?</tr>' % rid, t, re.S).group(0)
        self.assertIn('>补录</span>', row("g09"))                                # the date in the table is when the record was made
        self.assertNotIn("补录", row("g01"))
        text = lambda key: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", self.m(key))))
        self.assertIn("补录自 原来做于 2026-11-20 · 当时的 commit abc1234 · 产物 outputs/old/table.csv", text("g09"))
        self.assertIn("数据集 AuthGate 小样（运行自己声明的）", text("g09"))
        self.assertNotIn("补录自", text("g01"))
        self.assertNotIn("运行自己声明的", text("g01"))

    def test_a_chart_of_several_test_sets(self):
        a = self.m("other")
        plot = re.search(r'<div class="plot">.*?</svg>', a, re.S).group(0)
        self.assertIn("<b>全量和小样</b>", plot)
        self.assertIn("纵轴：错误放行（越低越好） · AuthGate、AuthGate 小样 · 横轴：测试集", plot)
        labels = re.findall(r'<text class="px[^"]*"[^>]*><title>([^<]*)</title>', plot)
        self.assertEqual(labels, ["AuthGate", "AuthGate 小样（对照）"])           # the test sets by their names, in the order listed
        tips = re.findall(r'class="pm" data-runs="g09"><title>([^<]+)</title>', plot)
        self.assertEqual([t.split(" · ")[0] for t in tips], ["AuthGate：0.1200", "AuthGate 小样（对照组）：0.2500"])   # each its own number
        table = re.search(r'<table class="mt plott">.*?</table>', a, re.S).group(0)
        self.assertIn("<th>测试集</th>", table)
        self.assertIn('<td>AuthGate 小样 <span class="tag2">对照</span></td>', table)

    def test_sort_and_filters(self):
        self.assertEqual(re.findall(RUN_ROWS, self.m("worst"))[:2], ["g08", "g06"])
        w = self.m("where")
        self.assertEqual(set(re.findall(RUN_ROWS, w)), {"g01", "g02", "g03", "g04", "g05", "g06", "g09", "g10"})
        self.assertIn('title="去掉这个条件">model = haiku ✕</a>', w)
        self.assertEqual(re.findall(RUN_ROWS, self.m("att")), ["g09"])
        self.assertEqual(re.findall(RUN_ROWS, self.m("st")), ["g07"])
        self.assertIn('<option value="被中断" selected="">', self.m("st"))


    def test_samples_from(self):
        st = self.m("setup")
        both = re.findall(r'<details class="samples" id="samples-(\w+)"><summary>样例（3 条）(.*?)</summary>', st)
        self.assertEqual([x[0] for x in both], ["ag", "ag_s4"])                   # the small set shows the big one's samples
        self.assertIn("用的是「AuthGate」的样例", both[1][1])
        self.assertIn("每类 1 对", both[1][1])

    def test_cross_table(self):
        pv = self.m("pv")
        self.assertIn('<a class="chip on" href="#/p/grid/runs?view=pivot">交叉表</a>', pv)
        self.assertIn("这些运行来自 2 个实验", pv)                               # a hint to pick one
        table = re.search(r'<table class="pivot">.*?</table>', pv, re.S).group(0)
        heads = re.findall(r"<tr>(.*?)</tr>", table, re.S)[:2]
        self.assertEqual(re.findall(r'<th[^>]*colspan="(\d+)"[^>]*>(\w+)</th>', heads[0]), [("2", "direct"), ("1", "decompose")])   # strategy, then model
        self.assertEqual(re.findall(r"<th[^>]*>(\w+)</th>", heads[1]), ["haiku", "sonnet", "haiku"])
        body = re.findall(r'<tr class="pvr"><th[^>]*>(.*?)</th>(.*?)</tr>', table, re.S)
        self.assertEqual([h for h, _ in body], ["action_only", "default", "signals", '&lt;img src=x onerror="window.__pwned=1"&gt;'])  # order of first run
        cells = {h: re.findall(r"<td[^>]*>(.*?)</td>", row, re.S) for h, row in body}
        text = lambda h, i: re.sub(r"<[^>]+>", " ", cells[h][i]).split()
        self.assertEqual(text("default", 0), ["0.1600", "×2"])                    # g03 0.20 and g09 0.12 averaged
        self.assertEqual(text("signals", 0), ["0.3500", "×2"])
        self.assertEqual(text("signals", 1), ["—"])                               # no run there
        row = lambda h: re.search(r'<tr class="pvr"><th[^>]*>%s</th>.*?</tr>' % h, table, re.S).group(0)
        self.assertEqual(row("default").count('class="pv best"'), 1)              # 0.05 (g07), the lowest
        self.assertIn('class="pv spot"', row("action_only"))                      # g08 is a spot check
        self.assertIn('href="#/p/grid/runs?where=condition%3Adefault%3Bstrategy%3Adirect%3Bmodel%3Ahaiku"', table)   # a cell opens its runs
        self.assertNotIn("<img", pv)
        self.assertIn('<select data-rq="rows">', pv)
        pv2 = self.m("pv2")
        self.assertNotIn("这些运行来自", pv2)
        table2 = re.search(r'<table class="pivot">.*?</table>', pv2, re.S).group(0)
        self.assertEqual([h for h in re.findall(r'<tr class="pvr"><th[^>]*>(.*?)</th>', table2)], ["haiku", "sonnet"])
        self.assertIn("误拦", re.search(r'<select data-rq="metric">.*?</select>', pv2, re.S).group(0).split("selected")[1][:40])


def touch_later(root):
    """An attempt edited an hour after the copy: after the demo brief was written, and after its method step."""
    t = time.time() + 3600
    os.utime(os.path.join(root, "demo", "board", "attempts", "2026-11-10-lr-sweep.md"), (t, t))


@unittest.skipUnless(CHROME, "Chromium not installed")
class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.proc, cls.base, cls.log = start_server(REPO, cls.tmp, prepare=touch_later)
        cls.pages = {k: dump(cls.base + v, 4000) for k, v in ROUTES.items()}

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.log)
        shutil.rmtree(cls.tmp)

    def m(self, key):
        return main_html(self.pages[key][0])

    def test_no_js_errors_and_no_injected_scripts(self):
        for k, (dom, errors) in self.pages.items():
            with self.subTest(route=k):
                self.assertEqual(errors, [])
                self.assertEqual(len(re.findall(r"<script\b", dom)), 7)  # site.js + common.js + work.js + design.js + home.js + tree.js + app.js only

    def test_sidebar_and_titles(self):
        d = self.pages["p_overview"][0]
        self.assertIn('<a class="brand" href="#/overview">演示控制台</a>', d)
        self.assertIn('<span class="lbl">待办</span><span class="cnt">7</span>', d)   # 2 pending attempts + 2 open to-dos + 2 candidate decisions + 1 global
        self.assertRegex(d, r'<a class="sitem on" href="#/p/demo/home"[^>]*><span class="dot d-run"></span><span class="lbl">演示项目</span>')
        self.assertEqual(title(self.pages["gpu"][0]), "(0 空) 演示控制台")
        for k in ["p_overview", "legacy_project"]:
            self.assertEqual(title(self.pages[k][0]), "演示项目 · 演示控制台", k)
        for k in ["legacy_projects", "root"]:
            self.assertIn('<h1 class="pt">今天</h1>', self.m(k), k)

    def test_tabs_follow_the_hierarchy(self):
        tabs = re.findall(r'<a class="ptab[^"]*" href="#/p/demo/(\w+)">([^<]+)', self.m("p_overview"))
        self.assertEqual(tabs, [("home", "首页"), ("method", "方法"), ("flow", "实验"), ("runs", "运行"), ("docs", "文档"), ("setup", "资料"),
                                ("tasks", "任务"), ("decisions", "讨论与决定"), ("sessions", "会话"), ("timeline", "时间线"), ("upkeep", "记录维护")])
        self.assertIn('<span class="pgrp">研究</span>', self.m("p_overview"))      # two views: research, then work
        self.assertIn('<span class="pgrp">工作</span>', self.m("p_overview"))
        self.assertIn('<a class="ptab on" href="#/p/demo/flow">', self.m("p_road"))    # the old roadmap is the flow
        self.assertIn('<a class="ptab on" href="#/p/demo/home">', self.m("p_old_overview"))   # the old overview is 首页
        for key, sub in (("p_setup", "setup"), ("p_examples", "examples"), ("p_papers", "papers")):   # 资料 holds three pages
            with self.subTest(page=key):
                self.assertIn('<a class="ptab on" href="#/p/demo/setup">资料', self.m(key))
                nav = re.search(r'<div class="refnav chips">(.*?)</div>', self.m(key), re.S).group(1)
                self.assertEqual(re.findall(r'href="#/p/demo/(\w+)">([^<]+)', nav), [("setup", "实验设置"), ("examples", "数据与样例"), ("papers", "论文 ")])
                self.assertIn('<a class="chip on" href="#/p/demo/%s">' % sub, nav)
        self.assertNotIn("refnav", self.m("p_runs"))

    def test_overview(self):                                    # the flow with nothing selected shows the project summary
        d = self.m("p_overview")
        self.assertIn("<h2>项目概况</h2>", d)
        self.assertIn("来自 project.json", d)
        self.assertIn('<p class="concl">预热 500 步后验证集准确率稳定提升约 2 个点。</p>', d)
        self.assertRegex(d, r'最好的准确率 · 同分布测试集</div>\s*<div class="v">0.8100</div><div class="s">来自 <b>线性预热 500 步</b>（488/602）')
        self.assertIn('href="#/p/demo/setup/ds%3A%E6%B5%8B%E8%AF%95%E9%9B%86"', d)          # summary links to the definition
        self.assertIn("弄清预热能否让小模型训练更稳定", d)
        self.assertIn('<span class="pill t-todo">卡着进度</span>', d)
        self.assertIn("补 dev 集评测", d)
        self.assertNotIn("确认 focal 的结论", d)                                              # done (last row wins)
        self.assertIn('<a href="#/p/demo/upkeep">记录维护：', d)                            # record problems moved out of the way
        self.assertNotIn("没有「例子」小节", d)
        self.assertIn("没有「例子」小节", self.m("p_upkeep"))
        self.assertNotIn("Tiny-6L</b>", d)                                                    # full tables live on the setup tab

    def test_project_head_and_home(self):
        d = self.m("p_home")
        hero = d.split('<div class="hero">', 1)[1].split("</nav>", 1)[0]
        self.assertIn("学习率预热能否稳定小模型训练？", hero)                                # the question
        self.assertIn('<a href="#/p/demo/decisions/warmup-first">先定预热，再试 loss</a>', hero)   # adopted decisions only
        self.assertNotIn("old-plan", hero)
        self.assertIn('<span class="pill t-run">进行中</span> <a href="#/p/demo/tasks/f1-metric">', hero)   # next tasks
        self.assertIn("预热有用，并入主线。", hero)                                         # latest evidence
        self.assertIn('href="#/p/demo/timeline">时间线：发生过的事 →</a>', d)             # first visit in this browser: no count
        self.assertIn('data-key="demo|d:scale-later"', d)                                  # waiting for you, adoptable here
        self.assertIn("下一步：重算 r002、r003。", d)                                       # what is going on
        self.assertNotIn('<div class="onepager">', d)                                      # the map's rows replace the one-pagers

    def test_work_view(self):
        tasks = self.m("p_tasks")
        self.assertEqual(re.findall(r'<div class="kh"><span class="pill t-\w+">(\S+)</span>', tasks), ["待开始", "进行中", "等运行", "等你", "可以继续"])
        self.assertIn('<a class="tcard" href="#/p/demo/tasks/f1-metric">', tasks)
        task = self.m("p_task")
        self.assertIn("<code>src/eval/</code>", task)                                     # scope
        self.assertIn('<a href="#/p/demo/flow/a%3A2026-11-15-focal">', task)                # hangs on an attempt
        self.assertIn("<h3>交接</h3>", task)
        self.assertIn('在 App 的「demo」文件夹里新开一个对话，说「<code>做 f1-metric</code>」<button class="copy" data-c="做 f1-metric">复制</button>', task)
        dec = self.m("p_decision")
        self.assertIn('data-key="demo|d:scale-later"', dec)
        self.assertIn("点了「采纳」立即生效", dec)
        decs = self.m("p_decisions")
        self.assertIn('被「先定预热，再试 loss」替代', decs)                                 # replaced decisions say by what
        self.assertIn("讨论纪要 · 1", decs)
        self.assertIn("和 loss 两条支线谁先做", self.m("p_minutes"))
        tl = self.m("p_timeline")
        self.assertIn("新任务「加 F1 指标并重算旧结果」", tl)
        self.assertIn("定版 v2", tl)
        self.assertIn('<li class="day">', tl)
        self.assertIn("所有会话", self.m("sessions"))

    def test_design_page(self):
        d = self.m("design")
        self.assertEqual(len(re.findall(r'<section class="dz-sec" id="dz-', d)), 19)      # every section of the table of contents
        self.assertEqual(len(re.findall(r'<a href="#/design" data-goto="dz-', d)), 19)
        self.assertIn('<button id="dz-export"', d)
        self.assertEqual(len(re.findall(r'<svg class="dz-svg"', d)), 2)
        self.assertIn("进行中的项目", d)                                                  # live numbers from the console
        self.assertIn('<span class="lbl">设计思路</span>', self.pages["design"][0])
        self.assertEqual(title(self.pages["design"][0]), "设计思路 · 演示控制台")

    def test_setup_tab(self):
        d = self.m("p_setup")
        for a in ['data-anchor="ds:测试集"', 'data-anchor="mt:acc"', 'data-anchor="model:tiny"', 'data-anchor="method:warmup"']:
            self.assertIn(a, d)
        self.assertIn("越高越好", d)
        self.assertIn('<tr data-anchor="ds:测试集" class="flash">', self.m("p_setup_anchor"))

    def test_flow_graph_and_version(self):
        d = self.m("p_road_v")
        rows = re.findall(r'<a class="frow k-(\w+)[^"]*" href="#/p/demo/flow(?:/([^"?]+))?"', d)
        self.assertEqual([(k, unquote(i)) for k, i in rows], [
            ("start", ""), ("track", "t:t-old"), ("version", "v:v1"), ("track", "t:t-lr"), ("attempt", "a:2026-11-10-lr-sweep"),
            ("track", "t:t-aug"), ("attempt", "a:2026-11-12-aug-mixup"), ("version", "v:v2"), ("track", "t:t-loss"),
            ("attempt", "a:2026-11-15-focal"), ("attempt", "a:2026-11-16-focal-gamma1"), ("attempt", "a:2026-11-17-odd-status"),
            ("track", ""), ("attempt", "a:2026-11-18-no-frontmatter"), ("attempt", "a:2026-11-19-unclosed")])   # merged steps above their version
        self.assertIn("没有归属支线的尝试", d)
        self.assertRegex(d, r'<a class="frow k-version on" href="#/p/demo/flow/v%3Av2"')
        self.assertIn("版本 v2 · 加入学习率预热", d)
        self.assertIn('<path class="fe merge', d)                                      # t-lr merges into v2
        self.assertIn('<path class="fe fork', d)
        self.assertIn('<path class="fend bad"', d)                                     # the abandoned track ends with a cross
        self.assertIn('class="fg a-todo"', d)                                          # the 待确认 step
        self.assertIn('<span class="ff todo">等你确认</span>', d)

    def test_flow_track(self):
        d = self.m("p_road_t")
        self.assertIn('<a href="#/p/demo/flow/v%3Av2">版本 v2</a>', d)
        self.assertEqual(len(re.findall(r'<span class="stepn">', d)), 3)
        self.assertIn("这条支线的各次运行 · 准确率（数字来自运行记录）", d)
        self.assertIn('title="r002">Focal loss</a>', d)

    def test_flow_attempt_reads_as_a_story(self):
        d = self.m("p_road_a")
        self.assertIn('版本 v1</a> <span class="small">›</span> <a href="#/p/demo/flow/t%3At-lr">学习率调度</a>', d)
        heads = re.findall(r'<div class="sec[^"]*"><h3>(.*?)</h3>', d)
        self.assertEqual([re.sub(r"<.*", "", h).strip() for h in heads[:4]], ["发生了什么", "一个例子", "总体图", "数据"])   # the chart is drawn from the runs, before their table
        self.assertIn('<div class="onepager"><div class="oprow op-想回答"><span class="opk">想回答</span>', d)   # the 一页纸 first
        self.assertIn('<div class="oprow op-所以"><span class="opk">所以</span><div class="opv">预热有用，并入主线。</div>', d)
        self.assertIn('<abbr class="term" title="训练刚开始的几百步把学习率从很小慢慢调到目标值。">预热</abbr>', d)   # terms explained once
        self.assertIn('<div class="vsh">预期</div>', d)                                 # expected next to observed
        self.assertRegex(d, r'<th>测试集</th><th class="num" title="[^"]*">准确率 ↑</th><th class="num" title="[^"]*">F1 ↑</th>')
        self.assertIn('<td class="num">0.8100 <span class="small">(488/602)</span></td>', d)
        self.assertIn(">线性预热 500 步</a>", d)
        self.assertIn("下一步：", d)                                                   # steps follow the flow
        failed = self.m("p_failed")
        self.assertIn('<a class="frow k-attempt s-bad on"', failed)                    # failures are marked on the graph
        self.assertIn('<div class="oneline s-bad">', failed)
        self.assertRegex(self.m("legacy_exp"), r'<a class="frow k-attempt s-todo on" href="#/p/demo/flow/a%3A2026-11-15-focal"')
        self.assertRegex(self.m("legacy_track"), r'<a class="frow k-track on" href="#/p/demo/flow/t%3At-lr"')
        self.assertIn('data-key="demo|a:2026-11-15-focal"', self.m("legacy_exp"))     # confirm right on the step

    def test_runs(self):
        d = self.m("p_runs")
        self.assertNotIn('class="md2 wide"', d)                       # full-width table until a run is picked
        self.assertNotIn('class="bars"', d)                              # the table comes first, no bar chart
        self.assertIn('<th class="num sorted" title="判定与标准答案一致的比例；越高越好；acc"><a href="#/p/demo/runs?sort=m%3Aacc&amp;desc=0">准确率 ▼</a></th>', d)
        self.assertEqual(re.findall(r'<tr class="run[^"]*" data-href="#/p/demo/runs/(\w+)"', d), ["r001", "r002"])   # best first
        self.assertIn('<td class="n mcell best"><i style="width:100.0%"></i><span>0.8100 <span class="small">(488/602)</span></span></td>', d)
        self.assertIn("同分布测试集</b>（602 条）：和训练集同一个生成器、不同随机种子。", d)
        self.assertIn(">数据 1</a>", d)
        run = self.m("p_run")
        self.assertIn('class="md2 wide"', run)
        self.assertIn('学习率调度</a> <span class="small">›</span> <a href="#/p/demo/flow/a%3A2026-11-10-lr-sweep">加 500 步预热</a>', run)
        self.assertRegex(run, r'<table class="kv">.*<th>warmup</th><td class="num">500</td>')
        self.assertNotIn('{"lr"', run)
        self.assertIn("<b>r005</b>", self.m("p_runs_data"))

    def test_method_levels_and_links(self):
        top = self.m("p_method")
        line = re.findall(r'<a class="mstep[^"]*" href="#/p/demo/method/([\w-]+)"', top)
        self.assertEqual([x for x in line if x != "broken"], ["data", "train", "eval"])   # the top level follows its arrows
        self.assertIn("broken", line)                                                     # a step with a wrong parent still shows
        self.assertIn('<span class="tag2">2 种做法</span>', top)                          # train has a variant
        w = self.m("p_method_warmup")
        self.assertIn('<a class="mstep on" href="#/p/demo/method/train"', w)              # the variant's place is highlighted
        self.assertRegex(w, r'<a class="chip on" href="#/p/demo/method/warmup">线性预热</a>')
        self.assertIn("「线性预热」的子流程", w)
        self.assertEqual(re.findall(r'<a class="mstep[^"]*" href="#/p/demo/method/(warmup-[\w]+)"', w), ["warmup-ramp", "warmup-hold"])
        self.assertIn("「训练」的一种做法", w)
        self.assertIn("↺ 第 1–2 步（「升温」到「恒定」）循环，每个 epoch", w)            # a loop back on the same level
        self.assertIn('href="#/p/demo/flow/a%3A2026-11-10-lr-sweep">加 500 步预热</a>', w)    # experiments on this step
        self.assertIn('href="#/p/demo/setup/method%3Awarmup"', w)                         # its setup.json method
        self.assertIn('<a class="ref" href="#/p/demo/runs/r001"', w)                       # numbers come from the run
        ramp = self.m("p_method_ramp")
        self.assertIn('<a href="#/p/demo/method/warmup">线性预热</a>', ramp)               # breadcrumbs up the levels
        self.assertIn('<a class="mstep on inloop" href="#/p/demo/method/warmup-ramp"', ramp)   # selected, and inside the loop
        self.assertIn('改的是方法里的：</span><a class="chip" href="#/p/demo/method/warmup">线性预热</a>', self.m("p_road_a"))
        self.assertIn('href="#/p/demo/method/warmup">怎么做 →</a>', self.m("p_setup"))

    def test_examples_and_docs(self):
        ex = self.m("p_examples")
        self.assertIn("展开完整原文", ex)
        self.assertNotIn("FULL-TEXT-MARKER", ex)
        self.assertIn('&lt;script&gt;alert("xss in walkthrough")&lt;/script&gt;', ex)
        self.assertIn("观察样例", ex)
        docs = self.m("p_docs")
        groups = re.findall(r'<div class="tgroup">(.*?)</div>', docs)               # grouped by where they belong in the flow
        self.assertEqual([re.sub(r"<[^>]+>", "", g) for g in groups], ["整个项目", "支线 · 学习率调度", "学习率调度 › 尝试 · 加 500 步预热",
                                                                       "版本 v2 · 加入学习率预热", "损失函数 › 尝试 · focal", "找不到的位置：a:ghost"])
        self.assertIn('<a class="li old" href="#/p/demo/docs/lr-plan-v0.md', docs)      # replaced documents are greyed
        self.assertIn("已被「学习率方案」取代", docs)
        self.assertIn('<span class="pill t-other">未看</span>', docs)
        self.assertIn('data-mark="确认"', docs)
        self.assertIn('>未看 11</a>', docs)                                                # filter chips (9 documents, 2 figures)
        review = self.m("p_doc_review")
        self.assertRegex(review, r'属于：<a href="#/p/demo/flow/a%3A2026-11-15-focal">[^<]*尝试 · focal</a>')
        self.assertIn('<a class="ref" href="#/p/demo/runs/r002"', review)                 # {{run:...}} shows the run's number
        self.assertIn('📄1', self.m("p_road_v"))                                          # the flow step shows its document
        self.assertIn('&lt;script&gt;alert("xss in plan")&lt;/script&gt;', docs)
        self.assertNotIn('href="javascript:', docs.lower())
        self.assertIn("2026-11-20：加了 focal loss。", self.m("p_doc_notes"))

    def test_front_page(self):
        h = self.m("p_home")
        self.assertLess(h.index("给你的简报"), h.index("项目地图"))                 # brief, then the map, then what waits
        self.assertLess(h.index("项目地图"), h.index("<h2>等你"))
        self.assertIn('<a class="ref rec" href="#/p/demo/flow/a%3A2026-11-10-lr-sweep" title="实验：2026-11-10-lr-sweep">加 500 步预热</a>', h)
        self.assertIn("简报之后又有 1 处变化", h)                                # lr-sweep changed after the brief's file
        self.assertIn('<span class="k">研究问题</span>学习率预热能否稳定小模型训练？', h)
        strip = re.search(r'<div class="mstrip">(.*?)</div>', h, re.S).group(1)
        self.assertEqual([re.sub(r"<[^>]+>|●", "", x).split() for x in re.findall(r'<a class="chip[^"]*"[^>]*>(.*?)</a>', strip, re.S)],
                         [["数据", "0"], ["训练", "1"], ["评测", "0"]])               # the method's order; lr-sweep tests a variant of 训练
        self.assertEqual([re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r'<span class="ptitle">(.*?)</span>', h, re.S)],
                         ["损失函数", "学习率调度", "数据增强 C# 实验"])                # open first; 旧基线整理 has no experiments
        lr = re.search(r'<div class="xrow[^"]*">\s*<div class="m1">.*?加 500 步预热.*?</div></div>', h, re.S).group(0)
        self.assertIn('<a class="tag2" href="#/p/demo/method/warmup">线性预热</a>', lr)
        self.assertIn('<span class="k">想回答</span>加 500 步预热，能不能让小模型训练初期不再发散？', lr)
        self.assertIn('<a href="#/p/demo/runs?att=2026-11-10-lr-sweep">运行 1 →</a>', lr)
        self.assertIn('href="#/p/demo/setup/ds%3A%E6%B5%8B%E8%AF%95%E9%9B%86">同分布测试集</a>', lr)
        self.assertIn("（还没写标题）", re.search(r'<div class="xrow[^"]*">\s*<div class="m1">.*?a%3A2026-11-15-focal.*?</div></div>', h, re.S).group(0))
        self.assertIn('<details class="mpart" id="mpart-t-lr">', h)                 # a closed part is folded
        w = re.sub(r"<[^>]+>", " ", re.search(r"<h2>等你.*?</ul>", h, re.S).group(0))
        order = [w.index(x) for x in ("补 dev 集评测", "尝试「focal」", "大模型等小模型跑通再上", "决定要不要补跑 gamma=1")]
        self.assertEqual(order, sorted(order))                                   # blocking, conclusions, decisions, the rest
        self.assertNotIn("最近的一页纸", h)
        self.assertIn('href="#/p/demo/timeline">', h)

    def test_record_references(self):
        b = self.m("p_doc_brief")
        self.assertIn('<a class="ref rec" href="#/p/demo/flow/a%3A2026-11-10-lr-sweep" title="实验：2026-11-10-lr-sweep">加 500 步预热</a>', b)   # the title
        self.assertRegex(b, r'<a class="ref rec" href="#/p/demo/method/warmup" title="方法的步骤：warmup">[^<?]+</a>')
        self.assertIn('href="#/p/demo/tasks/f1-metric" title="任务：f1-metric">加 F1 指标并重算旧结果</a>', b)
        self.assertIn('href="#/p/demo/decisions/scale-later" title="决定：scale-later">', b)
        self.assertIn('<span class="ref bad" title="找不到实验「nope」">nope?</span>', b)
        self.assertNotIn("{{a:", b)

    def test_dataset_samples(self):
        st = self.m("p_setup")
        blk = re.search(r'<details class="samples" id="samples-测试集">.*?</details>', st, re.S).group(0)
        self.assertIn("<summary>样例（10 条）", blk)
        self.assertEqual(blk.count('<pre class="sample">'), 10)
        self.assertIn("&lt;script&gt;window.__pwned=1&lt;/script&gt; 混进日志的一行", blk)   # data is text
        self.assertIn('<code>examples/data/测试集.jsonl</code>', blk)
        self.assertNotIn("展开（共", blk)                                         # raw lines are short: nothing folded
        self.assertIn('<details class="samples" id="samples-测试集" open="">', self.m("p_setup_anchor"))   # opened from a link
        self.assertIn('<a href="#/p/demo/setup/ds%3A%E6%B5%8B%E8%AF%95%E9%9B%86">看样例 →</a>', self.m("p_runs"))
        ex = self.m("p_examples")
        self.assertLess(ex.index("数据长什么样"), ex.index("一个例子从头走到底"))

    def test_figures(self):
        fig = self.m("p_doc_fig")
        self.assertIn('<h2>预热 &amp; 不预热：开头 1000 步的训练损失 <span class="tag2">图解</span>', fig)   # <title>, entities decoded once
        self.assertRegex(fig, r'属于：<a href="#/p/demo/flow/a%3A2026-11-10-lr-sweep">[^<]*尝试 · 加 500 步预热</a>')   # <meta name="about">
        self.assertIn('<p class="figq">回答：加 500 步预热，训练开头的损失尖峰还在不在？</p>', fig)              # <meta name="question">
        frames = re.findall(r"<iframe\b[^>]*>", fig)
        self.assertEqual(len(frames), 1)
        self.assertIn('src="/files/demo/figures/lr-warmup.html" sandbox="allow-scripts"', frames[0])     # isolated: scripts, no origin
        self.assertNotIn("same-origin", frames[0])
        self.assertIn('<a href="/files/demo/figures/lr-warmup.html" target="_blank" rel="noopener noreferrer">在新窗口打开', fig)
        self.assertIn('data-mark="确认" data-file="figures/lr-warmup.html"', fig)                       # marked like a document
        self.assertIn('<a class="chip" href="#/p/demo/docs/lr-warmup.html?k=%E5%9B%BE%E8%A7%A3">图解</a>', fig)   # a kind of its own
        self.assertNotIn("postMessage", fig)                                                           # the page is not inlined
        self.assertIn('<span class="tag2">图解</span><a href="#/p/demo/docs/lr-warmup.html">预热 &amp; 不预热', self.m("p_road_a"))  # on its step
        self.assertIn("<h2>untitled <span", self.m("p_doc_untitled"))                                   # no <title>: the file name
        self.assertIn("找不到 a:ghost", self.m("p_doc_untitled"))

    def test_papers(self):
        m = self.m("p_papers")
        groups = re.findall(r'<div class="tgroup">(.*?)</div>', m)
        self.assertEqual(groups[0], "整个项目")                                         # then the flow's order, task cards last
        self.assertEqual([re.sub(r"<[^>]+>", "", g) for g in groups[1:]],
                         ["支线 · 学习率调度", "学习率调度 › 尝试 · 加 500 步预热", "数据增强 C# 实验 › 尝试 · aug-mixup", "支线 · 损失函数",
                          "任务 · 加 F1 指标并重算旧结果"])
        self.assertIn('<a href="#/p/demo/tasks/f1-metric">任务 · 加 F1 指标并重算旧结果</a>', groups[-1])
        self.assertEqual(re.findall(r'<li class="paper[^"]*" data-anchor="([^"]+)"', m),
                         ["sgdr", "goyal-large-batch", "radam", "mixup", "focal-loss", "f-score"])   # old-survey was dropped
        self.assertIn('<a href="https://arxiv.org/abs/1706.02677" target="_blank" rel="noopener noreferrer">Accurate, Large Minibatch SGD', m)
        self.assertEqual(m.count('<span class="pill t-todo">必读</span>'), 2)
        self.assertEqual(m.count(">未核实</span>"), 1)                                   # radam has no `checked`
        self.assertIn('<li class="paper read" data-anchor="focal-loss">', m)
        self.assertIn('<input type="checkbox" data-paper="focal-loss" checked="">', m)
        self.assertIn("读后要点：用 (1-p)^γ 压低易分样本的损失", m)
        self.assertIn('<input type="checkbox" data-paper="radam">', m)
        unread = self.m("p_papers_unread")
        self.assertIn("On the Variance of the Adaptive Learning Rate", unread)
        self.assertNotIn("Focal Loss", unread)                                           # the filter hides read ones
        self.assertIn('<li class="paper flash" data-anchor="radam">', self.m("p_paper"))   # papers/<id> points at the row
        head = self.pages["p_papers"][0]
        self.assertIn('<a class="chip on" href="#/p/demo/papers">论文 <span class="small">5 未读 / 6</span></a>', head)
        self.assertIn('<a class="small" href="#/p/demo/papers">论文 6 篇 · 读过 1 · <b>必读未读 2</b></a>', head)
        self.assertRegex(self.m("p_overview"), r'<div class="k">论文</div><div class="v">6</div>\s*<div class="s">读过 <b>1</b> · 必读未读 <b>2</b>')
        att = self.m("p_road_a")                                                          # a step lists its papers
        self.assertIn("这一步的论文", att)
        self.assertIn('data-paper="radam"', att)
        self.assertNotIn('data-paper="goyal-large-batch"', att)                          # that one sits on the track
        task = self.m("p_task")
        self.assertIn("这一步的论文", task)
        self.assertIn("A Probabilistic Interpretation of Precision, Recall and F-Score", task)

    def test_guide_and_entry_status(self):
        g = self.m("guide")
        for s in ["新建项目", "一个项目怎么推进", "暂停、恢复、结束", "结束或放弃", "已归档", "待办怎么回复", "直接处理", "常用命令", "board task-start", "密钥和 token", "BOARD_FORMAT.md"]:
            self.assertIn(s, g)
        self.assertIn("! ~/bin/rc-start &lt;名字&gt;", g)
        self.assertIn("! tmux send-keys -t '=rc-&lt;名字&gt;:' y Enter", g)
        self.assertIn("! ~/bin/rc-start --all", g)
        self.assertEqual(g.count("常驻入口未运行"), 3)                    # no rc-demo etc. in the test tmux
        self.assertIn("<code>! ~/bin/rc-start demo</code>", g)
        self.assertNotIn("<h3>使用说明</h3>", g)                          # the file's own title is dropped
        self.assertIn('<span class="lbl">使用说明</span>', self.pages["guide"][0])
        self.assertIn('href="#/guide" title="在 a100 会话里输入：! ~/bin/rc-start demo">常驻入口未运行</a>', self.m("p_overview"))
        self.assertEqual(title(self.pages["guide"][0]), "使用说明 · 演示控制台")

    def test_global_pages(self):
        ov = self.m("overview")
        self.assertEqual(len(re.findall(r'<a class="pcard"', ov)), 3)
        self.assertIn("等你决定 <span class=\"meta\">6 条还没回复</span>", ov)
        self.assertIn('<a class="ig" href="#/p/demo/decisions/scale-later">采纳或不采纳 →</a>', ov)   # one line each, linking to where you reply
        self.assertIn("没有心跳，gpu-h200 上看不到进程或连不上", ov)                          # r002: 状态未知 is stuck, not "interrupted"
        live, _, arch = ov.partition('<details class="box ovarch" id="ov-arch">')       # archived projects are folded last
        self.assertIn("演示项目", live)
        self.assertIn("只有标题的项目", arch)
        self.assertNotIn("只有标题的项目", live)
        side = self.pages["overview"][0]
        self.assertRegex(side, r'<details class="sarch" id="side-arch"><summary class="shead">已归档 1</summary><a class="sitem" href="#/p/minimal/home"')
        self.assertIn('<details class="sarch" id="side-arch"><summary', self.pages["p_overview"][0])  # folded unless you are in one
        todo = self.m("todo")
        demo, _, shared = todo.partition("跨项目")                                    # grouped by project, shared last
        self.assertLess(demo.index("补 dev 集评测"), demo.index("决定要不要补跑"))       # blocking before whenever
        self.assertIn('<button class="opt" data-opt="现在补">现在补<span class="rec">建议</span></button>', demo)   # choices, suggested one marked
        self.assertIn("dev 集还没评测", demo)                                           # background shown with the question
        self.assertIn('data-key="demo|a:2026-11-15-focal"', demo)                       # a 待确认 attempt can be confirmed here
        self.assertIn('<button class="opt" data-opt="失败">失败<span class="rec">建议</span></button>', demo)
        self.assertIn("1 条尝试缺「结论和原因」", demo)
        self.assertNotIn("确认 focal 的结论</span>", todo)                            # done: only in the done list, struck out
        self.assertIn("给所有项目加远程仓库", shared)
        self.assertIn("现在能跑的卡", self.m("gpu"))
        self.assertIn("显卡一览", self.m("gpu"))
        self.assertNotIn("挤一挤", self.m("gpu"))
        self.assertIn("没有这个项目", self.m("missing"))


CLICKS = """<script>
const wait = ms => new Promise(r => setTimeout(r, ms));
const ths = () => [...document.querySelector('#main table.runs').querySelectorAll('th')].length;
(async () => {
  const out = {};
  await wait(800);
  location.hash = '#/p/demo/runs'; await wait(600);
  out.cols_before = ths();
  document.querySelector('#main a.allcols').click(); await wait(300);
  out.cols_after = ths();
  document.querySelector('#main a.chip[data-g=""]').click(); await wait(300);
  out.other_group = document.querySelector('#main a.chip.on[data-g]').textContent.trim().startsWith('其他指标');
  document.querySelector('#main table.runs th a').click(); await wait(300);
  out.sorted_hash = location.hash;
  [...document.querySelectorAll('tr[data-href]')].find(tr => tr.textContent.includes('r002')).click(); await wait(300);
  out.run_hash = location.hash;
  out.run_detail = !!document.querySelector('#main .detail h2');
  location.hash = '#/p/demo/examples'; await wait(300);
  document.querySelector('[data-example]').click(); await wait(50);
  out.example_open = document.getElementById('main').innerHTML.includes('FULL-TEXT-MARKER');
  document.body.style.paddingBottom = '3000px'; window.scrollTo(0, 400); await wait(50);
  const items = [...document.querySelectorAll('#main a.li')];
  items[items.length - 1].click(); await wait(300);
  out.examples_scroll = window.scrollY;                       // picking another probe must not jump to the page top
  document.body.style.paddingBottom = '';
  location.hash = '#/p/demo/runs'; await wait(300);
  const sel = document.querySelector('select[data-rq="track"]'); sel.value = 't-loss'; sel.dispatchEvent(new Event('change', {bubbles: true})); await wait(300);
  out.track_hash = location.hash;
  location.hash = '#/p/demo/flow'; await wait(300);
  [...document.querySelectorAll('#main a.frow')].find(a => a.textContent.includes('focal-gamma1')).click(); await wait(300);
  out.selected = document.querySelector('#main .detail h2').textContent.trim().slice(0, 12);
  location.hash = '#/todo'; await wait(300);
  const box = document.querySelector('.reply[data-id="t3"]');
  box.querySelector('[data-opt="先不补"]').click();
  const ta = box.querySelector('textarea'); ta.value = '下周再说'; ta.dispatchEvent(new Event('input', {bubbles: true}));
  box.querySelector('[data-send]').click(); await wait(800);
  out.answered = (document.querySelector('#main .ans') || {}).textContent || '';
  location.hash = '#/p/demo/overview'; await wait(500);
  document.getElementById('rename-open').click(); await wait(50);
  document.getElementById('rename-input').value = '演示'; document.getElementById('rename-save').click(); await wait(800);
  out.renamed = document.querySelector('.phead h1').textContent + '|' + document.querySelector('#side a.sitem.on .lbl').textContent;
  location.hash = '#/p/demo/docs/lr-plan-v1.md'; await wait(500);
  document.querySelector('[data-mark="确认"]').click(); await wait(900);
  out.marked = (document.querySelector('#main .li.on .pill') || {}).textContent || '';
  const probes = [];   // the figure reports what it could reach, once per load
  window.addEventListener('message', e => { if (e.data && e.data.figureProbe) probes.push(e.data.figureProbe); });
  location.hash = '#/p/demo/docs/lr-warmup.html'; await wait(1500);
  const frame = document.querySelector('#main iframe.figframe');
  document.querySelector('[data-mark="看过"]').click(); await wait(1200);
  out.fig_kept = !!frame && frame.isConnected && document.querySelector('#main iframe.figframe') === frame;
  out.fig_marked = (document.querySelector('#main .li.on .pill') || {}).textContent || '';
  out.fig_probes = probes;
  location.hash = '#/gpu'; await wait(300);
  out.sidebar_on = document.querySelector('#side a.sitem.on .lbl').textContent;
  location.hash = '#/p/demo/papers'; await wait(600);
  const pbox = () => document.querySelector('#main input[data-paper="radam"]');
  pbox().click(); await wait(1200);
  const after = await (await fetch('/api/project/demo')).json();
  out.ticked = [pbox().checked, pbox().closest('li').className, (after.paper_marks.radam || {}).mark || null];
  pbox().click(); await wait(1200);
  out.unticked = [pbox().checked, 'radam' in (await (await fetch('/api/project/demo')).json()).paper_marks];
  const fake = {name: 'demo', now: 0, papers: [
      {id: 'bad', title: '<b>x</b>', url: 'javascript:alert(1)', why: 'w'},
      {id: 'quote', title: 'q', url: 'https://x.org/a" onclick="alert(1)', why: 'w'},
      {id: 'away', title: 'Away', url: 'https://x.org/away', why: 'w'}],
    paper_marks: {}, papers_elsewhere: {away: ['other-project']}};
  const pdiv = document.createElement('div');
  pdiv.innerHTML = '<ul>' + paperItems(fake).map(p => paperRow(fake, p)).join('') + '</ul>';
  out.paper_links = [...pdiv.querySelectorAll('a')].map(a => [a.getAttribute('href'), a.getAttribute('target'), a.getAttribute('rel')]);
  out.paper_bold = pdiv.querySelectorAll('b').length;
  out.paper_away = pdiv.querySelector('[data-anchor="away"]').textContent.replace(/\\s+/g, ' ');
  out.doc_about = ['k:f1-metric', 'd:scale-later', 'x:nope'].map(a => docItems({docs: [{file: 'docs/z.md', meta: {about: a}, mtime: 1}], marks: {}})[0].about);
  location.hash = '#/p/demo/setup/ds:测试集'; await wait(600);
  document.querySelector('[data-sindent="测试集"][data-v="1"]').click(); await wait(200);
  const fold = [...document.querySelectorAll('#samples-测试集 [data-sopen]')];
  out.samples_indent = [document.querySelectorAll('#samples-测试集 pre.sample')[0].textContent.startsWith('{\\n  "id": 3,'), fold.map(b => b.textContent)];
  fold[0].click(); await wait(200);
  out.samples_unfold = document.querySelectorAll('#samples-测试集 pre.sample')[9].textContent.split('\\n').length;
  document.querySelector('[data-sindent="测试集"][data-v=""]').click(); await wait(200);
  out.samples_raw = document.querySelectorAll('#samples-测试集 pre.sample')[0].textContent;
  out.samples_still_open = document.getElementById('samples-测试集').open;
  const fakeM = {method: [{meta: {id: 's1'}, mtime: 100}, {meta: {id: 's2'}, mtime: 100}],
    attempts: [{meta: {id: 'a1', method: ['s1'], status: '成功'}, mtime: 200}, {meta: {id: 'a2', method: ['s2'], status: '待确认'}, mtime: 300},
               {meta: {id: 'a3', method: 's2', status: '失败'}, mtime: 50}]};
  const ms = methodStale(fakeM);   // only a concluded attempt edited after the step counts
  out.stale = [[...ms.keys()], ms.get('s1').map(a => a.meta.id)];
  out.titles = [attTitle({meta: {id: '2026-11-10-x', title: ' 标题 '}}), attTitle({meta: {id: '2026-11-10-x'}, file: 'attempts/2026-11-10-x.md'})];
  location.hash = '#/p/demo/home'; await wait(600);
  out.brief_open = document.getElementById('home-brief').open;
  document.querySelector('#home-brief [data-mark="看过"]').click(); await wait(900);
  out.brief_after = [document.getElementById('home-brief').open, document.querySelector('#home-brief summary').textContent.includes('你看过了')];
  const sess = document.createElement('div');   // a big context matters only while the session is open
  sess.innerHTML = sessionRows([{id: 'aaaaaaaa-1', name: 'done', live: false, context: 200000, last_active: 100},
                                {id: 'bbbbbbbb-2', name: 'open', live: true, status: 'idle', context: 200000, last_active: 100}], 200, false);
  out.sessions = [...sess.querySelectorAll('tr')].slice(1).map(tr => [tr.className, tr.textContent.includes('建议换新')]);
  const keepSt = S.status, t0 = 1795600000;   // a session waiting for a permission answer on some server
  const fakeSt = {now: t0 + 7200, servers: [{name: 'gpu-x', status: 'ok', waiting: [{session: 'abcdef12-3456', since: new Date(t0 * 1000).toISOString(),
    pid: 1, project: 'demo', task: 'f1-metric', tmux: 'task-demo-f1-metric', what: 'Bash：<b>安装</b>依赖'}]},
    {name: 'gpu-z', status: 'error', error: 'nvidia-smi 出错：x', waiting: [{session: 'aaaabbbb-1', since: new Date((t0 + 5400) * 1000).toISOString(), pid: 3, cwd: '/w'}]},
    {name: 'gpu-y', status: 'error', waiting: [{session: 'fedcba98-7654', since: new Date((t0 + 3600) * 1000).toISOString(), pid: 2, cwd: '/home/u/desk'}]}]};
  S.status = fakeSt;
  const ov = document.createElement('div'); ov.innerHTML = pageOverview();
  out.wait_rows = [...ov.querySelectorAll('#waiting li')].map(li => li.textContent.replace(/\s+/g, ' ').trim());
  out.wait_head = ov.querySelector('#waiting h2').textContent.replace(/\s+/g, ' ').trim();
  out.wait_first = ov.firstElementChild.nextElementSibling.id;   // right under the page title
  out.wait_link = ov.querySelector('#waiting a').getAttribute('href');
  out.wait_bold = ov.querySelectorAll('#waiting li b').length;     // only "已等 …": the recorded text is escaped
  out.wait_titles = [titleFor({page: 'overview'}), titleFor({page: 'todo'})];
  const sw = document.createElement('div');
  sw.innerHTML = sessionRows([{id: 'abcdef12-3456', name: 'w', live: true, status: 'idle', context: 1, last_active: 100}], 200, false);
  out.wait_session = sw.textContent.includes('等批准');
  S.status = {now: 0, servers: [{name: 'gpu-x', status: 'ok', waiting: []}]};
  ov.innerHTML = pageOverview();
  out.wait_none = [ov.querySelector('#waiting'), titleFor({page: 'overview'}).startsWith('(')];
  S.status = keepSt;
  const cl = document.createElement('div');
  cl.innerHTML = coreLine({meta: {core: 'true', expect_skip: '用户说<b>直接</b>开始'}});
  out.core_line = [cl.textContent, cl.querySelectorAll('b').length, coreLine({meta: {core: 'false'}}), coreLine({meta: {}})];
  const pre =document.createElement('pre'); pre.id = 'clicks'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
})();
<\\/script>
</body>"""


@unittest.skipUnless(CHROME, "Chromium not installed")
class Interactions(unittest.TestCase):
    """Clicks on a copy of the repo whose index.html has a test script appended."""

    def test_clicks(self):
        tmp = tempfile.mkdtemp()
        try:
            repo = os.path.join(tmp, "repo")
            os.mkdir(repo)
            for part in ("platform", "skill"):   # the console and the skill it imports
                shutil.copytree(os.path.join(REPO, part), os.path.join(repo, part), ignore=shutil.ignore_patterns("__pycache__"))
            page = os.path.join(repo, "platform", "index.html")
            with open(page, encoding="utf-8") as f:
                text = f.read()
            with open(page, "w", encoding="utf-8") as f:
                f.write(text.replace("</body>", CLICKS.replace("<\\/script>", "</" + "script>"), 1))
            proc, base, log = start_server(repo, tmp)
            try:
                dom, errors = dump(base + "#/overview", 22000)
            finally:
                stop_server(proc, log)
        finally:
            shutil.rmtree(tmp)
        self.assertEqual(errors, [])
        m = re.search(r'<pre id="clicks">(.*?)</pre>', dom, re.S)
        self.assertTrue(m, "click script did not finish")
        out = json.loads(html.unescape(m.group(1)))
        self.assertGreater(out["cols_after"], out["cols_before"])
        self.assertTrue(out["other_group"])
        self.assertTrue(out["run_hash"].startswith("#/p/demo/runs/r002"), out["run_hash"])   # keeps the table's sort and filters
        self.assertIn("sort=name", out["sorted_hash"])                          # a header sorts
        self.assertTrue(out["run_detail"])
        self.assertTrue(out["example_open"])
        self.assertEqual(out["track_hash"], "#/p/demo/runs?track=t-loss")
        self.assertTrue(out["selected"].startswith("focal-gamma1"), out["selected"])
        self.assertEqual(out["sidebar_on"], "GPU")
        self.assertEqual(out["sessions"], [["ended", False], ["ctxbig", True]])
        self.assertEqual(out["wait_head"], "3 个会话在等你批准 在 Claude App 里打开这个会话，批准或拒绝")
        self.assertEqual(out["wait_rows"], [
            "已等 2 小时 · gpu-x · 演示 · 加 F1 指标并重算旧结果 · 要「Bash：<b>安装</b>依赖」 会话 abcdef12 · tmux task-demo-f1-metric",
            "已等 60 分钟 · gpu-y · desk 会话 fedcba98 · 这台现在连不上，这是上次看到的状态",
            "已等 30 分钟 · gpu-z · w 会话 aaaabbbb"])   # oldest first; a broken GPU driver is not "unreachable"
        self.assertEqual(out["wait_first"], "waiting")
        self.assertEqual(out["wait_link"], "#/p/demo/tasks/f1-metric")
        self.assertEqual(out["wait_bold"], 3)
        self.assertTrue(out["wait_titles"][0].startswith("(3 等批准) 今天 · "), out["wait_titles"])
        self.assertTrue(out["wait_titles"][1].startswith("(3 等批准) 待办 · "), out["wait_titles"])
        self.assertTrue(out["wait_session"])
        self.assertEqual(out["wait_none"], [None, False])
        self.assertEqual(out["core_line"], ["核心实验 预期跳过：用户说<b>直接</b>开始", 0, "", ""])
        self.assertEqual(out["samples_indent"], [True, ["展开（共 57 行）"]])     # indented JSON; the 50-feature record folds
        self.assertEqual(out["samples_unfold"], 57)
        self.assertEqual(out["samples_raw"], '{"id": 3, "text": "loss 曲线在第 120 步出现尖峰后恢复", "label": 1}')   # back to the line as stored
        self.assertTrue(out["samples_still_open"])
        self.assertEqual(out["stale"], [["s1"], ["a1"]])
        self.assertTrue(out["brief_open"])                                       # an unread brief is open
        self.assertEqual(out["brief_after"], [False, True])                      # once marked 看过 it folds to one line
        self.assertEqual(out["titles"], ["标题", "x"])
        self.assertEqual(out["ticked"], [True, "paper read", "读过"])          # a tick is saved and shown at once
        self.assertEqual(out["unticked"], [False, False])                        # and can be taken back
        self.assertEqual(out["paper_links"], [["https://x.org/away", "_blank", "noopener noreferrer"],   # no javascript: or broken-out url
                                              ["#/p/other-project/papers", None, None]])                # the other project's list
        self.assertEqual(out["paper_bold"], 0)                                     # titles are text
        self.assertIn("在 other-project 勾过", out["paper_away"])
        self.assertEqual(out["doc_about"], ["k:f1-metric", "d:scale-later", None])  # documents can sit on task cards and decisions   # ended: greyed, no 建议换新
        self.assertGreater(out["examples_scroll"], 0)
        self.assertIn("先不补", out["answered"])                       # the reply is shown as sent, waiting for a session
        self.assertIn("下周再说", out["answered"])
        self.assertIn("等你说「处理回复」", out["answered"])            # answered items are grouped by where they stand
        self.assertEqual(out["renamed"], "演示|演示")                   # header and sidebar use the new name
        self.assertEqual(out["marked"], "已确认")                       # marking a document shows at once
        self.assertEqual(out["fig_marked"], "看过")                     # a figure is marked the same way
        self.assertTrue(out["fig_kept"])                                # re-rendering the page keeps the open figure's frame
        self.assertEqual(out["fig_probes"], [{"ran": True, "parent": "blocked", "storage": "blocked", "fetch": "blocked"}])  # loaded once, isolated


def make_tree(root):
    """The tree project plus a card that fails its review; its one sample must be shown as text, as it is."""
    board = treefix.make_tree(root)
    nasty = {"run": "r2", "id": "s9", "role": "支持", "why": "<b>why</b>",
             "record": {"id": "s9", "output": "<img src=x onerror=alert(1)> {{a:2026-11-10-warmup}}"}}
    treefix.add_card(board, "thin", question="length", samples=[nasty])
    thin = os.path.join(board, "claims", "thin.md")   # its conclusion uses inline code and bold: rendered in the title, plain in lists
    with open(thin, encoding="utf-8") as f:
        text = f.read().replace("加预热之后准确率更高。", "加 `warmup` 之后**准确率**更高。")
    treefix.write(thin, text)
    treefix.write(os.path.join(board, "attempts", "2026-11-11-core.md"),
                  "---\nid: 2026-11-11-core\ntitle: 核心的那次\ntrack: t1\ndate: 2026-11-11\nstatus: 待确认\nproposed: 成功\ncore: true\n---\n"
                  "## 一页纸\n- 想回答：有用吗？\n- 怎么做：跑一次。\n- 预期：有用。\n- 结果：准确率高了 2%。\n- 所以：有用。\n\n"
                  "## 方案清单\n- 指标：准确率\n- 对照组：不加预热\n\n## 例子\n一条样例。\n\n## 结论和原因\n有用。\n")
    with open(os.path.join(board, "answers.jsonl"), "w", encoding="utf-8") as f:   # an objection to an earlier text of the card
        f.write(json.dumps({"id": "c:thin", "answer": "有意见", "text": "样本太少", "at": "2026-11-20T01:00:00Z", "digest": "0" * 64}, ensure_ascii=False) + "\n")


TREE_ROUTES = {"home": "#/p/tree/home", "tree": "#/p/tree/tree", "q": "#/p/tree/tree/q:warmup", "root": "#/p/tree/tree/q:stable",
               "card": "#/p/tree/tree/c:warmup-helps", "thin": "#/p/tree/tree/c:thin", "ghost": "#/p/tree/tree/c:ghost",
               "attempt": "#/p/tree/flow/a:2026-11-10-warmup", "attempt_via": "#/p/tree/flow/a:2026-11-10-warmup?q=warmup&c=warmup-helps",
               "run": "#/p/tree/runs/r2?c=warmup-helps", "core": "#/p/tree/flow/a:2026-11-11-core", "run_sample": "#/p/tree/runs/r2?c=warmup-helps&sid=s2", "todo": "#/todo", "overview": "#/overview",
               "old_home": "#/p/demo/home", "old_tree": "#/p/demo/tree", "old_attempt": "#/p/demo/flow/a:2026-11-10-lr-sweep"}
TREE_CLICKS = """<script>
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const out = {};
  await wait(800);
  location.hash = '#/p/tree/tree/c:thin'; await wait(700);
  const box = () => document.querySelector('#main .reply[data-id="c:thin"]');
  out.options = [...box().querySelectorAll('.opt')].map(x => x.textContent);
  box().querySelector('.opt').click();                       // 照样确认, with no words yet
  box().querySelector('.send').click(); await wait(600);
  out.refused = box() ? box().querySelector('.rerr').textContent : 'gone';
  box().querySelector('textarea').value = '照样确认：样本我另外看过';
  box().querySelector('.send').click(); await wait(900);
  out.said = (document.querySelector('#main .ans') || {textContent: ''}).textContent.replace(/\\s+/g, ' ').trim();
  location.hash = '#/p/tree/tree'; await wait(500);
  out.length_row = document.querySelector('#main .qrow[data-q="length"] .pill').textContent;
  location.hash = '#/p/tree/tree/c:warmup-helps'; await wait(500);
  const ok = document.querySelector('#main .reply[data-id="c:warmup-helps"]');
  out.ok_options = [...ok.querySelectorAll('.opt')].map(x => x.textContent);
  ok.querySelector('.opt').click(); ok.querySelector('.send').click(); await wait(900);
  location.hash = '#/p/tree/home'; await wait(500);
  out.warmup_row = document.querySelector('#main .qrow[data-q="warmup"] .pill').textContent;
  out.waiting = [...document.querySelectorAll('#main .tlist .ans b')].map(x => x.textContent);
  out.changes_before = document.querySelector('#home-changes').textContent.includes('新的结论');
  document.querySelector('#home-changes [data-seen]').click(); await wait(900);
  out.changes_after = document.querySelector('#home-changes').textContent.replace(/\\s+/g, ' ').trim();
  const pre = document.createElement('pre'); pre.id = 'clicks'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
})();
<\\/script></body>"""


@unittest.skipUnless(CHROME, "Chromium not installed")
class Tree(unittest.TestCase):
    """The question tree: questions → claim cards → attempts → runs → samples, and the way back up."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.proc, cls.base, cls.log = start_server(REPO, cls.tmp, prepare=make_tree)
        cls.pages = {k: dump(cls.base + v, 4000) for k, v in TREE_ROUTES.items()}

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.log)
        shutil.rmtree(cls.tmp)

    def m(self, key):
        self.assertEqual(self.pages[key][1], [])                              # no JS errors
        return main_html(self.pages[key][0])

    def text(self, key):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", self.m(key))))

    def test_home_starts_with_the_tree(self):
        h = self.m("home")
        self.assertIn('<a class="ptab" href="#/p/tree/tree">问题', h)
        self.assertLess(h.index("问题树"), h.index("等你"))
        self.assertLess(h.index("等你"), h.index("按支线看全部实验"))            # the map by track folds away below
        self.assertIn('<details class="foldmap" id="home-map">', h)
        rows = re.findall(r'data-q="([^"]+)">\s*<div class="m1"><span class="pill t-(\w+)">([^<]+)</span>', h)
        self.assertEqual(rows, [("stable", "other", "没开始"), ("length", "todo", "待确认"), ("warmup", "todo", "待确认")])
        self.assertIn('style="margin-left:22px" data-q="warmup"', h)             # one level down
        self.assertIn("加预热之后准确率更高。", h)                                 # the line to stop at
        self.assertIn('href="#/p/tree/tree/c%3Awarmup-helps">看结论卡 →</a>', h)
        self.assertIn("研究问题</span>怎样让训练更稳？", h)
        t = self.text("home")
        self.assertIn("确认结论 结论「加预热之后准确率更高。」", t)                 # waits for the user, with its own reply box
        self.assertIn("检查没过：样本原文（至少 3 条，含反例）", t)
        self.assertIn('data-id="c:warmup-helps"', h)

    def test_what_changed_since_the_user_last_looked(self):
        h, t = self.m("home"), self.text("home")
        self.assertLess(h.index('id="home-changes"'), h.index("问题树 <span"))
        self.assertIn("还没点过「看过了」", t)
        self.assertIn("新的结论", t)
        self.assertIn("新完成的运行 2", t)
        self.assertIn('<button class="mk" data-seen="home">这些我看过了</button>', h)
        self.assertNotIn("home-changes", self.m("old_home"))

    def test_a_project_without_questions_looks_as_before(self):
        h = self.m("old_home")
        for part in ("问题树", "按支线看全部实验", "foldmap", 'href="#/p/demo/tree"'):
            self.assertNotIn(part, h)
        self.assertIn("项目地图", h)
        self.assertNotIn("qpath", self.m("old_attempt"))
        self.assertIn("这个项目还没有问题树", self.m("old_tree"))

    def test_question_page(self):
        q = self.m("q")
        self.assertIn('<div class="crumbs qpath"><a href="#/p/tree/home">问题树项目</a> <span class="small">›</span> <a href="#/p/tree/tree/q%3Astable">训练开头为什么不稳？</a></div>', q)
        self.assertIn("预热能不能稳住开头？", q)
        self.assertIn('href="#/p/tree/flow/a%3A2026-11-10-warmup?q=warmup"', q)   # down to the attempt, remembering the way
        self.assertIn("检查通过", q)
        root = self.text("root")
        self.assertIn("还没有结论。", root)
        self.assertIn("子问题 2", root)

    def test_claim_card_has_the_numbers_and_the_samples(self):
        c, t = self.m("card"), self.text("card")
        self.assertIn('<span class="pill t-todo">待确认</span> <span class="pill t-ok">检查通过</span>', c)
        self.assertIn("训练开头为什么不稳？", c)                                  # the way back up
        self.assertIn("预热能不能稳住开头？", c)
        nums = re.findall(r'<td class="num">([^<]+)</td>', c)
        self.assertEqual(nums, ["0.7900", "0.8100", "0.7900", "0.8100"])           # the chart's table, then the numbers the text cites: all read from the run records
        self.assertIn('<a class="ref" href="#/p/tree/runs/r1"', c)                # and the text cites them
        self.assertEqual(re.findall(r'<div class="csample"><div class="m1"><span class="pill t-\w+">([^<]+)</span>', c), ["支持", "反例", "拿不准"])
        self.assertEqual(c.count("和运行里的原文一致"), 3)
        self.assertIn('"gold": "a"', c)
        self.assertIn('href="#/p/tree/flow/a%3A2026-11-10-warmup?q=warmup&amp;c=warmup-helps"', c)
        self.assertIn('href="#/p/tree/runs/r2?q=warmup&amp;c=warmup-helps"', c)
        self.assertEqual(re.findall(r'<button class="opt[^"]*" data-opt="([^"]+)"', c), ["确认", "有意见"])
        self.assertEqual(c.count('<li class="ok">'), 7)
        self.assertIn('<span class="k">想回答</span>预热有没有用？', c)            # the attempt has no 所以 yet: not passed off as one
        self.assertIn("别的解释", t)
        self.assertIn("找不到「c:ghost」", self.m("ghost"))

    def test_the_chart_and_its_table_are_the_same_numbers(self):
        c = self.m("card")
        plot = re.search(r'<div class="plot">.*?</svg>', c, re.S).group(0)
        self.assertIn("<b>预热对准确率的影响</b>", plot)
        self.assertIn("纵轴：准确率（越高越好） · 测试集 · 横轴：warmup", plot)
        marks = re.findall(r'<a href="([^"]+)" class="pm" data-runs="([^"]+)"><title>([^<]+)</title>', plot)
        self.assertEqual([(h, r) for h, r, _ in marks], [("#/p/tree/runs/r1?q=warmup&amp;c=warmup-helps", "r1"), ("#/p/tree/runs/r2?q=warmup&amp;c=warmup-helps", "r2")])
        self.assertEqual(marks[0][2], "off（对照组）：0.7900（0.7002–0.8583，95% 区间（按条数算）） · 运行 r1")   # a mark leads to its run and says its number
        self.assertEqual((plot.count('<path class="pbase"'), plot.count('style="fill:var(--s1)"'), plot.count('class="pw"')), (1, 1, 2))   # the control is grey
        self.assertIn("<span><i class=\"pbase\"></i>对照组</span>", plot)
        labels = re.findall(r'<text class="px[^"]*"[^>]*><title>([^<]*)</title>([^<]*)</text>', plot)
        self.assertEqual(labels, [("off（对照）", "off（对照）"), ("on", "on")])        # a control of 0 has no bar: the axis says which it is
        table = re.search(r'<table class="mt plott">.*?</table>', c, re.S).group(0)
        rows = [re.sub(r"<[^>]+>", "|", r) for r in re.findall(r"<tr><td>.*?</tr>", table)]
        self.assertIn("0.7900", rows[0])
        self.assertIn("0.7002–0.8583", rows[0])
        self.assertIn("0.8100", rows[1])
        self.assertIn('<span class="tag2">对照</span>', table)
        self.assertNotIn("```chart", c)                                          # the description itself is not shown as text
        a = self.m("attempt")
        self.assertIn("按运行记录自动画的", a)                                   # an attempt nobody described a chart for
        self.assertIn('<details class="pnums"', a)
        self.assertEqual(len(re.findall(r'class="pm" data-runs="r[12]"', a)), 2)
        self.assertNotIn('class="plot"', self.m("old_home"))

    def test_a_card_that_fails_its_review(self):
        c, t = self.m("thin"), self.text("thin")
        self.assertIn("检查没过 1 项", t)
        self.assertEqual(re.findall(r'<button class="opt[^"]*" data-opt="([^"]+)"', c), ["照样确认", "有意见"])
        self.assertIn("只有 1 条样本，至少 3 条；没有反例；样本 r2 / s9：运行里没留这条，核对不了", t)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt; {{a:2026-11-10-warmup}}", c)   # a sample is text, shown as it is
        self.assertIn("&lt;b&gt;why&lt;/b&gt;", c)
        self.assertNotIn("<img src=x", c)
        self.assertIn("对改之前的版本提过意见：样本太少。卡已经改过，请重新看。", t)   # the old objection no longer counts
        self.assertNotIn("已回复", t)
        self.assertIn("<h2>加 <code>warmup</code> 之后<strong>准确率</strong>更高。 <span", c)   # the title renders the marks
        self.assertNotIn("`", re.search(r"<h2>.*?</h2>", c, re.S).group(0))
        self.assertIn('<a href="#/p/tree/tree/c%3Athin">加 warmup 之后准确率更高。</a>', self.m("home"))   # a link cannot render them: plain text
        self.assertIn("结论「加 warmup 之后准确率更高。」", self.text("todo"))

    def test_the_path_on_attempt_and_run_pages(self):
        a = self.m("attempt")
        self.assertIn('<div class="crumbs qpath"><a href="#/p/tree/home">问题树项目</a>', a)
        self.assertIn('<a href="#/p/tree/tree/q%3Awarmup">预热能不能稳住开头？</a>', a)
        self.assertNotIn("结论：", a.split("</div>")[0])
        via = self.m("attempt_via")
        self.assertIn('<a href="#/p/tree/tree/c%3Awarmup-helps">结论：加预热之后准确率更高。</a>', via)
        r = self.m("run")
        path = re.search(r'<div class="crumbs qpath">(.*?)</div>', r, re.S).group(1)
        self.assertEqual(re.sub(r"<[^>]+>", "", path).split(" › "),
                         ["问题树项目", "训练开头为什么不稳？", "预热能不能稳住开头？", "结论：加预热之后准确率更高。", "预热能否稳住训练", "运行 r2"])

    def test_a_run_page_lets_you_read_its_samples(self):
        r = self.m("run")
        self.assertIn("这次运行留下 3 条，显示第 1–3 条", r)
        self.assertEqual(re.findall(r'data-sbk="gold" data-sbv="(\w)">\w <span class="small">(\d)</span>', r), [("a", "2"), ("b", "1")])   # fields with few values filter
        one = self.m("run_sample")                                                # the way in from a card's sample
        self.assertIn("符合条件的 1 条", one)
        self.assertIn('class="chip on" data-sb="tree|r2" data-sbk="id" data-sbv="s2"', one)
        self.assertEqual(len(re.findall(r"<tr><td>s\d</td>", one)), 1)
        self.assertIn('href="#/p/tree/runs/r2?c=warmup-helps&amp;sid=s2"', self.m("card"))

    def test_a_core_attempt_that_fails_its_review(self):
        a, t = self.m("core"), self.text("core")
        self.assertEqual(re.findall(r'<button class="opt[^"]*" data-opt="([^"]+)"', a), ["照样确认：成功", "照样确认：部分成功", "失败", "放弃"])
        self.assertIn("核心实验的检查没过：一页纸「结果」里的数字都引用运行记录；总体图有误差范围。", t)
        self.assertIn('data-opt="照样确认：成功">照样确认：成功<span class="rec">建议</span>', a)   # the drafted conclusion, behind the gate
        self.assertIn("方案清单 开跑前定的", t)
        plain = self.m("attempt")                                                 # not core: the four choices as before
        self.assertNotIn("照样确认", plain)
        self.assertIn("照样确认：成功", self.m("home"))                             # and in the list of what waits

    def test_cards_wait_on_the_todo_and_today_pages(self):
        self.assertIn("结论「加预热之后准确率更高。」", self.text("todo"))
        self.assertIn('data-id="c:thin"', self.m("todo"))
        o = self.m("overview")
        self.assertIn('href="#/p/tree/tree/c%3Athin">看结论卡再确认 →</a>', o)
        self.assertIn("（检查没过）", o)

    def test_confirming_in_the_page(self):
        tmp = tempfile.mkdtemp()
        try:
            repo = os.path.join(tmp, "repo")
            os.mkdir(repo)
            for part in ("platform", "skill"):
                shutil.copytree(os.path.join(REPO, part), os.path.join(repo, part), ignore=shutil.ignore_patterns("__pycache__"))
            page = os.path.join(repo, "platform", "index.html")
            with open(page, encoding="utf-8") as f:
                text = f.read()
            with open(page, "w", encoding="utf-8") as f:
                f.write(text.replace("</body>", TREE_CLICKS.replace("<\\/script>", "</" + "script>"), 1))
            proc, base, log = start_server(repo, tmp, prepare=make_tree)
            try:
                dom, errors = dump(base + "#/overview", 12000)
            finally:
                stop_server(proc, log)
            with open(os.path.join(tmp, "projects", "tree", "board", "answers.jsonl"), encoding="utf-8") as f:
                rows = [json.loads(l) for l in f]
        finally:
            shutil.rmtree(tmp)
        self.assertEqual(errors, [])
        m = re.search(r'<pre id="clicks">(.*?)</pre>', dom, re.S)
        self.assertTrue(m, "click script did not finish")
        out = json.loads(html.unescape(m.group(1)))
        self.assertEqual(out["options"], ["照样确认", "有意见"])
        self.assertIn("要写下你的原话", out["refused"])                           # the server's answer, shown in the box
        self.assertIn("照样确认 照样确认：样本我另外看过", out["said"])
        self.assertEqual(out["ok_options"], ["确认", "有意见"])
        self.assertEqual((out["length_row"], out["warmup_row"]), ("已回答", "已回答"))   # counted at once
        self.assertEqual(sorted(out["waiting"]), ["照样确认", "确认"])
        self.assertTrue(out["changes_before"])
        self.assertIn("没有新的结论、过期的结论或新完成的运行。", out["changes_after"])     # pressed: counted from now on
        self.assertIn("点过「看过了」", out["changes_after"])
        self.assertEqual([(r["id"], r["answer"], r.get("override"), r.get("failed")) for r in rows[1:]],
                         [("c:thin", "确认", True, ["samples"]), ("c:warmup-helps", "确认", None, None)])
        self.assertTrue(all(len(r["digest"]) == 64 for r in rows))



def make_archive(root):
    """Two copies of a project that moved from v0 to v1 (its confirmed card went out of date): in "arch" the
    user has set v0 aside, in "kept" not."""
    sys.path.insert(0, os.path.join(REPO, "skill", "research-board", "scripts"))
    import projects
    treefix.set_aside(treefix.make_versioned(root, "arch", scan=projects.scan_project), "v0")
    treefix.make_versioned(root, "kept", scan=projects.scan_project)


ARCHIVE_ROUTES = {"docs": "#/p/arch/docs", "doc": "#/p/arch/docs/old-report.md", "tree": "#/p/arch/tree", "card": "#/p/arch/tree/c:warmup-helps",
                  "home": "#/p/arch/home", "v0": "#/p/arch/flow/v:v0", "v1": "#/p/arch/flow/v:v1", "overview": "#/overview",
                  "kept_docs": "#/p/kept/docs", "kept_tree": "#/p/kept/tree", "kept_card": "#/p/kept/tree/c:warmup-helps", "kept_v0": "#/p/kept/flow/v:v0"}
ARCHIVE_CLICKS = """<script>
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const out = {};
  await wait(1500);
  location.hash = '#/p/kept/flow/v:v0'; await wait(700);
  const b = document.querySelector('#main [data-vmark]');
  out.before = [b.textContent, [...document.querySelectorAll('#main h2 .pill')].map(x => x.textContent)];
  b.click(); await wait(1200);
  const b2 = document.querySelector('#main [data-vmark]');
  out.after = [b2.textContent, [...document.querySelectorAll('#main h2 .pill')].map(x => x.textContent)];
  location.hash = '#/p/kept/docs'; await wait(700);
  out.folded = [...document.querySelectorAll('#main details.fold > summary')].map(x => x.textContent.replace(/\\s+/g, ' ').trim());
  location.hash = '#/p/kept/flow/v:v0'; await wait(700);
  document.querySelector('#main [data-vmark]').click(); await wait(1200);
  out.back = document.querySelector('#main [data-vmark]').textContent;
  const pre = document.createElement('pre'); pre.id = 'clicks'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
})();
<\\/script></body>"""


@unittest.skipUnless(CHROME, "Chromium not installed")
class Archive(unittest.TestCase):
    """版本存档: the records of a version the user set aside are folded away and no longer asked about."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.proc, cls.base, cls.log = start_server(REPO, cls.tmp, prepare=make_archive)
        cls.pages = {k: dump(cls.base + v, 4000) for k, v in ARCHIVE_ROUTES.items()}

    @classmethod
    def tearDownClass(cls):
        stop_server(cls.proc, cls.log)
        shutil.rmtree(cls.tmp)

    def m(self, key):
        self.assertEqual(self.pages[key][1], [])                              # no JS errors
        return main_html(self.pages[key][0])

    def text(self, key):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", self.m(key))))

    def folds(self, key):
        """{summary text: titles of the documents folded under it}"""
        return {re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", head)).strip(): re.findall(r'<span class="name">([^<]+)</span>', body)
                for head, body in re.findall(r'<details class="fold"[^>]*>\s*<summary>(.*?)</summary>(.*?)</details>', self.m(key), re.S)}

    def test_documents_are_folded_by_version_and_by_their_own_status(self):
        self.assertEqual(self.folds("docs"), {"v0 存档 2 篇 · 这个版本已存档": ["任务里的说明", "旧报告"],   # the whole project first, then by the flow
                                              "过期的文档 1 篇 · 会话标了 status: 过期": ["单独过期的"]})
        d = self.m("docs")
        shown = d[:d.index('<details class="fold"')]
        self.assertIn("一直在用的综述", shown)                                   # a document of the whole project stays where it was
        self.assertNotIn("旧报告", shown)
        self.assertIn('<span class="tag2 arch">v0 存档</span>', d)
        self.assertIn('<span class="tag2 arch">过期</span>', d)
        self.assertNotIn(' open', re.search(r'<details class="fold"[^>]*>', d).group(0))   # folded until asked for
        self.assertIn(">文档<span class=\"cnt\">1 未看 / 4</span>", d)            # what is set aside is not counted as unread
        self.assertEqual(self.folds("kept_docs"), {"过期的文档 1 篇 · 会话标了 status: 过期": ["单独过期的"]})   # v0 not set aside: only the one marked
        self.assertIn(">文档<span class=\"cnt\">3 未看 / 4</span>", self.m("kept_docs"))

    def test_a_folded_document_still_opens_by_its_link(self):
        d = self.m("doc")
        self.assertIn('<details class="fold" id="docs-fold-v-v0" open="">', d)   # its group opens by itself
        self.assertIn("<h2>旧报告", d)
        self.assertIn("这篇属于已存档的版本", self.text("doc"))

    def test_the_stale_card_of_an_archived_version_is_not_brought_up(self):
        self.assertIn("过期（v0 存档）", self.text("card"))
        for key in ("card", "tree", "home"):
            self.assertNotIn("待复核", self.text(key))
        self.assertNotIn('<span class="pill t-part">过期</span>', self.m("tree"))   # the question is 存档, not 过期
        self.assertIn("这个版本已存档：下面的变化留作记录，不用新写一张卡取代它", self.text("card"))   # the reasons are still there to read
        self.assertIn("和依据里的 r2 配置相同", self.text("card"))
        o = self.m("overview")
        self.assertEqual(len(re.findall(r'<span class="pill t-part">结论过期</span>', o)), 1)   # today: the project that kept v0, not the one that archived it
        self.assertIn("过期，待复核", self.text("kept_card"))                      # without the mark, as before
        self.assertNotIn("v0 存档", self.text("kept_card"))

    def test_the_tree_folds_the_questions_of_an_archived_version(self):
        t = self.m("tree")
        block = re.search(r'<details class="mpart" id="qtree-arch-v0">(.*?)</details>', t, re.S).group(1)
        self.assertIn("v0 存档", block)
        self.assertEqual(re.findall(r'data-q="([^"]+)"', block), ["stable", "length", "warmup"])
        self.assertEqual(re.findall(r'data-q="([^"]+)"', t.replace(block, "")), [])           # nothing of v0 outside the fold
        self.assertIn('<span class="pill t-other">存档</span>', block)
        self.assertEqual(re.findall(r'<details class="mpart" id="qtree-arch-[^"]*"', self.m("kept_tree")), [])
        self.assertIn('<span class="pill t-part">过期</span>', self.m("kept_tree"))

    def test_the_version_page_has_the_switch(self):
        v0, v1, kept = self.m("v0"), self.m("v1"), self.m("kept_v0")
        self.assertIn('<span class="pill t-other">已存档</span>', v0)
        self.assertIn('data-vmark="" data-version="v0">取消版本存档</button>', v0)
        self.assertIn('data-vmark="存档" data-version="v0">存档这个版本</button>', kept)
        self.assertNotIn("data-vmark", v1)                                       # the current version cannot be set aside
        self.assertIn("当前版本不能存档", self.text("v1"))
        self.assertIn("不影响项目和对话，也不改任何记录", self.text("kept_v0"))

    def test_setting_aside_and_taking_back_in_the_page(self):
        tmp = tempfile.mkdtemp()
        try:
            repo = os.path.join(tmp, "repo")
            os.mkdir(repo)
            for part in ("platform", "skill"):
                shutil.copytree(os.path.join(REPO, part), os.path.join(repo, part), ignore=shutil.ignore_patterns("__pycache__"))
            page = os.path.join(repo, "platform", "index.html")
            with open(page, encoding="utf-8") as f:
                text = f.read()
            with open(page, "w", encoding="utf-8") as f:
                f.write(text.replace("</body>", ARCHIVE_CLICKS.replace("<\\/script>", "</" + "script>"), 1))
            proc, base, log = start_server(repo, tmp, prepare=make_archive)
            try:
                dom, errors = dump(base + "#/overview", 14000)
            finally:
                stop_server(proc, log)
            board = os.path.join(tmp, "projects", "kept", "board")
            with open(os.path.join(board, "marks.jsonl"), encoding="utf-8") as f:
                rows = [json.loads(l) for l in f]
            with open(os.path.join(board, "project.json"), encoding="utf-8") as f:
                project = json.load(f)
        finally:
            shutil.rmtree(tmp)
        self.assertEqual(errors, [])
        m = re.search(r'<pre id="clicks">(.*?)</pre>', dom, re.S)
        self.assertTrue(m, "click script did not finish")
        out = json.loads(html.unescape(m.group(1)))
        self.assertEqual(out["before"], ["存档这个版本", []])
        self.assertEqual(out["after"], ["取消版本存档", ["已存档"]])
        self.assertIn("v0 存档 2 篇 · 这个版本已存档", out["folded"])
        self.assertEqual(out["back"], "存档这个版本")
        self.assertEqual([(r["version"], r["mark"], r["by"]) for r in rows], [("v0", "存档", "console"), ("v0", None, "console")])
        self.assertEqual((project["status"], project["current_version"]), ("进行中", "v1"))   # the project itself is untouched


if __name__ == "__main__":
    unittest.main()
