"""Charts from run records: charts.py. Run: python3 -m unittest -v"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skill", "research-board", "scripts"))
import charts as G  # noqa: E402


def run(rid, config, status="完成", kind="eval", started=None, series=None, **metrics):
    return {"id": rid, "run": {"id": rid, "status": status, "kind": kind, "config": config, "started": started or rid,
                               "metrics": {"test": metrics}}, "series": series}


def seeds(arm, values, **more):
    return [run("%s-s%d" % (arm, i), dict({"arm": arm, "seed": i}, **more), accuracy=v) for i, v in enumerate(values, 1)]


PROJECT = {"project": {"display": {"ratio": {"accuracy": ["correct", "n"]}}},
           "setup": {"metrics": [{"id": "accuracy", "better": "higher"}]}}


def cells(chart):
    return [(c["x"], c["color"], round(c["value"], 4), c["err"], c["n"], c["baseline"]) for c in chart["cells"]]


class Specs(unittest.TestCase):
    def test_blocks_in_a_text(self):
        text = '前言\n```chart\n{"y": "accuracy", "x": "arm"}\n```\n中间\n```chart\n{oops\n```\n```chart\n[1]\n```\n```python\n{"y": 1}\n```\n'
        got = G.parse_chart_specs(text)
        self.assertEqual(got[0], {"y": "accuracy", "x": "arm"})
        self.assertIn("不是合法的 JSON", got[1]["_error"])
        self.assertEqual(got[2], {"_error": "图表说明要是一个 JSON 对象"})
        self.assertEqual(len(got), 3)
        self.assertEqual(G.parse_chart_specs(None), [])
        self.assertEqual(len(G.parse_chart_specs('```chart\n{}\n```\n' * 9)), G.MAX_CHARTS)

    def test_wilson(self):
        lo, hi = G.wilson(42, 350)
        self.assertAlmostEqual(lo, 0.0900, places=3)
        self.assertAlmostEqual(hi, 0.1583, places=3)
        self.assertEqual(G.wilson(0, 0), None)
        self.assertEqual(G.wilson(5, 3), None)
        self.assertEqual(G.wilson(0, 10)[0], 0.0)


class Data(unittest.TestCase):
    def test_runs_in_a_cell_give_their_mean_and_range(self):
        runs = seeds("base", [0.78, 0.79, 0.80]) + seeds("warm", [0.80, 0.82, 0.84])
        c = G.chart_data({"y": "accuracy", "x": "arm", "baseline": {"arm": "base"}}, runs, PROJECT)
        self.assertEqual(c["problems"], [])
        self.assertEqual(cells(c), [("base", None, 0.79, "runs", 3, True), ("warm", None, 0.82, "runs", 3, False)])
        self.assertEqual((c["cells"][1]["lo"], c["cells"][1]["hi"], c["cells"][1]["runs"]), (0.80, 0.84, ["warm-s1", "warm-s2", "warm-s3"]))
        self.assertEqual((c["has_error"], c["has_baseline"], c["group"], c["better"]), (True, True, "test", "higher"))
        self.assertEqual(G.rule_problems(c), [])

    def test_one_run_with_counts_gives_a_binomial_interval(self):
        runs = [run("a", {"arm": "base"}, accuracy=0.79, correct=79, n=100), run("b", {"arm": "warm"}, accuracy=0.81, correct=81, n=100)]
        c = G.chart_data({"y": "accuracy", "x": "arm", "baseline": {"arm": "base"}}, runs, PROJECT)
        self.assertEqual([x["err"] for x in c["cells"]], ["binomial", "binomial"])
        self.assertAlmostEqual(c["cells"][0]["lo"], 0.7002, places=3)
        self.assertEqual(G.rule_problems(c), [])

    def test_no_range_and_no_control_group_are_said(self):
        runs = [run("a", {"arm": "base"}, accuracy=0.79), run("b", {"arm": "warm"}, accuracy=0.81)]
        c = G.chart_data({"y": "accuracy", "x": "arm"}, runs, PROJECT)
        self.assertEqual((c["has_error"], c["has_baseline"]), (False, False))
        probs = " | ".join(G.rule_problems(c))
        self.assertIn("没有对照组", probs)
        self.assertIn("没有误差范围：base、warm", probs)
        c = G.chart_data({"y": "accuracy", "x": "arm", "baseline": {"arm": "nothing"}}, runs, PROJECT)   # matches no run
        self.assertFalse(c["has_baseline"])
        many = seeds("base", [0.78, 0.80]) + seeds("warm", [0.80, 0.84])
        off = G.chart_data({"y": "accuracy", "x": "arm", "baseline": {"arm": "base"}, "error": "none"}, many, PROJECT)
        self.assertIn("图表说明里关掉了", G.rule_problems(off)[0])
        self.assertEqual([x["lo"] for x in off["cells"]], [None, None])

    def test_which_runs(self):
        runs = seeds("base", [0.7, 0.8], model="m1") + seeds("warm", [0.8, 0.9], model="m2") + [
            run("dead", {"arm": "warm"}, status="被中断", accuracy=0.1), run("smoke", {"arm": "warm"}, kind="smoke", accuracy=0.1)]
        c = G.chart_data({"y": "accuracy", "x": "arm", "where": {"model": ["m2", "m9"]}}, runs, PROJECT)
        self.assertEqual(cells(c), [("warm", None, 0.85, "runs", 2, False)])                 # unfinished runs and smoke tests never count
        c = G.chart_data({"y": "accuracy"}, runs[:2], PROJECT)                               # no x: a bar per run
        self.assertEqual([x["x"] for x in c["cells"]], ["base-s1", "base-s2"])

    def test_colour_follows_the_value_not_its_rank(self):
        everything = seeds("base", [0.7], model="m1") + seeds("warm", [0.8], model="m2") + seeds("long", [0.9], model="m3")
        for i, r in enumerate(everything):
            r["run"]["started"] = "2026-11-0%dT00:00:00Z" % (i + 1)
        d = dict(PROJECT, runs=everything)
        some = G.chart_data({"y": "accuracy", "x": "arm", "color": "model"}, everything[1:], d)
        self.assertEqual([(x["color"], x["ci"]) for x in some["cells"]], [("m2", 1), ("m3", 2)])   # m1 is not shown; m2 keeps its colour
        self.assertEqual(some["colors"], ["m2", "m3"])
        d2 = dict(d, setup={"methods": [{"id": "m3"}]})
        self.assertEqual(G.color_order("model", everything, d2["setup"]), ["m3", "m1", "m2"])        # setup.json's methods come first
        lots = [run("r%02d" % i, {"arm": "a", "model": "m%02d" % i}, accuracy=0.5) for i in range(10)]
        c = G.chart_data({"y": "accuracy", "x": "arm", "color": "model"}, lots, {"runs": lots})
        self.assertIn("超过 8 类", " ".join(c["problems"]))
        self.assertEqual(c["cells"][-1]["ci"], 8)

    def test_numeric_axis_facets_and_scatter(self):
        runs = [run("a", {"steps": 1000, "set": "x"}, accuracy=0.8, cost=2.0), run("b", {"steps": 200, "set": "x"}, accuracy=0.7, cost=1.0),
                run("c", {"steps": 200, "set": "y"}, accuracy=0.6)]
        c = G.chart_data({"type": "line", "y": "accuracy", "x": "steps", "facet": "set"}, runs)
        self.assertEqual([(x["facet"], x["x"]) for x in c["cells"]], [("x", "200"), ("x", "1000"), ("y", "200")])
        s = G.chart_data({"type": "scatter", "y": "accuracy", "x_metric": "cost", "x": "steps"}, runs)
        self.assertEqual([(x["x"], x["xv"], x["value"]) for x in s["cells"]], [("200", 1.0, 0.7), ("1000", 2.0, 0.8)])   # of the two runs at 200, only the one with a cost is a point
        self.assertEqual(s["cells"][0]["n"], 1)
        self.assertIn("散点图要写 x_metric", G.chart_data({"type": "scatter", "y": "accuracy"}, runs)["problems"][0])

    def test_step_curves(self):
        pts = [{"step": i, "loss": 1 / (i + 1)} for i in range(500)]
        runs = [run("a", {"arm": "base"}, series={"keys": ["loss"], "points": pts}), run("b", {"arm": "warm"}, series={"keys": ["loss"], "points": pts[:3]}),
                run("c", {"arm": "none"})]
        c = G.chart_data({"type": "line", "x": "step", "y": "loss", "color": "arm"}, runs, {"runs": runs})
        self.assertEqual([(s["run"], s["label"], s["ci"], len(s["points"])) for s in c["series"]], [("a", "base", 0, 200), ("b", "warm", 1, 3)])
        self.assertEqual((c["series"][0]["points"][0], c["series"][0]["points"][-1][0], c["cells"]), ([0, 1.0], 499, []))
        self.assertEqual(G.rule_problems(c), [])                                              # a curve is not a comparison
        self.assertIn("metrics.jsonl 里没有", G.chart_data({"type": "line", "x": "step", "y": "acc"}, runs)["problems"][0])

    def test_several_test_sets_side_by_side(self):
        def two(rid, config, **groups):   # a run with numbers in more than one test set
            r = run(rid, config)
            r["run"]["metrics"] = groups
            return r
        wrong = two("audit-wrong", {"arm": "x"}, wrong={"share": 0.5, "k": 21, "n": 42})
        right = two("audit-right", {"arm": "x"}, right={"share": 0.02, "k": 1, "n": 50})
        d = {"project": {"display": {"ratio": {"share": ["k", "n"]}}}}
        spec = {"y": "share", "group": ["wrong", "right"], "x": "@group", "baseline": {"@group": "right"}}
        c = G.chart_data(spec, [right, wrong], d)
        self.assertEqual(c["problems"], [])
        self.assertEqual((c["group"], c["groups"]), ("wrong", ["wrong", "right"]))
        self.assertEqual(cells(c), [("wrong", None, 0.5, "binomial", 1, False), ("right", None, 0.02, "binomial", 1, True)])   # in the order listed
        self.assertEqual([x["group"] for x in c["cells"]], ["wrong", "right"])
        self.assertEqual([round(x["hi"], 3) for x in c["cells"]], [0.645, 0.105])   # each from the counts of its own test set
        self.assertEqual(G.rule_problems(c), [])
        # one run with numbers in both test sets: as colour, next to a setting on the x axis
        both = [two("m1", {"model": "a"}, dev={"share": 0.4, "k": 4, "n": 10}, test={"share": 0.6, "k": 6, "n": 10}),
                two("m2", {"model": "b"}, dev={"share": 0.5, "k": 5, "n": 10}, test={"share": 0.7, "k": 7, "n": 10})]
        c = G.chart_data({"y": "share", "group": ["dev", "test"], "x": "model", "color": "@group", "baseline": {"model": "a"}}, both, d)
        self.assertEqual([(x["x"], x["color"], x["value"], x["ci"], x["baseline"]) for x in c["cells"]],
                         [("a", "dev", 0.4, 0, True), ("a", "test", 0.6, 1, True), ("b", "dev", 0.5, 0, False), ("b", "test", 0.7, 1, False)])
        self.assertEqual(c["colors"], ["dev", "test"])
        only = G.chart_data({"y": "share", "group": ["dev", "test"], "x": "@group", "color": "model", "where": {"@group": "test"}}, both, d)
        self.assertEqual([(x["x"], x["color"]) for x in only["cells"]], [("test", "a"), ("test", "b")])
        # several test sets and nothing that tells them apart: not drawn, never averaged into one cell
        mixed = G.chart_data({"y": "share", "group": ["dev", "test"], "x": "model"}, both, d)
        self.assertEqual(mixed["cells"], [])
        self.assertIn("@group", mixed["problems"][0])
        for bad in ([], ["dev", ""], ["dev", "dev"], ["dev", 3]):
            self.assertIn("group 要写一个测试集的名字", " | ".join(G.chart_data({"y": "share", "group": bad, "x": "@group"}, both, d)["problems"]), bad)
        # one test set, written as before or as a list of one: the same chart
        one = G.chart_data({"y": "share", "group": "dev", "x": "model"}, both, d)
        self.assertEqual(G.chart_data({"y": "share", "group": ["dev"], "x": "model"}, both, d), one)
        self.assertEqual(([x["group"] for x in one["cells"]], one["groups"]), (["dev", "dev"], ["dev"]))

    def test_badly_written_descriptions_do_not_raise(self):
        runs = seeds("base", [0.7, 0.8])
        for spec, part in (({"_error": "坏了"}, "坏了"), ("x", "JSON 对象"), ({}, "没写 y"), ({"y": "f1"}, "没有可画的数"),
                           ({"y": "accuracy", "colour": "arm"}, "不认识的项：colour"), ({"y": "accuracy", "type": "pie"}, "type「pie」"),
                           ({"y": "accuracy", "where": "arm"}, "where 要写成"), ({"y": "accuracy", "baseline": []}, "baseline 要写成"),
                           ({"y": "accuracy", "error": "sem"}, "error 只能写")):
            self.assertIn(part, " | ".join(G.chart_data(spec, runs, PROJECT)["problems"]), spec)
        self.assertEqual(G.chart_data({"y": "accuracy"}, None)["cells"], [])


class Auto(unittest.TestCase):
    def test_bars_by_the_settings_that_differ(self):
        runs = [run("r%d" % i, {"bench": "b", "strategy": s, "model": m, "workers": 8}, false_allow=0.1 * i, cost=float(i), n=700)
                for i, (s, m) in enumerate([("direct", "big"), ("direct", "small"), ("split", "big"), ("split", "small")], 1)]
        d = {"project": {"display": {"headline": {"group": "test", "metric": "false_allow"}, "cost": "cost"}}, "runs": runs}
        specs = G.auto_specs(runs, d)
        self.assertEqual(specs[0], {"type": "bar", "y": "false_allow", "group": "test", "x": "strategy", "color": "model"})
        self.assertEqual(specs[1], dict(specs[0], type="scatter", x_metric="cost"))
        self.assertEqual(len(specs), 2)
        self.assertEqual(len(G.chart_data(specs[0], runs, d)["cells"]), 4)

    def test_what_is_left_when_there_is_less(self):
        self.assertEqual(G.auto_specs([], {}), [])
        self.assertEqual(G.auto_specs([run("a", {}, status="失败", accuracy=1.0)], {}), [])
        one = [run("a", {"lr": 0.1}, n=10, accuracy=0.5, series={"keys": ["loss"], "points": [{"step": 0, "loss": 1.0}]})]
        self.assertEqual(G.auto_specs(one, {}), [{"type": "bar", "y": "accuracy"}, {"type": "line", "x": "step", "y": "loss"}])
        prefer = [run("a", {"seed": 1, "lr": 0.1}, accuracy=0.5), run("b", {"seed": 2, "lr": 0.2}, accuracy=0.6), run("c", {"seed": 3, "lr": 0.2}, accuracy=0.6),
                  run("d", {"seed": 4, "lr": 0.1}, accuracy=0.6), run("e", {"seed": 5, "lr": 0.1}, accuracy=0.6)]
        self.assertEqual(G.auto_specs(prefer, {})[0], {"type": "bar", "y": "accuracy", "x": "lr"})      # seed differs in every run: not an axis


if __name__ == "__main__":
    unittest.main()
