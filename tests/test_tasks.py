"""Task sessions and the reply dispatcher (boardtool.py task-start / dispatch). tmux is faked; git is real.
Run: python3 -m unittest -v"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"))
import boardtool as T  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True, capture_output=True)


class FakeTmux:
    """Stands in for tmux; every other command runs for real."""

    def __init__(self, sessions=()):
        self.sessions, self.started = list(sessions), []

    def __call__(self, cmd, **kw):
        if cmd[0] != "tmux":
            return subprocess.run(cmd, **kw)
        if cmd[1] == "list-sessions":
            return subprocess.CompletedProcess(cmd, 0, "\n".join(self.sessions) + "\n", "")
        if cmd[1] == "new-session":
            name = cmd[cmd.index("-s") + 1]
            self.sessions.append(name)
            self.started.append({"name": name, "dir": cmd[cmd.index("-c") + 1], "shell": cmd[-1]})
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[1] == "kill-session":
            name = cmd[-1].lstrip("=")
            if name in self.sessions:
                self.sessions.remove(name)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 1, "", "no session")
        raise AssertionError(cmd)


class Base(unittest.TestCase):
    def setUp(self):
        # the same results whether the tests run in a task session or not
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in (T.TASK_ENV, T.SESSION_ENV):
            os.environ.pop(k, None)
        self.tmp = tempfile.mkdtemp()
        state = mock.patch.object(T, "STATE_HOME", os.path.join(self.tmp, "state-home"))  # taking a card writes a snapshot
        state.start()
        self.addCleanup(state.stop)
        self.root = os.path.join(self.tmp, "root")
        self.proj = os.path.join(self.root, "proj")
        self.board = os.path.join(self.proj, "board")
        os.makedirs(os.path.join(self.board, "tasks"))
        with open(os.path.join(self.board, "project.json"), "w") as f:
            json.dump({"title": "p"}, f)
        self.card("code-a", "执行", "待开始", scope="[src/]")
        self.card("code-b", "调试", "待开始", scope="[src/]")
        self.card("write", "写作", "待开始")
        self.card("done", "写作", "完成")
        git(self.proj, "init", "-q")
        git(self.proj, "add", ".")
        git(self.proj, "commit", "-q", "-m", "x")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def card(self, tid, kind, status, scope=None, sessions=None, board=None):
        with open(os.path.join(board or self.board, "tasks", tid + ".md"), "w") as f:
            f.write("---\nid: %s\ntitle: %s\nkind: %s\nstatus: %s\n%s%s---\n## 要做什么\nx\n" % (
                tid, tid, kind, status, "scope: %s\n" % scope if scope else "", "sessions: [%s]\n" % sessions if sessions else ""))


class TaskStart(Base):
    def test_code_task_gets_a_worktree_and_a_named_session(self):
        tm = FakeTmux()
        x = T.task_start(self.root, "proj", "code-a", run=tm, live=[])
        wt = os.path.join(self.proj, ".worktrees", "code-a")
        self.assertEqual((x["session"], x["worktree"], x["name"]), ("task-proj-code-a", wt, "proj·code-a"))
        self.assertTrue(os.path.isfile(os.path.join(wt, ".git")))                     # a real git worktree
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=wt, capture_output=True, text=True).stdout.strip()
        self.assertEqual(branch, "task/code-a")
        st = subprocess.run(["git", "status", "--porcelain"], cwd=self.proj, capture_output=True, text=True).stdout
        self.assertEqual(st, "")                                                       # the main checkout stays clean
        s = tm.started[0]
        self.assertEqual(s["dir"], wt)
        self.assertIn("'--remote-control' 'proj·code-a'", s["shell"])
        self.assertIn("unset ANTHROPIC_API_KEY", s["shell"])
        self.assertIn("记录一律写到项目主目录的 %s" % self.board, s["shell"])

    def test_writing_task_runs_in_the_project(self):
        tm = FakeTmux()
        x = T.task_start(self.root, "proj", "write", run=tm, live=[])
        self.assertEqual((x["dir"], x["worktree"]), (self.proj, None))
        self.assertNotIn("worktree", tm.started[0]["shell"])

    def test_limits(self):
        tm = FakeTmux()
        T.task_start(self.root, "proj", "code-a", run=tm, live=[])
        with self.assertRaisesRegex(T.TaskError, "已经在运行"):
            T.task_start(self.root, "proj", "code-a", run=tm, live=[])
        with self.assertRaisesRegex(T.TaskError, "同一个项目同时只做一张改代码的卡"):
            T.task_start(self.root, "proj", "code-b", run=tm, live=[])
        T.task_start(self.root, "proj", "write", run=tm, live=[])                                # writing can run beside it
        with self.assertRaisesRegex(T.TaskError, "只有 待开始 / 可以继续 / 进行中 的卡能开工"):
            T.task_start(self.root, "proj", "done", run=tm, live=[])
        with self.assertRaisesRegex(T.TaskError, "没有任务卡"):
            T.task_start(self.root, "proj", "ghost", run=tm, live=[])
        full = FakeTmux(["task-proj-old1", "task-proj-old2", "reply-proj", "task-proj-old3", "task-x-1", "gpuboard"])   # sessions whose cards are gone still count
        with self.assertRaisesRegex(T.TaskError, "这个项目已经有 4 个任务会话在运行（每个项目上限 4）：reply-proj、task-proj-old1、task-proj-old2、task-proj-old3。"):
            T.task_start(self.root, "proj", "write", run=full, live=[])
        elsewhere = FakeTmux(["task-x-1", "task-y-2", "reply-z", "task-w-3", "task-x-5", "gpuboard"])   # other projects, or none: not this project's
        T.task_start(self.root, "proj", "write", run=elsewhere, live=[])
        self.assertEqual(T.task_stop("proj", "write", run=tm), "task-proj-write")
        with self.assertRaises(T.TaskError):
            T.task_stop("proj", "write", run=tm)


class TaskBegin(Base):
    """board task-begin: a conversation the user opened in the project's folder in the App takes a card
    (agreed 2026-11-24, cases 1-8)."""
    ME, OTHER = "11111111-0000-0000-0000-00000000000a", "22222222-0000-0000-0000-00000000000b"

    def live(self, *sids, name=None):
        return [{"sessionId": s, "name": name or s[:8], "cwd": self.proj} for s in sids]

    def begin(self, task, live=(), session_id=ME, tmux=()):
        return T.task_begin(self.root, "proj", task, session_id=session_id, live=list(live), run=FakeTmux(tmux))

    def test_1_code_card_gets_a_worktree(self):
        x = self.begin("code-a")
        wt = os.path.join(self.proj, ".worktrees", "code-a")
        self.assertEqual((x["workdir"], x["worktree"]), (wt, wt))
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=wt, capture_output=True, text=True).stdout.strip()
        self.assertEqual(branch, "task/code-a")
        self.assertIn("把本会话 id「%s」加进任务卡的 sessions" % self.ME, x["steps"])
        self.assertIn("worktree（%s，分支 task/code-a）" % wt, x["steps"])
        self.assertIn("这个对话开在项目主目录", x["steps"])                     # it must work in the worktree path
        self.assertIn("记录一律写到项目主目录的 %s" % self.board, x["steps"])

    def test_2_writing_card_works_in_the_project(self):
        x = self.begin("write")
        self.assertEqual((x["workdir"], x["worktree"]), (self.proj, None))
        self.assertNotIn("worktree", x["steps"])
        self.assertFalse(os.path.exists(os.path.join(self.proj, ".worktrees", "write")))

    def test_3_finished_card_is_refused(self):
        with self.assertRaisesRegex(T.TaskError, "只有 待开始 / 可以继续 / 进行中 的卡能开工"):
            self.begin("done")
        with self.assertRaisesRegex(T.TaskError, "没有任务卡"):
            self.begin("ghost")

    def test_4_one_code_card_per_project(self):
        self.card("code-b", "调试", "进行中", scope="[src/]", sessions=self.OTHER)
        with self.assertRaisesRegex(T.TaskError, "同一个项目同时只做一张改代码的卡"):
            self.begin("code-a", live=self.live(self.OTHER))
        self.begin("write", live=self.live(self.OTHER))                           # writing can run beside it
        self.begin("code-a", live=[])                                             # that conversation is gone

    def other_project(self, name):
        board = os.path.join(self.root, name, "board")
        os.makedirs(os.path.join(board, "tasks"))
        with open(os.path.join(board, "project.json"), "w") as f:
            json.dump({"title": name}, f)
        return board

    def test_5_limit_counts_every_kind_of_session_once(self):
        q = self.other_project("q")
        s1, s2 = "33333333-0000-0000-0000-000000000001", "33333333-0000-0000-0000-000000000002"
        self.card("q1", "分析", "进行中", sessions=s1, board=q)
        self.card("q2", "分析", "进行中", sessions=s2, board=q)
        self.card("q3", "分析", "完成", sessions=self.OTHER, board=q)                  # finished: its idle conversation does not count
        self.card("q4", "分析", "待开始", board=q)
        self.card("write", "写作", "进行中")
        tmux = ["task-proj-write", "reply-q", "task-q-old"]
        live = self.live(s1, s2, self.OTHER) + self.live("44444444-0000-0000-0000-000000000004", name="proj·write")  # task-start's session, seen twice
        busy = T.busy_tasks(self.root, tmux, live)
        self.assertEqual(sorted(busy), ["reply-q", "task-proj-write", "task-q-old", "task-q-q1", "task-q-q2"])
        cards, projects = T._task_cards(self.root), ["proj", "q"]
        self.assertEqual(T.busy_in(busy, "q", cards, projects), ["reply-q", "task-q-old", "task-q-q1", "task-q-q2"])   # every kind, once
        self.assertEqual(T.busy_in(busy, "proj", cards, projects), ["task-proj-write"])
        with self.assertRaisesRegex(T.TaskError, "这个项目已经有 4 个任务会话在运行（每个项目上限 4）：reply-q、task-q-old、task-q-q1、task-q-q2。"):
            T.task_begin(self.root, "q", "q4", session_id=self.ME, live=live, run=FakeTmux(tmux))
        with self.assertRaisesRegex(T.TaskError, "这个项目已经有 4 个任务会话在运行"):   # task-start counts the same way
            T.task_start(self.root, "q", "q4", run=FakeTmux(tmux), live=live)
        self.begin("code-a", live=live, tmux=tmux)                                      # q is full; proj has one and goes on
        T.task_begin(self.root, "q", "q4", session_id=self.ME, live=[x for x in live if x["sessionId"] != s2], run=FakeTmux(tmux))

    def test_5b_projects_whose_names_start_alike(self):
        lab, wt = self.other_project("lab"), self.other_project("lab-wt")
        self.card("x", "执行", "进行中", scope="[src/]", board=wt)
        self.card("wt-y", "写作", "待开始", board=lab)
        self.card("code", "执行", "待开始", board=lab)
        cards, projects = T._task_cards(self.root), ["lab", "lab-wt", "proj"]
        P = lambda key: T.session_project(key, cards, projects)
        self.assertEqual(P("task-lab-wt-x"), "lab-wt")                                  # the card says whose it is
        self.assertEqual(P("task-lab-wt-y"), "lab")                                     # lab's card "wt-y", not a card of lab-wt
        self.assertEqual(P("task-lab-wt-gone"), "lab-wt")                               # no card: the longest project name
        self.assertEqual((P("reply-lab"), P("reply-lab-wt")), ("lab", "lab-wt"))
        self.assertEqual((P("task-nowhere-x"), P("reply-nowhere"), P("gpuboard")), (None, None, None))
        busy = T.busy_tasks(self.root, ["task-lab-wt-x", "task-nowhere-x", "reply-nowhere"], [])
        self.assertEqual((T.busy_in(busy, "lab", cards, projects), T.busy_in(busy, "lab-wt", cards, projects)), ([], ["task-lab-wt-x"]))
        self.assertEqual(sum(len(T.busy_in(busy, p, cards, projects)) for p in projects), 1)   # a session of no known project counts nowhere
        for init in (lab,):
            git(os.path.dirname(init), "init", "-q")
            git(os.path.dirname(init), "add", ".")
            git(os.path.dirname(init), "commit", "-q", "-m", "x")
        x = T.task_start(self.root, "lab", "code", run=FakeTmux(["task-lab-wt-x"]), live=[])   # lab-wt's code card is not lab's
        self.assertEqual(x["session"], "task-lab-code")

    def test_6_a_card_has_one_conversation(self):
        self.card("write", "写作", "进行中", sessions=self.OTHER)
        with self.assertRaisesRegex(T.TaskError, "这张卡已经有对话在做"):
            self.begin("write", live=self.live(self.OTHER, self.ME))
        self.card("write", "写作", "进行中", sessions=self.ME)
        self.begin("write", live=self.live(self.ME))                              # the same conversation again is fine
        self.card("write", "写作", "可以继续", sessions=self.OTHER)
        self.begin("write", live=self.live(self.OTHER))                           # nobody works on it now: a new conversation may

    def test_7_facts_pack_knows_the_conversation(self):
        text = T.brief(self.proj, session_id=self.ME)
        self.assertIn("本会话 id：%s" % self.ME, text)
        self.assertIn("用户说「做 <任务 id>」：这个对话就是那张卡的任务会话。先运行 %s task-begin <任务 id> --session %s" % (T.BOARD, self.ME), text)
        text = T.brief(self.proj)
        self.assertNotIn("本会话 id", text)
        self.assertIn("先运行 %s task-begin <任务 id>，" % T.BOARD, text)
        cfg = os.path.join(self.tmp, "config.json")
        with open(cfg, "w") as f:
            json.dump({"projects_root": self.root, "servers": []}, f)
        p = subprocess.run([sys.executable, os.path.join(os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"), "boardtool.py"), "brief", "--hook"],
                           input=json.dumps({"cwd": self.proj, "session_id": self.ME}), capture_output=True, text=True,
                           env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg), timeout=20)
        self.assertIn("本会话 id：%s" % self.ME, p.stdout)                          # the SessionStart hook passes it on

    def test_8_command_line(self):
        cfg = os.path.join(self.tmp, "config.json")
        with open(cfg, "w") as f:   # the command line counts this machine's real task sessions: a limit they cannot reach
            json.dump({"projects_root": self.root, "servers": [], "max_task_sessions": 99}, f)
        def cli(*args, cwd=self.proj):
            return subprocess.run([sys.executable, os.path.join(os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"), "boardtool.py"), "task-begin", *args],
                                  cwd=cwd, capture_output=True, text=True, timeout=60,
                                  env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg, HOME=self.tmp))   # its snapshot stays in tmp
        p = cli("write", "--session", self.ME, cwd=os.path.join(self.board, "tasks"))     # anywhere inside the project
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("可以开工：write（写作）", p.stdout)
        self.assertIn("把本会话 id「%s」加进任务卡的 sessions" % self.ME, p.stdout)
        p = cli("done")
        self.assertEqual(p.returncode, 1)
        self.assertIn("board: 任务卡的状态是「完成」", p.stderr)
        p = cli("write", cwd=self.tmp)
        self.assertEqual(p.returncode, 1)
        self.assertIn("不在任何项目里", p.stderr)


class Nesting(Base):
    """11-25 item 2: sessions are at most three levels deep (project session -> task session -> subagents)."""
    ME, OTHER = "11111111-0000-0000-0000-00000000000a", "22222222-0000-0000-0000-00000000000b"

    def test_a_started_task_session_cannot_start_another(self):
        with self.assertRaises(T.TaskError) as cm:
            T.task_start(self.root, "proj", "write", run=FakeTmux(), live=[], env={T.TASK_ENV: "proj/code-a"})
        self.assertEqual(str(cm.exception), "任务会话不能再开任务会话：本会话在做 proj 的任务卡 code-a。需要另开一张卡的事，"
                                            "写进本卡交接的「下一步」或留一条待办，由项目会话或用户来开。")

    def test_a_conversation_holding_a_card_cannot_either(self):
        for status in ("进行中", "等运行", "等你", "可以继续"):
            self.card("code-a", "执行", status, scope="[src/]", sessions=self.ME)
            with self.assertRaisesRegex(T.TaskError, "^任务会话不能再开任务会话：本会话在做 proj 的任务卡 code-a。"):
                T.task_start(self.root, "proj", "write", run=FakeTmux(), live=[], env={T.SESSION_ENV: self.ME})
        self.card("code-a", "执行", "完成", scope="[src/]", sessions=self.ME)        # its card is done: no longer a task session
        T.task_start(self.root, "proj", "write", run=FakeTmux(), live=[], env={T.SESSION_ENV: self.ME})

    def test_project_sessions_and_the_dispatcher_still_can(self):
        self.card("code-a", "执行", "进行中", scope="[src/]", sessions=self.OTHER)
        tm = FakeTmux()
        T.task_start(self.root, "proj", "write", run=tm, live=[], env={T.SESSION_ENV: self.ME})   # a project session
        self.card("code-b", "调试", "待开始", scope="[src/]")
        self.card("report", "写作", "待开始")
        T.task_start(self.root, "proj", "report", run=tm, live=[], env={})                      # cron: no session at all
        self.assertEqual([x["name"] for x in tm.started], ["task-proj-write", "task-proj-report"])

    def test_the_started_session_knows_its_card(self):
        tm = FakeTmux()
        T.task_start(self.root, "proj", "write", run=tm, live=[], env={})
        shell = tm.started[0]["shell"]
        self.assertTrue(shell.startswith("unset ANTHROPIC_API_KEY; "))
        head = shell.split("; exec ", 1)[0]                                  # what runs before claude starts
        p = subprocess.run(["bash", "-c", head + "; printenv RESEARCH_BOARD_TASK"], capture_output=True, text=True)
        self.assertEqual(p.stdout, "proj/write\n")

    def test_one_card_per_conversation(self):
        self.card("write", "写作", "进行中", sessions=self.ME)
        with self.assertRaises(T.TaskError) as cm:
            T.task_begin(self.root, "proj", "code-a", session_id=self.ME, live=[], run=FakeTmux(), env={})
        self.assertEqual(str(cm.exception), "本会话已经在做任务卡 write，一个会话只做一张卡。要做 code-a，请用户另开一个对话说「做 code-a」。")
        T.task_begin(self.root, "proj", "write", session_id=self.ME, live=[], run=FakeTmux(), env={})   # its own card again
        with self.assertRaisesRegex(T.TaskError, "^本会话已经在做任务卡 write"):                    # a started session too
            T.task_begin(self.root, "proj", "code-a", live=[], run=FakeTmux(), env={T.TASK_ENV: "proj/write"})
        T.task_begin(self.root, "proj", "code-a", session_id=self.OTHER, live=[], run=FakeTmux(), env={})

    def test_command_line_reads_the_environment(self):
        self.card("write", "写作", "进行中", sessions=self.ME)
        cfg = os.path.join(self.tmp, "config.json")
        with open(cfg, "w") as f:
            json.dump({"projects_root": self.root, "servers": []}, f)
        script = os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts", "boardtool.py")
        p = subprocess.run([sys.executable, script, "task-start", "proj", "code-a"], capture_output=True, text=True,
                           env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg, CLAUDE_CODE_SESSION_ID=self.ME), timeout=60)
        self.assertEqual(p.returncode, 1)
        self.assertIn("board: 任务会话不能再开任务会话：本会话在做 proj 的任务卡 write。", p.stderr)


class Relay(Base):
    """T5.10: cards marked start: auto start once all their after-cards are done, within the limit."""

    def auto(self, tid, after, status="待开始"):
        with open(os.path.join(self.board, "tasks", tid + ".md"), "w") as f:
            f.write("---\nid: %s\ntitle: %s\nkind: 写作\nstatus: %s\nstart: auto\nafter: [%s]\n---\n## 要做什么\nx\n" % (tid, tid, status, after))

    def test_starts_when_all_after_cards_are_done(self):
        self.auto("next", "done, write")
        tm = FakeTmux()
        self.assertEqual(T.relay(self.root, run=tm, live=[]), [])                          # write is still 待开始
        self.card("write", "写作", "完成")
        self.assertEqual(T.relay(self.root, run=tm, live=[]), [{"project": "proj", "task": "next", "session": "task-proj-next"}])
        self.assertEqual(T.relay(self.root, run=tm, live=[]), [])                          # its session runs: not again
        self.assertEqual([x["name"] for x in tm.started], ["task-proj-next"])

    def test_only_cards_marked_auto_and_waiting(self):
        self.card("write", "写作", "完成")
        self.card("plain", "写作", "待开始")                                              # no start: auto
        self.auto("going", "write", status="进行中")
        tm = FakeTmux()
        self.assertEqual(T.relay(self.root, run=tm, live=[]), [])
        self.assertEqual(tm.started, [])

    def test_the_limit_holds(self):
        self.card("write", "写作", "完成")
        self.auto("next", "write")
        full = FakeTmux(["task-proj-a", "task-proj-b", "task-proj-c", "reply-proj"])
        [x] = T.relay(self.root, run=full, live=[])
        self.assertIn("这个项目已经有 4 个任务会话在运行（每个项目上限 4）", x["error"])
        self.assertEqual(len(full.started), 0)
        elsewhere = FakeTmux(["task-a-1", "task-b-2", "task-c-3", "reply-d"])           # full somewhere else: not here
        self.assertEqual([x.get("session") for x in T.relay(self.root, run=elsewhere, live=[])], ["task-proj-next"])


class EntrySessions(Base):
    """board entry-sessions: who else is in the project, before its standing entry is closed (2026-12-07: an
    entry was closed under two conversations that were working)."""
    ME = "11111111-0000-0000-0000-00000000000a"

    def row(self, sid, name, cwd, status="idle"):
        return {"sessionId": sid, "name": name, "cwd": cwd, "status": status, "kind": "interactive", "pid": 1}

    def test_who_else_is_in_the_project(self):
        other = os.path.join(self.root, "proj-two")
        os.makedirs(os.path.join(other, "board"))
        with open(os.path.join(other, "board", "project.json"), "w") as f:
            json.dump({"title": "two"}, f)
        wt = os.path.join(self.proj, ".worktrees", "code-a")
        os.makedirs(wt)
        self.card("write", "写作", "进行中", sessions="proj-b2")
        live = [self.row(self.ME, "proj-me", self.proj), self.row("b" * 8 + "-2", "proj-b2", self.proj, "busy"),
                self.row("c" * 8 + "-3", "smoke", wt), self.row("d" * 8 + "-4", "two-1", other), self.row("e" * 8 + "-5", "desk", self.tmp)]
        rows = T.entry_sessions(self.root, "proj", live, me=self.ME)
        self.assertEqual([(e["name"], e["status"], e["task"]) for e in rows], [("proj-b2", "busy", "write"), ("smoke", "idle", None)])   # the worktree too; not proj-two, not me
        text = T.entry_sessions_text("proj", rows, self.ME)
        self.assertIn("还有 2 个对话在运行，常驻入口不要关", text)
        self.assertIn("「proj-b2」（bbbbbbbb，正在干活）在做任务卡 write", text)
        self.assertIn("「smoke」（cccccccc，闲着）没有挂在进行中的任务卡上，目录 %s" % os.path.realpath(wt), text)
        self.assertIn("写一条待办问用户", text)
        self.assertEqual([e["name"] for e in T.entry_sessions(self.root, "proj", live)], ["proj-b2", "proj-me", "smoke"])   # who is asking is not known: everyone
        self.assertIn("可能包含本会话", T.entry_sessions_text("proj", rows))
        alone = T.entry_sessions(self.root, "proj", [live[0], live[3], live[4]], me=self.ME)
        self.assertEqual(alone, [])
        text = T.entry_sessions_text("proj", alone, self.ME)
        self.assertIn("没有别的对话在运行（本会话除外）", text)
        self.assertIn("不要在后台延时关", text)

    def test_not_being_able_to_tell_is_not_nobody(self):
        with self.assertRaisesRegex(T.TaskError, "不能当成「没有别的对话」"):
            T.entry_sessions(self.root, "proj", None, me=self.ME)
        cfg = os.path.join(self.tmp, "config.json")
        with open(cfg, "w") as f:   # a claude that cannot list sessions: the command fails instead of saying "nobody"
            json.dump({"projects_root": self.root, "servers": [], "claude_bin": "/bin/false"}, f)
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts", "boardtool.py"), "entry-sessions"],
                           cwd=self.proj, capture_output=True, text=True, timeout=60, env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg, HOME=self.tmp))
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertIn("读不到本机的会话列表", p.stderr)
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts", "boardtool.py"), "entry-sessions", self.tmp],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, RESEARCH_BOARD_CONFIG=cfg, HOME=self.tmp))
        self.assertEqual(p.returncode, 1)
        self.assertIn("不在任何项目里", p.stderr)


class Dispatch(Base):
    def answer(self, rid, mode=None, at="2026-11-24T01:00:00Z"):
        with open(os.path.join(self.board, "answers.jsonl"), "a") as f:
            f.write(json.dumps({"id": rid, "answer": "好", "text": "", "at": at, **({"mode": mode} if mode else {})}) + "\n")

    def test_only_direct_replies_once(self):
        with open(os.path.join(self.board, "todos.jsonl"), "w") as f:
            for i in ("t1", "t2", "t3"):
                f.write(json.dumps({"id": i, "text": "问题 " + i, "done": None}) + "\n")
        self.answer("t1", "直接处理")
        self.answer("t2")                                                              # waits for 处理回复
        state = os.path.join(self.tmp, "state", "dispatch.json")
        tm = FakeTmux()
        got = T.dispatch(self.root, state, 0, run=tm, live=[])
        self.assertEqual(got, [{"project": "proj", "replies": ["t1"]}])
        self.assertEqual(tm.started[0]["name"], "reply-proj")
        self.assertIn("'-p' '--permission-mode' 'auto'", tm.started[0]["shell"])
        self.assertIn("这几条：t1", tm.started[0]["shell"])
        tm.sessions.clear()                                                            # that session finished
        self.assertEqual(T.dispatch(self.root, state, 300, run=tm, live=[]), [])               # taken once
        self.answer("t1", "直接处理", at="2026-11-24T02:00:00Z")                         # the user changed the reply
        self.answer("t3", "直接处理")
        self.assertEqual(T.dispatch(self.root, state, 600, run=tm, live=[])[0]["replies"], ["t1", "t3"])
        self.answer("t2", "直接处理", at="2026-11-24T03:00:00Z")
        self.assertEqual(T.dispatch(self.root, state, 900, run=tm, live=[]), [])               # reply-proj still running

    def test_dry_run_and_limit(self):
        with open(os.path.join(self.board, "todos.jsonl"), "w") as f:
            f.write(json.dumps({"id": "t1", "text": "q", "done": None}) + "\n")
        self.answer("t1", "直接处理")
        state = os.path.join(self.tmp, "state", "dispatch.json")
        full = FakeTmux(["task-proj-1", "task-proj-2", "task-proj-3", "task-proj-4"])
        self.assertEqual(T.dispatch(self.root, state, 0, run=full, live=[]), [])                # this project is at its limit
        tm = FakeTmux()
        self.assertEqual(len(T.dispatch(self.root, state, 0, run=tm, dry_run=True, live=[])), 1)
        self.assertEqual(tm.started, [])
        elsewhere = FakeTmux(["task-a-1", "task-b-2", "task-c-3", "task-d-4"])           # other projects' sessions do not hold it back
        self.assertEqual(len(T.dispatch(self.root, state, 0, run=elsewhere, dry_run=True, live=[])), 1)

    def test_a_full_project_does_not_stop_the_others(self):
        aa = os.path.join(self.root, "aa", "board")                                     # sorts before proj, and is full
        os.makedirs(aa)
        with open(os.path.join(aa, "project.json"), "w") as f:
            json.dump({"title": "aa"}, f)
        for board in (aa, self.board):
            with open(os.path.join(board, "todos.jsonl"), "w") as f:
                f.write(json.dumps({"id": "t1", "text": "q", "done": None}) + "\n")
            with open(os.path.join(board, "answers.jsonl"), "a") as f:
                f.write(json.dumps({"id": "t1", "answer": "好", "text": "", "at": "2026-11-24T01:00:00Z", "mode": "直接处理"}) + "\n")
        tm = FakeTmux(["task-aa-1", "task-aa-2", "task-aa-3", "task-aa-4"])
        got = T.dispatch(self.root, os.path.join(self.tmp, "state", "dispatch.json"), 0, run=tm, live=[])
        self.assertEqual([x["project"] for x in got], ["proj"])
        self.assertEqual([x["name"] for x in tm.started], ["reply-proj"])


if __name__ == "__main__":
    unittest.main()
