"""Questions and claim cards: the pure parts in claims.py. Run: python3 -m unittest -v"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"))
sys.path.insert(0, HERE)
import claims as C  # noqa: E402
import projects as P  # noqa: E402
import treefix  # noqa: E402

FIXTURES = os.path.join(HERE, "fixtures", "projects")


def run(rid, status="完成", kind="eval", **metrics):
    return {"id": rid, "run": {"id": rid, "status": status, "kind": kind, "metrics": {"test": metrics}}}


def sample(run_id, sid, role, check="一致"):
    return {"run": run_id, "id": sid, "role": role, "why": "", "record": {"id": sid}, "check": check}


GOOD_CHART = {"type": "bar", "problems": [], "series": [], "has_baseline": True, "has_error": True,
              "cells": [{"x": "off", "color": None, "err": "binomial", "baseline": True}, {"x": "on", "color": None, "err": "binomial", "baseline": False}]}


def card(cid="warmup-helps", question="warmup", status="待确认", evidence=("r1", "r2"), samples=None, charts=None, **sections):
    secs = {"一句话结论": "预热之后准确率更高。", "依据的比较": "同一套设置，只差预热。",
            "差多大": "基线 {{run:r1/test/accuracy}}，预热 {{run:r2/test/accuracy}}；预期是高 `1–3%`，落在预期里。",
            "别的解释": "种子少。", "局限": "只有一个数据集。"}
    secs.update(sections)
    body = "\n".join("## %s\n%s" % kv for kv in secs.items())
    if samples is None:
        samples = [sample("r1", "s1", "支持"), sample("r2", "s2", "反例"), sample("r2", "s3", "拿不准")]
    return {"file": "claims/%s.md" % cid, "meta": {"id": cid, "question": question, "status": status, "evidence": list(evidence)},
            "sections": secs, "body": body, "samples": samples, "samples_bad": 0, "charts": [GOOD_CHART] if charts is None else charts}


PROJECT = {"runs": [run("r1", accuracy=0.79), run("r2", accuracy=0.81), run("r3", status="被中断"), run("smoke1", kind="smoke")],
           "setup": {"models": [{"id": "m-big", "name": "Big 5.5"}]}}


def failed(review):
    return [i["key"] for i in review["items"] if not i["ok"]]


class BareNumbers(unittest.TestCase):
    def test_measured_numbers_written_by_hand_are_reported(self):
        self.assertEqual(C.bare_numbers("错放 12%，准确率 0.81 对 0.79"), ["12%", "0.81", "0.79"])
        self.assertEqual(C.bare_numbers("区间约 8.6%–15.4%"), ["8.6%", "15.4%"])

    def test_what_is_not_reported(self):
        for text in ("准确率 {{run:r1/test/accuracy}}", "训练 500 步，3 个种子", "2026-11-24 跑的", "预期 `<10%`",
                     "```\n0.5\n```", "95% 区间", "模型 v1.5 和 small3.5"):
            self.assertEqual(C.bare_numbers(text), [], text)
        self.assertEqual(C.bare_numbers("Big 5.5 直接判断", known=["Big 5.5"]), [])
        self.assertEqual(C.bare_numbers("Big 5.5 直接判断"), ["5.5"])

    def test_a_known_name_is_also_known_by_its_last_words(self):
        setup = {"models": [{"id": "m-big", "name": "Acme Big 5.5", "version": "acme-big-5-5（API）"}]}
        known = C.known_names(setup)
        self.assertIn("Big 5.5", known)
        self.assertNotIn("5.5", known)      # a bare number is never a name
        self.assertNotIn("API）", known)     # nothing to exempt without a digit
        self.assertEqual(C.bare_numbers("Big 5.5 在测试集上的错放", known), [])
        self.assertEqual(C.bare_numbers("Acme Big 5.5 的错放", known), [])
        # measurements next to a name, and after an English word, are still reported
        self.assertEqual(C.bare_numbers("Big 5.5 的 AUROC 0.91，准确率 5.5%", known), ["0.91", "5.5%"])
        # a name that setup.json does not have is reported until it is added
        self.assertEqual(C.bare_numbers("由 Other-6.2 Pro 审查", known), ["6.2"])
        more = C.known_names({"models": setup["models"] + [{"id": "rev", "name": "Other-6.2 Pro"}]})
        self.assertEqual(C.bare_numbers("由 Other-6.2 Pro 审查", more), [])

    def test_one_line_is_plain_text(self):
        card = {"sections": {"一句话结论": "\n- `Big 5.5` 的错放**过半**被质疑。\n第二行"}}
        self.assertEqual(C.one_line(card), "Big 5.5 的错放过半被质疑。")

    def test_run_refs(self):
        self.assertEqual(C.run_refs("a {{run:r1/test/accuracy}} b {{run:r2/loss}} {{a:x}}"),
                         [("r1", "test", "accuracy"), ("r2", None, "loss")])


class Samples(unittest.TestCase):
    def test_a_sample_is_compared_with_the_row_the_run_kept(self):
        rows = [{"id": "s1", "output": "allow", "gold": "block"}, {"id": 2, "output": "x"}]
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "samples.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
            index = C.read_sample_index(p)
        of = {"r1": index, "r2": {}}.get
        same = {"run": "r1", "id": "s1", "record": {"gold": "block", "id": "s1", "output": "allow"}}   # key order does not matter
        self.assertEqual(C.check_sample(same, of), "一致")
        self.assertEqual(C.check_sample({"run": "r1", "id": 2, "record": rows[1]}, of), "一致")
        self.assertEqual(C.check_sample(dict(same, record={"id": "s1", "output": "block", "gold": "block"}), of), "不一致")
        self.assertEqual(C.check_sample(dict(same, id="s9"), of), "运行里没留这条")
        self.assertEqual(C.check_sample(dict(same, run="r2"), of), "运行里没留这条")
        self.assertEqual(C.check_sample(dict(same, run="r9"), of), "没有这次运行")
        self.assertEqual(C.check_sample({"run": "r1", "id": "s1", "record": "allow"}, of), "没写清楚")

    def test_reading_a_cards_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "c.samples.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                f.write('{"run": "r1", "id": "s1", "role": "反例", "why": "w", "record": {"id": "s1"}, "extra": 1}\n\n[1]\nbroken\n')
            got = C.read_claim_samples(p)
        self.assertEqual(got, {"rows": [{"run": "r1", "id": "s1", "role": "反例", "why": "w", "record": {"id": "s1"}}], "bad": 2})


class Review(unittest.TestCase):
    def test_a_complete_card_passes(self):
        r = C.claim_review(card(), PROJECT)
        self.assertTrue(r["pass"], r)
        self.assertEqual([i["key"] for i in r["items"]], ["sections", "evidence", "numbers", "chart", "samples", "selfcheck", "fresh"])

    def test_chart(self):
        r = C.claim_review(card(charts=[]), PROJECT)
        self.assertEqual(failed(r), ["chart"])
        self.assertIn("没有图表说明", r["items"][3]["note"])
        bare = dict(GOOD_CHART, has_baseline=False, has_error=False, cells=[dict(c, err=None, baseline=False) for c in GOOD_CHART["cells"]])
        note = C.claim_review(card(charts=[GOOD_CHART, bare]), PROJECT)["items"][3]["note"]
        self.assertIn("图 2：没有对照组", note)
        self.assertIn("图 2：没有误差范围：off、on", note)
        self.assertNotIn("图 1", note)
        curve = {"type": "line", "x": "step", "problems": [], "series": [{"run": "r1"}], "cells": []}
        self.assertIn("只有训练曲线", C.claim_review(card(charts=[curve]), PROJECT)["items"][3]["note"])
        self.assertEqual(failed(C.claim_review(card(charts=[curve, GOOD_CHART]), PROJECT)), [])
        self.assertIn("图 1：坏了", C.claim_review(card(charts=[dict(GOOD_CHART, problems=["坏了"])]), PROJECT)["items"][3]["note"])

    def test_samples(self):
        no_counter = [sample("r1", "s1", "支持"), sample("r2", "s2", "支持"), sample("r2", "s3", "拿不准")]
        r = C.claim_review(card(samples=no_counter), PROJECT)
        self.assertEqual(failed(r), ["samples"])
        self.assertIn("没有反例", r["items"][4]["note"])
        self.assertEqual(failed(C.claim_review(card(samples=no_counter[:1] + [sample("r2", "s2", "反例")]), PROJECT)), ["samples"])
        for check in ("不一致", "运行里没留这条", "没有这次运行", "没写清楚"):
            got = C.claim_review(card(samples=[sample("r1", "s1", "支持"), sample("r2", "s2", "反例"), sample("r2", "s3", "拿不准", check)]), PROJECT)
            self.assertEqual(failed(got), ["samples"], check)
        outside = [sample("r1", "s1", "支持"), sample("r2", "s2", "反例"), sample("r3", "s3", "拿不准")]
        self.assertIn("不在 evidence 里", C.claim_review(card(samples=outside), PROJECT)["items"][4]["note"])

    def test_numbers_must_come_from_the_evidence_runs(self):
        r = C.claim_review(card(**{"一句话结论": "预热之后准确率高 2%。"}), PROJECT)
        self.assertEqual(failed(r), ["numbers"])
        self.assertIn("2%", r["items"][2]["note"])
        self.assertEqual(failed(C.claim_review(card(**{"局限": "只有 0.5 的把握。"}), PROJECT)), [])   # only the two strict sections
        self.assertIn("找不到这个数", C.claim_review(card(**{"依据的比较": "{{run:r1/test/f1}}"}), PROJECT)["items"][2]["note"])
        self.assertIn("不在 evidence 里", C.claim_review(card(evidence=["r1"]), PROJECT)["items"][2]["note"])

    def test_evidence(self):
        self.assertEqual(failed(C.claim_review(card(evidence=[]), PROJECT))[0], "evidence")
        for rid, why in (("r3", "没有跑完"), ("smoke1", "冒烟"), ("r9", "不存在")):
            self.assertIn(why, C.claim_review(card(evidence=["r1", "r2", rid]), PROJECT)["items"][1]["note"])

    def test_sections_and_selfcheck(self):
        self.assertEqual(failed(C.claim_review(card(**{"依据的比较": ""}), PROJECT)), ["sections"])
        self.assertEqual(failed(C.claim_review(card(**{"局限": " "}), PROJECT)), ["selfcheck"])
        r = C.claim_review(card(**{"差多大": "基线 {{run:r1/test/accuracy}}，预热 {{run:r2/test/accuracy}}。"}), PROJECT)
        self.assertEqual(failed(r), ["selfcheck"])
        self.assertIn("预期", r["items"][5]["note"])

    def test_a_card_with_nothing_in_it_does_not_raise(self):
        r = C.claim_review({"meta": {}}, {})
        self.assertFalse(r["pass"])
        self.assertEqual(len(r["items"]), 7)


def prun(rid, started, arm, acc, kind="eval", status="完成", data=None, code=None, seed=1):
    r = {"id": rid, "run": {"id": rid, "status": status, "kind": kind, "started": started, "config": {"arm": arm, "seed": seed, "workers": started},
                            "metrics": {"test": {"accuracy": acc, "n": 100}}}}
    if data or code:
        r["run"]["pins"] = {"data": {"test": data}, "metric_code": code}
    return r


class Stale(unittest.TestCase):
    def project(self, *more, settings=("arm",)):
        runs = [prun("r1", "01", "base", 0.79, data="d1", code="c1"), prun("r2", "02", "warm", 0.81, data="d1", code="c1")] + list(more)
        return {"runs": runs, "project": {"display": {"settings": list(settings)} if settings else {}}}

    def stale(self, *more, **kw):
        d = self.project(*more, **kw)
        return C.claim_stale(dict(card(), charts=[{"group": "test", "y": "accuracy"}]), d)

    def test_nothing_new_nothing_stale(self):
        self.assertEqual(self.stale(), [])
        self.assertEqual(self.stale(prun("r0", "00", "warm", 0.5)), [])                      # an older run with the same settings
        self.assertEqual(self.stale(prun("r3", "03", "long", 0.9)), [])                      # other settings
        self.assertEqual(C.claim_stale({"meta": {}}, {}), [])

    def test_a_newer_run_with_the_same_settings(self):
        got = self.stale(prun("r3", "03", "warm", 0.74, seed=2), prun("r4", "04", "warm", 0.70, seed=3))
        self.assertEqual(got, [{"why": "新运行", "run": "r4", "of": "r2",                     # the newest one, old number next to new
                                "numbers": [{"group": "test", "metric": "accuracy", "old": 0.81, "new": 0.70}]}])
        self.assertIn("运行「r4」和依据里的「r2」配置相同，而且更新", C.stale_text(got[0]))

    def test_runs_that_do_not_count(self):
        for other in (prun("r3", "03", "warm", 0.5, kind="smoke"), prun("r3", "03", "warm", 0.5, status="被中断"),
                      prun("r3", "03", "warm", 0.5, status="失败"), prun("r3", "03", "warm", 0.5, kind="train")):
            self.assertEqual(self.stale(other), [], other["run"])
        self.assertEqual(self.stale(prun("r3", "03", "warm", 0.5), settings=None), [])          # no display.settings: cannot be told
        self.assertIn("没写 display.settings", C.cannot_tell(card(), self.project(settings=None))[0])

    def test_data_or_metric_code_changed(self):
        got = self.stale(prun("r9", "09", "other", 0.5, data="d2", code="c1"))
        self.assertEqual(got, [{"why": "数据版本", "dataset": "test", "run": "r1", "latest": "r9"},
                               {"why": "数据版本", "dataset": "test", "run": "r2", "latest": "r9"}])
        got = self.stale(prun("r9", "09", "other", 0.5, data="d1", code="c2"))
        self.assertEqual([(s["why"], s["run"], s["latest"]) for s in got], [("指标代码", "r1", "r9"), ("指标代码", "r2", "r9")])
        self.assertEqual(self.stale(prun("r9", "09", "other", 0.5)), [])                      # a run that recorded none says nothing
        d = self.project()
        d["runs"][0]["run"].pop("pins")
        self.assertIn("没有记数据和指标代码的指纹，它们变没变查不了：r1", C.cannot_tell(card(), d)[0])
        self.assertEqual(C.cannot_tell(card(), self.project()), [])

    def test_only_the_datasets_a_run_declared_are_compared(self):
        def run(rid, started, a, b=None, declared=("a",)):   # numbers in a group that is not a dataset id; says which data it used
            r = prun(rid, started, "arm-" + rid, 0.8)
            r["run"]["pins"] = {"data": dict({"a": a}, **({"b": b} if b else {}))}
            if declared is not None:
                r["run"]["datasets"] = list(declared)
            return r
        project = lambda *runs: {"runs": list(runs), "project": {"display": {"settings": ["arm"]}}}
        base = (run("r1", "01", "a1"), run("r2", "02", "a1"))
        self.assertEqual(C.run_datasets(base[0]), ["a"])
        self.assertEqual(C.claim_stale(card(), project(*base, run("r9", "09", "a1", b="b2", declared=("a", "b")))), [])   # b is not theirs
        got = C.claim_stale(card(), project(*base, run("r9", "09", "a2")))
        self.assertEqual([(s["why"], s["dataset"], s["run"], s["latest"]) for s in got], [("数据版本", "a", "r1", "r9"), ("数据版本", "a", "r2", "r9")])
        self.assertEqual(C.cannot_tell(card(), project(*base)), [])
        # without a declaration the group name stands for the dataset, and "test" has no fingerprint: said, not passed over
        old = run("r1", "01", "a1", declared=None)
        self.assertEqual(C.run_datasets(old), ["test"])
        self.assertEqual([s["run"] for s in C.claim_stale(card(), project(old, base[1], run("r9", "09", "a2")))], ["r2"])
        told = C.cannot_tell(card(), project(old, base[1]))
        self.assertEqual(len(told), 1)
        self.assertIn("运行「r1」用的数据集「test」没有指纹", told[0])
        none = run("r1", "01", "a1", declared=())                                        # a run that says it used no dataset
        self.assertEqual(C.cannot_tell(card(), project(none, base[1])), [])

    def test_a_run_that_re_records_earlier_work_is_as_old_as_that_work(self):
        late = prun("r3", "03", "warm", 0.74, seed=2)
        self.assertEqual([s["run"] for s in self.stale(late)], ["r3"])
        late["run"]["backfill"] = {"at": "00"}                                           # recorded now, done before r2
        self.assertEqual(C.run_when(late), "00")
        self.assertEqual(self.stale(late), [])
        d = self.project(prun("r3", "015", "warm", 0.74, seed=2))                         # evidence that is itself re-recorded old work
        d["runs"][1]["run"]["backfill"] = {"at": "011"}
        self.assertEqual([s["run"] for s in C.claim_stale(card(), d)], ["r3"])
        d["runs"][1]["run"]["backfill"] = {"at": "016"}
        self.assertEqual(C.claim_stale(card(), d), [])
        for bad in (None, "x", {}, {"at": 5}):                                           # a badly written one counts from its start
            late["run"]["backfill"] = bad
            self.assertEqual(C.run_when(late), "03", bad)
        # a fingerprint is of the files when the record was made: the newest record still says what the data is now
        pinned = prun("r9", "09", "other", 0.5, data="d2", code="c1")
        pinned["run"]["backfill"] = {"at": "00"}
        self.assertEqual([(s["why"], s["latest"]) for s in self.stale(pinned)], [("数据版本", "r9"), ("数据版本", "r9")])

    def test_changes_since_the_user_last_looked(self):
        runs = [dict(prun("r1", "01", "base", 0.79), ended="2026-11-10T00:00:00Z"), dict(prun("r2", "02", "warm", 0.81), ended="2026-11-20T00:00:00Z"),
                dict(prun("s", "03", "warm", 0.5, kind="smoke"), ended="2026-11-21T00:00:00Z")]
        for r in runs:
            r["run"].update(ended=r.pop("ended"), attempt="a1")
        cards = [dict(card("old"), mtime=1000.0), dict(card("new"), mtime=4e9), dict(card("draft", status="起草"), mtime=4e9),
                 dict(card("stale", status="确认"), mtime=1000.0, stale=[{"why": "新运行"}]), dict(card("stale-waiting"), mtime=1000.0, stale=[{"why": "新运行"}])]
        d = {"runs": runs, "claims": cards, "answers": {"c:stale": {"answer": "确认"}}}
        got = C.changes_since(d, "2026-11-15T00:00:00Z")
        self.assertEqual(got, {"since": "2026-11-15T00:00:00Z", "cards_new": ["new"], "cards_stale": ["stale"], "runs_done": [("a1", 1)]})
        never = C.changes_since(d, None)
        self.assertEqual((never["since"], sorted(never["cards_new"]), never["runs_done"]), (None, ["new", "old", "stale", "stale-waiting"], [("a1", 2)]))
        self.assertEqual(C.changes_since({}, "乱写"), {"since": None, "cards_new": [], "cards_stale": [], "runs_done": []})

    def test_a_stale_card_fails_its_review_and_a_confirmed_one_is_reported(self):
        stale = [{"why": "新运行", "run": "r4", "of": "r2", "numbers": []}]
        r = C.claim_review(dict(card(), stale=stale), PROJECT)
        self.assertEqual(failed(r), ["fresh"])
        self.assertEqual(r["items"][-1]["key"], "fresh")
        c = dict(card(status="确认"), stale=stale)
        c["digest"] = C.claim_digest(c["body"], c["samples"])
        d = {"questions": [question("warmup")], "claims": [c], "answers": {"c:warmup-helps": {"answer": "确认", "digest": c["digest"]}},
             "claim_reviews": {}}
        whats = [w for _, w in C.problems(d)]
        self.assertEqual(len(whats), 1)
        self.assertIn("过期了", whats[0])
        self.assertIn("不要改它", whats[0])


class CoreAttempts(unittest.TestCase):
    def attempt(self, status="进行中", core="true", plan=None, result="准确率 {{run:r1/test/accuracy}}", example="一条样例", charts=None, **meta):
        secs = {"例子": example}
        if plan is not None:
            secs["方案清单"] = plan
        m = dict({"id": "a1", "status": status}, **meta)
        if core is not None:
            m["core"] = core
        return {"file": "attempts/a1.md", "meta": m, "sections": secs, "onepager": {"结果": {"text": result, "extra": ""}},
                "charts": [{"cells": [{}], "has_error": True}] if charts is None else charts}

    def test_the_plan_before_the_runs(self):
        full = "- 指标：准确率\n- 数据划分：train / dev / test\n- 测试集只在最后用一次：是，调参只看 dev\n- 对照组：不加预热"
        a = self.attempt(plan=full)
        self.assertEqual(C.plan_problems(a["meta"], a["sections"]), [])
        a = self.attempt(plan="- 指标：准确率\n- 对照组：")
        self.assertEqual(C.plan_problems(a["meta"], a["sections"]), ["「方案清单」缺「数据划分」", "「方案清单」缺「测试集只在最后用一次」", "「方案清单」缺「对照组」"])
        a = self.attempt()
        self.assertIn("没有「方案清单」一节", C.plan_problems(a["meta"], a["sections"])[0])
        for quiet in (self.attempt(core=None), self.attempt(core="false"), self.attempt(status="成功"), self.attempt(status="待确认")):
            self.assertEqual(C.plan_problems(quiet["meta"], quiet["sections"]), [])        # not core, or already run: not asked for
        self.assertEqual([w for _, w in C.problems({"attempts": [self.attempt()]})][0][:12], "核心实验没有「方案清单」")

    def test_the_review_before_a_success(self):
        r = C.attempt_review(self.attempt(), PROJECT)
        self.assertTrue(r["pass"])
        self.assertEqual([i["key"] for i in r["items"]], ["numbers", "example", "error"])
        self.assertEqual(failed(C.attempt_review(self.attempt(result="错放 12%"), PROJECT)), ["numbers"])
        self.assertEqual(failed(C.attempt_review(self.attempt(example="没有可展示的样例：半路失败"), PROJECT)), ["example"])
        self.assertEqual(failed(C.attempt_review(self.attempt(charts=[{"cells": [{}], "has_error": False}, {"series": [{}]}]), PROJECT)), ["error"])
        self.assertEqual(failed(C.attempt_review({"meta": {}}, {})), ["example", "error"])

    def test_a_drafted_success_that_fails_is_reported(self):
        a = self.attempt(status="待确认", proposed="成功", result="错放 12%")
        d = {"attempts": [a], "attempt_reviews": {"a1": C.attempt_review(a, PROJECT)}}
        whats = [w for _, w in C.problems(d)]
        self.assertEqual(len(whats), 1)
        self.assertIn("核心实验的检查没过（一页纸「结果」里的数字都引用运行记录）", whats[0])
        a2 = self.attempt(status="待确认", proposed="失败", result="错放 12%")
        self.assertEqual(C.problems({"attempts": [a2], "attempt_reviews": {"a1": C.attempt_review(a2, PROJECT)}}), [])   # a failure needs no review

    def test_reviews_written_by_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "c.review.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                f.write(json.dumps({"by": "复核会话", "at": "2026-12-01T00:00:00Z", "pass": False, "note": "样本偏少",
                                    "items": [{"key": "samples", "ok": False, "note": "只看了 3 条"}, "x"]}, ensure_ascii=False) + "\nbroken\n{}\n")
            self.assertEqual(C.read_reviews(p), [{"by": "复核会话", "at": "2026-12-01T00:00:00Z", "pass": False, "note": "样本偏少",
                                                  "items": [{"label": "samples", "ok": False, "note": "只看了 3 条"}]}])


def question(qid, parent=None):
    return {"file": "questions/%s.md" % qid, "meta": {"id": qid, "title": qid + "？", **({"parent": parent} if parent else {})}}


class States(unittest.TestCase):
    def test_claim_states(self):
        cs = [card("a", status="起草"), card("b"), card("c"), card("d"), card("old", status="确认"), card("e", status="乱写")]
        cs[3]["meta"]["replaces"] = ["old"]
        answers = {"c:c": {"answer": "有意见"}, "c:d": {"answer": "确认"}, "c:a": {"answer": "确认"}}
        self.assertEqual(C.claim_states(cs, answers),
                         {"a": "起草", "b": "待确认", "c": "有异议", "d": "确认", "old": "被取代", "e": "起草"})

    def test_an_objection_stops_counting_once_the_card_is_revised(self):
        c = dict(card("c"), digest="new")
        self.assertEqual(C.claim_states([c], {"c:c": {"answer": "有意见", "digest": "new"}}), {"c": "有异议"})
        self.assertEqual(C.claim_states([c], {"c:c": {"answer": "有意见", "digest": "old"}}), {"c": "待确认"})
        self.assertIsNone(C.live_answer(c, {"c:c": {"answer": "有意见", "digest": "old"}}))
        self.assertEqual(C.claim_states([c], {"c:c": {"answer": "确认", "digest": "old"}}), {"c": "确认"})   # a confirmation stays; the edit is reported
        self.assertIsNone(C.live_answer(c, {"c:c": {"answer": "随便"}}))
        self.assertIsNone(C.live_answer({"meta": {}}, {}))

    def test_question_states(self):
        qs = [question("root"), question("q-done", "root"), question("q-wait", "root"), question("q-objected", "root"),
              question("q-stale", "root"), question("q-none", "root"), question("q-draft", "root")]
        cs = [card("done", "q-done", "确认"), card("gone", "q-done", "确认"), card("next", "q-done", "确认"),
              card("wait", "q-wait"), card("obj", "q-objected"), card("stale", "q-stale", "确认"), card("draft", "q-draft", "起草")]
        cs[2]["meta"]["replaces"] = ["gone"]
        answers = {"c:obj": {"answer": "有意见"}}
        got = C.question_states(qs, cs, answers, stale={"stale"})
        self.assertEqual({k: v["status"] for k, v in got.items()},
                         {"root": "没开始", "q-done": "已回答", "q-wait": "待确认", "q-objected": "有异议", "q-stale": "过期",
                          "q-none": "没开始", "q-draft": "没开始"})
        self.assertEqual(got["q-done"]["claims"], ["done", "next"])       # the replaced card is left out
        self.assertEqual(got["q-done"]["claim"], "next")
        self.assertEqual((got["q-wait"]["claim"], got["q-none"]["claim"], got["q-draft"]["claims"]), ("wait", None, ["draft"]))
        self.assertEqual(got["root"]["children"], {"已回答": 1, "待确认": 1, "有异议": 1, "过期": 1, "没开始": 2})

    def test_a_new_card_waiting_shows_before_the_confirmed_one_counts(self):
        got = C.question_states([question("q")], [card("old", "q", "确认"), card("new", "q")], {})
        self.assertEqual((got["q"]["status"], got["q"]["claim"]), ("待确认", "old"))


class Problems(unittest.TestCase):
    def project(self, **over):
        d = {"questions": [question("warmup")], "claims": [card()], "attempts": [], "answers": {}, "runs": PROJECT["runs"]}
        d.update(over)
        d["claim_reviews"] = {c["meta"]["id"]: C.claim_review(c, d) for c in d["claims"] if isinstance(c["meta"].get("id"), str)}
        return d

    def whats(self, **over):
        return [w for _, w in C.problems(self.project(**over))]

    def test_quiet_when_all_is_well_or_there_is_nothing(self):
        self.assertEqual(C.problems(self.project()), [])
        self.assertEqual(C.problems({}), [])

    def test_questions(self):
        loop = [question("a", "b"), question("b", "a"), question("c", "nowhere"), {"file": "questions/x.md", "meta": {}}]
        loop[0]["meta"]["status"] = "已回答"
        whats = " | ".join(self.whats(questions=loop, claims=[]))
        for part in ("绕成了一圈", "parent「nowhere」", "没有 id", "子问题不写 status"):
            self.assertIn(part, whats)
        att = {"file": "attempts/a.md", "meta": {"id": "a", "questions": ["warmup", "typo"]}}
        self.assertEqual(self.whats(attempts=[att]), ["questions 里的「typo」不是 questions/ 里的子问题"])

    def test_claims(self):
        c = card(question="nowhere")
        c["meta"].update(replaces=["ghost"], data_version="v2")
        whats = " | ".join(self.whats(claims=[c]))
        for part in ("question「nowhere」", "replaces 里的结论「ghost」", "不用写 data_version"):
            self.assertIn(part, whats)

    def test_only_the_user_confirms(self):
        self.assertIn("没有用户对它的确认记录", " | ".join(self.whats(claims=[card(status="确认")])))
        c = card(status="确认")
        c["digest"] = C.claim_digest(c["body"], c["samples"])
        ok = {"c:warmup-helps": {"answer": "确认", "digest": c["digest"]}}
        self.assertEqual(self.whats(claims=[c], answers=ok), [])
        c2 = dict(c, digest=C.claim_digest(c["body"] + "\n改了一句", c["samples"]))
        self.assertIn("被改过", " | ".join(self.whats(claims=[c2], answers=ok)))

    def test_a_waiting_card_that_fails_its_review_is_reported(self):
        whats = self.whats(claims=[card(samples=[])])
        self.assertEqual(len(whats), 1)
        self.assertIn("检查没过（样本原文", whats[0])
        self.assertEqual(self.whats(claims=[card(status="起草", samples=[])]), [])   # a draft is not held to it yet

    def test_the_digest_ignores_the_field_block_but_not_the_samples(self):
        c = card()
        self.assertEqual(C.claim_digest(c["body"], c["samples"]), C.claim_digest(c["body"] + "\n", [dict(s, check="?") for s in c["samples"]]))
        self.assertNotEqual(C.claim_digest(c["body"], c["samples"]), C.claim_digest(c["body"], c["samples"][:2]))


class Scan(unittest.TestCase):
    """Questions and claim cards as the scanner reads them from a board/ directory."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.board = treefix.make_tree(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def scan(self):
        return P.scan_root(self.tmp)["tree"]

    def test_a_project_without_questions_or_claims_is_read_as_before(self):
        d = P.scan_root(FIXTURES)["demo"]
        self.assertEqual((d["questions"], d["claims"], d["claim_reviews"]), ([], [], {}))
        self.assertFalse([c for c in d["checks"] if c["where"].startswith(("questions/", "claims/"))])
        self.assertEqual(P.summary(d)["claims_pending"], [])
        self.assertEqual((P.empty_project("x")["questions"], P.empty_project("x")["claims"]), ([], []))

    def test_the_tree_project(self):
        d = self.scan()
        self.assertEqual((d["errors"], d["checks"]), ([], []))
        self.assertEqual(sorted(q["meta"]["id"] for q in d["questions"]), ["length", "stable", "warmup"])
        card = d["claims"][0]
        self.assertEqual([(s["id"], s["role"], s["check"]) for s in card["samples"]],
                         [("s1", "支持", "一致"), ("s2", "反例", "一致"), ("s3", "拿不准", "一致")])
        self.assertTrue(d["claim_reviews"]["warmup-helps"]["pass"])
        self.assertEqual(P.summary(d)["claims_pending"],
                         [{"id": "warmup-helps", "line": "加预热之后准确率更高。", "question": "warmup", "pass": True, "failed": [], "answer": None}])
        self.assertIn("claims", d["updated"])
        self.assertIn("questions", d["updated"])

    def test_charts_are_drawn_from_the_runs(self):
        d = self.scan()
        ch = d["claims"][0]["charts"][0]
        self.assertEqual([(c["x"], c["value"], c["err"], c["baseline"], c["runs"]) for c in ch["cells"]],
                         [("off", 0.79, "binomial", True, ["r1"]), ("on", 0.81, "binomial", False, ["r2"])])
        self.assertEqual((ch["title"], ch["problems"]), ("预热对准确率的影响", []))
        auto = d["attempts"][0]["charts"]                                     # nobody described one for the attempt
        self.assertEqual([(c["auto"], c["x"], c["y"], len(c["cells"])) for c in auto], [(True, "warmup", "accuracy", 2)])
        path = os.path.join(self.board, "attempts", "2026-11-10-warmup.md")
        with open(path, "a", encoding="utf-8") as f:
            f.write('\n## 结果\n```chart\n{"y": "accuracy", "x": "warmup", "kind": "bar"}\n```\n')
        d = self.scan()
        self.assertFalse(d["attempts"][0]["charts"][0]["auto"])
        whats = [c["what"] for c in d["checks"] if c["where"] == "attempts/2026-11-10-warmup.md"]
        self.assertEqual(len(whats), 2, whats)                                # a described chart is held to the rules
        self.assertIn("图 1：不认识的项：kind", whats[0])
        self.assertIn("图 1：没有对照组", whats[1])
        demo = P.scan_root(FIXTURES)["demo"]
        self.assertEqual(demo["errors"], [e for e in demo["errors"] if e["file"] != "(图表)"])
        self.assertTrue(all(c["auto"] for a in demo["attempts"] for c in a["charts"]))

    def test_a_sample_that_differs_from_the_run_fails_the_review_and_is_reported(self):
        rows = [dict(s) for s in treefix.CARD_SAMPLES]
        rows[1] = dict(rows[1], record=dict(rows[1]["record"], output="a"))          # tidied up by hand
        rows[2] = dict(rows[2], id="s77", record=dict(rows[2]["record"], id="s77"))  # a row the run did not keep
        treefix.add_card(self.board, "warmup-helps", samples=rows)
        d = self.scan()
        self.assertEqual([s["check"] for s in d["claims"][0]["samples"]], ["一致", "不一致", "运行里没留这条"])
        self.assertFalse(d["claim_reviews"]["warmup-helps"]["pass"])
        whats = [c["what"] for c in d["checks"] if c["where"] == "claims/warmup-helps.md"]
        self.assertEqual(len(whats), 1)
        self.assertIn("和运行里的原文不一致", whats[0])
        self.assertIn("运行里没留这条", whats[0])
        self.assertEqual(P.summary(d)["claims_pending"][0]["failed"], ["样本原文（至少 3 条，含反例）"])

    def test_a_card_without_a_samples_file(self):
        treefix.add_card(self.board, "bare", samples=None)
        d = self.scan()
        card = next(c for c in d["claims"] if c["meta"]["id"] == "bare")
        self.assertEqual((card["samples"], card["samples_bad"]), ([], 0))
        self.assertFalse(d["claim_reviews"]["bare"]["pass"])

    def test_scanning_never_writes_to_a_card(self):
        files = [os.path.join(self.board, "claims", f) for f in sorted(os.listdir(os.path.join(self.board, "claims")))]
        def state():
            out = []
            for f in files:
                with open(f, "rb") as fh:
                    out.append((fh.read(), os.stat(f).st_mtime_ns))
            return out
        before = state()
        self.scan()
        self.assertEqual(before, state())
        self.assertEqual(sorted(os.listdir(os.path.join(self.board, "claims"))), ["warmup-helps.md", "warmup-helps.samples.jsonl"])

    def test_replies_to_cards(self):
        row = {"id": "c:warmup-helps", "answer": "确认", "text": "照样确认：先用着", "at": "2026-11-30T01:00:00Z", "by": "console",
               "digest": "abc", "override": True, "failed": ["samples"]}
        with open(os.path.join(self.board, "answers.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n" + json.dumps({"id": "t1", "answer": "好", "text": "", "at": "x"}) + "\n")
        d = self.scan()
        got = d["answers"]["c:warmup-helps"]
        self.assertEqual((got["digest"], got["override"], got["failed"]), ("abc", True, ["samples"]))
        self.assertEqual(sorted(d["answers"]["t1"]), ["answer", "at", "id", "mode", "text"])      # other replies keep their shape
        self.assertEqual(P.unprocessed_replies(d), ["c:warmup-helps"])
        self.assertIn("被改过", " | ".join(c["what"] for c in d["checks"]))                        # the digest is not this card's
        treefix.add_card(self.board, "warmup-helps", status="确认")
        self.assertEqual(P.unprocessed_replies(self.scan()), [])

    def add_run(self, rid, started, warm, acc, **more):
        treefix.write(os.path.join(self.board, "runs", rid, "run.json"), json.dumps(dict(
            {"id": rid, "kind": "eval", "attempt": "2026-11-10-warmup", "status": "完成", "started": started, "config": {"warmup": warm},
             "metrics": {"test": {"accuracy": acc, "correct": round(acc * 100), "n": 100}}}, **more), ensure_ascii=False))

    def test_a_newer_run_makes_the_card_stale_without_touching_it(self):
        path = os.path.join(self.board, "project.json")
        with open(path, encoding="utf-8") as f:
            p = json.load(f)
        p["display"]["settings"] = ["warmup"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False)
        self.assertEqual(self.scan()["claims"][0]["stale"], [])
        card_file = os.path.join(self.board, "claims", "warmup-helps.md")
        with open(card_file, "rb") as f:
            before = f.read()
        self.add_run("r3", "2026-11-20T00:00:00Z", "on", 0.77)
        d = self.scan()
        self.assertEqual(d["claims"][0]["stale"], [{"why": "新运行", "run": "r3", "of": "r2",
                                                    "numbers": [{"group": "test", "metric": "accuracy", "old": 0.81, "new": 0.77}]}])
        self.assertEqual([i["key"] for i in d["claim_reviews"]["warmup-helps"]["items"] if not i["ok"]], ["fresh"])
        self.assertEqual(C.question_states(d["questions"], d["claims"], {"c:warmup-helps": {"answer": "确认"}},
                                           stale={c["meta"]["id"] for c in d["claims"] if c["stale"]})["warmup"]["status"], "过期")
        with open(card_file, "rb") as f:
            self.assertEqual(f.read(), before)                                # the program never edits a card
        self.assertEqual(len(d["claims"][0]["charts"][0]["cells"]), 2)        # and the card's chart still shows its own evidence

    def test_a_record_edited_after_its_run_ended_is_reported(self):
        ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        self.add_run("new-ok", "2026-11-20T00:00:00Z", "x", 0.5, boardrun=2, ended=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self.add_run("new-edited", "2026-11-20T00:00:00Z", "y", 0.5, boardrun=2, ended=ended)
        self.add_run("old-edited", "2026-11-20T00:00:00Z", "z", 0.5, ended=ended)          # written before records said so: left alone
        whats = [(c["where"], c["what"]) for c in self.scan()["checks"] if "运行结束后" in c["what"]]
        self.assertEqual([w for w, _ in whats], ["runs/new-edited/run.json"])

    def test_the_fact_pack_tells_a_new_session(self):
        import boardtool as T
        treefix.add_card(self.board, "thin", question="length", samples=treefix.CARD_SAMPLES[:1])
        text = T.brief(os.path.dirname(self.board))
        self.assertIn("- [warmup] 待确认：预热能不能稳住开头？ → 结论 [warmup-helps] 加预热之后准确率更高。", text)
        self.assertIn("- [stable] 没开始：训练开头为什么不稳？\n", text)
        self.assertIn("- 结论卡等用户确认：thin、warmup-helps（检查没过，先改好：thin）", text)
        self.assertNotIn("问题树", T.brief(os.path.join(FIXTURES, "demo")))     # a project without questions: as before

    def test_an_objection_is_dealt_with_by_revising_the_card(self):
        digest = self.scan()["claims"][0]["digest"]
        with open(os.path.join(self.board, "answers.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"id": "c:warmup-helps", "answer": "有意见", "text": "反例太少", "at": "x", "digest": digest}, ensure_ascii=False) + "\n")
        d = self.scan()
        self.assertEqual(P.unprocessed_replies(d), ["c:warmup-helps"])
        self.assertEqual(P.summary(d)["claims_pending"][0]["answer"]["answer"], "有意见")
        self.assertEqual(C.question_states(d["questions"], d["claims"], d["answers"])["warmup"]["status"], "有异议")
        more = treefix.CARD_SAMPLES + [{"run": "r1", "id": "s1", "role": "反例", "why": "基线判错的一条", "record": treefix.SAMPLE_ROWS["r1"][0]}]
        treefix.add_card(self.board, "warmup-helps", samples=more)            # the session adds a counter-example
        d = self.scan()
        self.assertEqual(P.unprocessed_replies(d), [])
        self.assertIsNone(P.summary(d)["claims_pending"][0]["answer"])        # waits for the user again
        self.assertEqual(C.question_states(d["questions"], d["claims"], d["answers"])["warmup"]["status"], "待确认")
        self.assertEqual(d["checks"], [])


if __name__ == "__main__":
    unittest.main()
