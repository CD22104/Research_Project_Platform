"""Which version a record belongs to, and what setting a version aside changes (versions.py; agreed with the
user 2026-12-07). Run: python3 -m unittest -v"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"))
sys.path.insert(0, HERE)
import boardtool as T   # noqa: E402
import claims as C      # noqa: E402
import projects as P    # noqa: E402
import treefix          # noqa: E402
import versions as V    # noqa: E402


def rec(**meta):
    return {"meta": meta}


def project(**more):
    d = {"project": {"current_version": "v1"},
         "versions": [rec(id="v0"), rec(id="v1")],
         "tracks": [rec(id="t-old", from_version="v0"), rec(id="t-new", from_version="v1"), rec(id="t-loose", from_version="v9")],
         "attempts": [rec(id="a-old", track="t-old", runs=["r-listed"]), rec(id="a-new", track="t-new"), rec(id="a-loose", track="t-loose")],
         "runs": [{"id": "r-old", "run": {"id": "r-old", "attempt": "a-old"}}, {"id": "r-new", "run": {"id": "r-new", "attempt": "a-new"}},
                  {"id": "r-none", "run": {"id": "r-none", "attempt": None}}],
         "questions": [rec(id="q-old", about="v:v0"), rec(id="q-child", parent="q-old"), rec(id="q-new", about="v:v1"), rec(id="q-free"),
                       rec(id="q-loop-a", parent="q-loop-b"), rec(id="q-loop-b", parent="q-loop-a")],
         "claims": [], "docs": [], "figures": []}
    d.update(more)
    return d


class VersionOf(unittest.TestCase):
    def of(self, kind, **meta):
        return V.version_of(project(), kind, rec(**meta))

    def test_documents_follow_their_links(self):
        self.assertEqual(self.of("docs", about="a:a-old"), "v0")                   # attempt -> its track -> from_version
        self.assertEqual(self.of("docs", about="t:t-new"), "v1")
        self.assertEqual(self.of("docs", about="v:v0"), "v0")
        self.assertEqual(self.of("figures", about="a:a-new"), "v1")
        for about in (None, "", "k:some-task", "m:some-step", "d:some-decision", "v:v9", "a:ghost", "a:a-loose", "乱写", 5):
            self.assertIsNone(self.of("docs", about=about), about)                  # the whole project: never set aside with a version

    def test_a_document_can_say_its_version_itself(self):
        self.assertEqual(self.of("docs", about="k:some-task", version="v0"), "v0")
        self.assertEqual(self.of("docs", version="v0"), "v0")
        self.assertEqual(self.of("docs", about="a:a-new", version="v0"), "v0")     # what it says wins over where it hangs
        self.assertIsNone(self.of("docs", about="a:a-new", version="v9"))           # a version that does not exist is not guessed around

    def test_tracks_attempts_and_questions(self):
        self.assertEqual((self.of("tracks", id="t-old"), self.of("tracks", id="t-loose"), self.of("tracks", id="ghost")), ("v0", None, None))
        self.assertEqual((self.of("attempts", id="a-old"), self.of("attempts", id="a-new"), self.of("attempts", id="a-loose")), ("v0", "v1", None))
        self.assertEqual([self.of("questions", id=q) for q in ("q-old", "q-child", "q-new", "q-free")], ["v0", "v0", "v1", None])   # a child follows its parent
        self.assertEqual((self.of("questions", id="q-loop-a"), self.of("questions", id="q-loop-b")), (None, None))                   # badly linked: no version, no hang

    def test_a_claim_follows_its_question_else_its_evidence(self):
        self.assertEqual(self.of("claims", id="c", question="q-child", evidence=["r-new"]), "v0")
        self.assertEqual(self.of("claims", id="c", question="q-free", evidence=["r-old", "r-listed"]), "v0")
        self.assertIsNone(self.of("claims", id="c", question="q-free", evidence=["r-old", "r-new"]))      # two versions: not one
        self.assertIsNone(self.of("claims", id="c", question="q-free", evidence=["r-old", "r-none"]))     # a run of no version among them
        self.assertIsNone(self.of("claims", id="c", evidence=[]))
        self.assertIsNone(V.version_of({}, "claims", {}))

    def test_annotate_and_what_is_set_aside(self):
        d = project(docs=[rec(about="a:a-old"), rec()], claims=[rec(id="c", question="q-old")], version_marks={"v0": {"mark": "存档"}})
        V.annotate(d)
        self.assertEqual([x["version"] for x in d["docs"]], ["v0", None])
        self.assertEqual((d["claims"][0]["version"], d["tracks"][0]["version"], d["attempts"][1]["version"]), ("v0", "v0", "v1"))
        self.assertEqual(V.archived_versions(d), {"v0"})
        self.assertEqual([V.is_archived(d, x) for x in d["docs"]], [True, False])
        self.assertFalse(V.is_archived(d, d["attempts"][1]))
        self.assertEqual(V.archived_versions(project(version_marks={"v1": {}, "v9": {}})), set())   # the current version, a version that is gone
        self.assertEqual(V.archived_versions(project()), set())
        self.assertEqual(V.archived_versions({}), set())

    def test_marks_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "marks.jsonl")
            rows = [{"version": "v0", "mark": "存档", "at": "t1"}, {"file": "docs/a.md", "mark": "看过"}, {"paper": "p1", "mark": "读过"},
                    {"version": "v1", "mark": "存档", "at": "t2"}, {"version": "v1", "mark": None, "at": "t3"}, {"version": "v2", "mark": "乱写"},
                    {"seen": "home", "at": "t4"}]
            with open(path, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows) + "{broken\n")
            self.assertEqual(P.read_version_marks(path), {"v0": {"version": "v0", "mark": "存档", "at": "t1"}})   # the last row of a version wins
            self.assertEqual(sorted(P.read_marks(path)), ["docs/a.md"])                                           # the other readings are as before
            self.assertEqual(sorted(P.read_paper_marks(path)), ["p1"])


class SetAside(unittest.TestCase):
    """A project that moved from v0 to v1: its confirmed card (question warmup, version v0) went out of date."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.board = treefix.make_versioned(self.tmp, scan=P.scan_project)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def mark(self, version, mark="存档"):
        treefix.set_aside(self.board, version, mark)

    def scan(self):
        return dict(P.scan_project(self.board), name="tree")

    def told(self, d):
        """Where the stale card is brought up: the record check, the fact pack, the front page, the today page."""
        states = C.question_states(d["questions"], d["claims"], d["answers"], stale=C.stale_ids(d), archived=P.archived_versions(d))
        return {"check": any("过期了" in c["what"] for c in d["checks"]),
                "brief": "确认过的结论卡过期了" in T.brief(os.path.dirname(self.board)),
                "home": C.changes_since(d, None)["cards_stale"],
                "today": [x["id"] for x in P.summary(d)["claims_stale"]],
                "question": states["warmup"]["status"]}

    def test_versions_of_the_records(self):
        d = self.scan()
        docs = {x["file"]: x["version"] for x in d["docs"] if x["file"].startswith("docs/")}
        self.assertEqual(docs, {"docs/old-report.md": "v0", "docs/task-note.md": "v0", "docs/survey.md": None, "docs/gone.md": None})
        self.assertEqual({q["meta"]["id"]: q["version"] for q in d["questions"]}, {"stable": "v0", "warmup": "v0", "length": "v0"})
        self.assertEqual((d["claims"][0]["version"], d["attempts"][0]["version"], d["tracks"][0]["version"]), ("v0", "v0", "v0"))
        self.assertEqual([c for c in d["checks"] if c["where"].startswith("docs/")], [])        # version and status are fields a document may have
        treefix.write(os.path.join(self.board, "docs", "odd.md"), "---\ntitle: 写错的\nkind: 说明\nversion: v9\nstatus: 旧了\n---\nx\n")
        whats = [c["what"] for c in self.scan()["checks"] if c["where"] == "docs/odd.md"]
        self.assertEqual(len(whats), 2)
        self.assertIn("version「v9」不是 versions/ 里的版本", whats[0])
        self.assertIn("status 只能写「过期」", whats[1])

    def test_a_stale_card_of_a_version_set_aside_is_left_alone(self):
        d = self.scan()
        self.assertEqual([s["why"] for s in d["claims"][0]["stale"]], ["新运行"])
        self.assertEqual(self.told(d), {"check": True, "brief": True, "home": ["warmup-helps"], "today": ["warmup-helps"], "question": "过期"})   # as before
        self.mark("v0")
        d = self.scan()
        self.assertEqual(P.archived_versions(d), {"v0"})
        self.assertEqual([s["why"] for s in d["claims"][0]["stale"]], ["新运行"])                # the reasons stay on the card
        self.assertEqual(self.told(d), {"check": False, "brief": False, "home": [], "today": [], "question": "存档"})
        self.assertIn("已存档的版本：v0", T.brief(os.path.dirname(self.board)))
        self.assertIn("项目照常进行", T.brief(os.path.dirname(self.board)))
        self.mark("v0", None)                                                                  # taken back
        d = self.scan()
        self.assertEqual(self.told(d)["home"], ["warmup-helps"])
        self.assertNotIn("已存档的版本", T.brief(os.path.dirname(self.board)))

    def test_the_current_version_is_never_set_aside_and_nothing_is_rewritten(self):
        keep = ["project.json", "versions/v0.md", "versions/v1.md", "docs/old-report.md", "claims/warmup-helps.md", "questions/warmup.md"]
        def state():
            out = []
            for rel in keep:
                with open(os.path.join(self.board, rel), "rb") as f:
                    out.append((f.read(), os.stat(os.path.join(self.board, rel)).st_mtime_ns))
            return out
        before = state()
        self.mark("v1")                                                                        # a mark the console would have refused
        self.mark("v0")
        d = self.scan()
        self.assertEqual(P.archived_versions(d), {"v0"})
        self.assertEqual(d["project"]["current_version"], "v1")
        self.assertEqual((d["project"].get("status"), before), ("进行中", state()))             # setting a version aside is not closing the project

    def test_a_card_waiting_for_the_user_still_waits(self):
        treefix.add_card(self.board, "thin", question="length", samples=treefix.CARD_SAMPLES[:1])
        self.mark("v0")
        d = self.scan()
        states = C.question_states(d["questions"], d["claims"], d["answers"], stale=C.stale_ids(d), archived=P.archived_versions(d))
        self.assertEqual((states["length"]["status"], states["warmup"]["status"], states["stable"]["status"]), ("待确认", "存档", "存档"))
        self.assertEqual([x["id"] for x in P.summary(d)["claims_pending"]], ["thin"])


if __name__ == "__main__":
    unittest.main()
