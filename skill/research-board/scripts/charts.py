"""Charts drawn from run records.

A chart is described, not drawn, by whoever writes the record: a small JSON object in a ```chart block of
a claim card or an attempt says which runs, which metric, what goes on the x axis, what picks the colour,
which runs are the control group. chart_data() turns that and the run records into the numbers of the
chart; the console draws them and lists the same numbers in a table under the drawing, so the two cannot
disagree, and the record checks use the same function. Pure: nothing here reads files or raises on a badly
written description (the result carries "problems" instead).

    {"title": "预热对准确率的影响", "type": "bar", "group": "test", "y": "accuracy",
     "x": "warmup", "color": "model", "facet": "dataset", "where": {"model": ["a", "b"]},
     "baseline": {"warmup": "off"}, "error": "auto"}

group     the test set (the first-level key of the runs' metrics) the numbers are read from; a list of test sets
          puts the same metric of several side by side, and then "@group" stands for "which test set" wherever a
          config key goes: as x, color or facet, and in where and baseline. Each value keeps the range of its own
          test set
type      bar (default): one bar per x value and colour; line: y against a numeric setting, or against the
          training step with "x": "step" (one line per run, from metrics.jsonl); scatter: "x_metric"
          against y, one point per x value and colour
x, color, facet   keys of the runs' config (dotted for nested ones); without x each run is its own bar
where     keeps the runs whose config has these values (a value or a list of values)
baseline  which of the runs are the control group (the same form as where)
error     "auto" (default) or "none"; the range of a cell comes from its runs: two or more runs give their
          mean and their lowest and highest value; one run with a numerator and a denominator
          (project.json display.ratio) gives a 95% binomial interval; otherwise there is none
"""
import json
import math
import re

CHART_TYPES = ("bar", "line", "scatter")
SPEC_KEYS = ("title", "type", "group", "y", "x", "x_metric", "color", "facet", "where", "baseline", "error")
MAX_COLORS = 8          # series colours the console has; more values than this do not get a colour of their own
MAX_STEP_POINTS = 200   # points kept per run of a step curve
MAX_CHARTS = 6          # charts read from one record
GROUP_KEY = "@group"    # where a config key goes, this stands for the test set a number comes from
_BLOCK = re.compile(r"^```chart[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def flat(obj, prefix=""):
    """A nested config as {dotted key: value}; lists and scalars are values."""
    out = {}
    for k, v in (obj.items() if isinstance(obj, dict) else []):
        if isinstance(v, dict):
            out.update(flat(v, "%s%s." % (prefix, k)))
        else:
            out[prefix + str(k)] = v
    return out


def text_of(v):
    """A config value as the label of an axis, a colour or a facet."""
    if v is None:
        return "（没写）"
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def parse_chart_specs(text):
    """The ```chart blocks of a record's text -> [spec]; a block that is not a JSON object becomes
    {"_error": why}. At most MAX_CHARTS are read."""
    out = []
    for m in _BLOCK.finditer((text or "").replace("\r\n", "\n")):
        if len(out) >= MAX_CHARTS:
            break
        try:
            spec = json.loads(m.group(1))
        except ValueError as e:
            out.append({"_error": "图表说明不是合法的 JSON：%s" % e})
            continue
        out.append(spec if isinstance(spec, dict) else {"_error": "图表说明要是一个 JSON 对象"})
    return out


def wilson(k, n, z=1.96):
    """95% interval of a proportion k/n (Wilson score) -> (lo, hi)."""
    if not (_num(k) and _num(n)) or n <= 0 or k < 0 or k > n:
        return None
    p, z2 = k / n, z * z
    mid, half = p + z2 / (2 * n), z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return max(0.0, (mid - half) / (1 + z2 / n)), min(1.0, (mid + half) / (1 + z2 / n))


def run_id(r):
    return str((r.get("run") or {}).get("id") or r.get("id"))


def usable(r):
    """A run a chart may show: finished, and not a smoke test."""
    run = r.get("run") or {}
    return run.get("status") == "完成" and run.get("kind") != "smoke"


def matches(r, where, group=None):
    """Whether a run's config has the values of a where (a value or a list of values per key; compared as text).
    "@group" in a where is about the test set a number comes from: it is compared with `group`, and passed
    over when no group is given (choosing runs, before any number is read)."""
    if not isinstance(where, dict) or not where:
        return False
    cfg = flat((r.get("run") or {}).get("config"))
    for k, want in where.items():
        wants = [text_of(w) for w in (want if isinstance(want, list) else [want])]
        if k == GROUP_KEY:
            if group is not None and group not in wants:
                return False
        elif text_of(cfg.get(k)) not in wants:
            return False
    return True


def color_order(key, all_runs, setup=None):
    """The values of a config key in an order that does not change as runs are added: the methods of
    setup.json first (in its order), then values as they first appeared (by start time, then run id). A
    value keeps its place, so it keeps its colour in every chart of the project."""
    order = [m.get("id") for m in ((setup or {}).get("methods") or []) if isinstance(m, dict) and isinstance(m.get("id"), str)]
    seen = []
    for r in sorted(all_runs or [], key=lambda r: (str((r.get("run") or {}).get("started") or ""), run_id(r))):
        cfg = flat((r.get("run") or {}).get("config"))
        if key in cfg:
            v = text_of(cfg[key])
            if v not in seen:
                seen.append(v)
    return [v for v in order if v in seen] + [v for v in seen if v not in order]


def _metric(r, group, name):
    m = (r.get("run") or {}).get("metrics")
    v = (m.get(group) if group else m) if isinstance(m, dict) else None
    v = v.get(name) if isinstance(v, dict) and isinstance(name, str) else None
    return v if _num(v) else None


def _groups(runs, y):
    """Metric groups that have y, most runs first."""
    n = {}
    for r in runs:
        m = (r.get("run") or {}).get("metrics")
        for g, v in (m.items() if isinstance(m, dict) else []):
            if isinstance(v, dict) and _num(v.get(y)):
                n[g] = n.get(g, 0) + 1
    return sorted(n, key=lambda g: -n[g])


def _display(d):
    disp = ((d or {}).get("project") or {}).get("display")
    return disp if isinstance(disp, dict) else {}


def _ordered(values):
    """Axis order: by number when every value is one, else as first seen."""
    try:
        return sorted(values, key=float)
    except (TypeError, ValueError):
        return list(values)


def chart_data(spec, runs, d=None):
    """The numbers of one chart.

    spec  a chart description (see the module text)
    runs  the scanned runs the chart may use (a card's evidence, an attempt's runs); unfinished runs and
          smoke tests among them are left out
    d     the scanned project: display (ratio, default_group), setup (metric names) and all its runs (colour order)
    -> {"type", "title", "group", "groups", "x", "y", "color", "facet", "x_metric", "better",
        "cells": [{"x", "color", "facet", "group", "value", "lo", "hi", "err", "n", "runs", "baseline", "ci", "xv"}],
        "series": [{"run", "label", "color", "ci", "points": [[step, value]]}]   (step curves only),
        "colors": [value, ...], "has_error", "has_baseline", "problems": [text]}
    err is "runs" (lowest to highest of n runs), "binomial" (one run, 95% interval) or None.
    groups is the test sets read (one, unless the description lists several); group is the first of them. On
    an axis that is "@group" a cell's value is the test set's id, and the cell's "group" says it in any case.
    """
    d = d or {}
    out = {"type": "bar", "title": "", "group": None, "groups": [], "x": None, "y": None, "color": None, "facet": None, "x_metric": None,
           "better": None, "cells": [], "series": [], "colors": [], "has_error": False, "has_baseline": False, "problems": []}
    bad = out["problems"]
    if not isinstance(spec, dict) or spec.get("_error"):
        bad.append(str(spec["_error"]) if isinstance(spec, dict) else "图表说明要是一个 JSON 对象")
        return out
    unknown = [k for k in spec if k not in SPEC_KEYS]
    if unknown:
        bad.append("不认识的项：%s（能写的是 %s）" % ("、".join(map(str, unknown)), "、".join(SPEC_KEYS)))
    kind = spec.get("type", "bar")
    if kind not in CHART_TYPES:
        bad.append("type「%s」不认识（%s）" % (kind, " / ".join(CHART_TYPES)))
        kind = "bar"
    key = lambda k: spec.get(k) if isinstance(spec.get(k), str) and spec.get(k) else None
    y, x, color, facet, xm = key("y"), key("x"), key("color"), key("facet"), key("x_metric")
    out.update(type=kind, title=key("title") or "", x=x, y=y, color=color, facet=facet, x_metric=xm)
    if not y:
        bad.append("没写 y（纵轴的指标）")
        return out
    for m in ((d.get("setup") or {}).get("metrics") or []):
        if isinstance(m, dict) and m.get("id") == y:
            out["better"] = m.get("better") if m.get("better") in ("higher", "lower") else None
    runs = [r for r in runs or [] if usable(r)]
    where = spec.get("where")
    if where is not None:
        if not isinstance(where, dict):
            bad.append("where 要写成 {设置: 值}")
        else:
            runs = [r for r in runs if matches(r, where)]
    order = color_order(color, d.get("runs") or runs, d.get("setup")) if color and color != GROUP_KEY else []
    ci = lambda v: min(order.index(v), MAX_COLORS) if v in order else MAX_COLORS

    if kind == "line" and x == "step":   # training curves: one line per run, no cells
        for r in runs:
            pts = [[p["step"], p[y]] for p in ((r.get("series") or {}).get("points") or []) if _num(p.get(y)) and _num(p.get("step"))]
            if not pts:
                continue
            if len(pts) > MAX_STEP_POINTS:
                idx = sorted({round(i * (len(pts) - 1) / (MAX_STEP_POINTS - 1)) for i in range(MAX_STEP_POINTS)})
                pts = [pts[i] for i in idx]
            cv = text_of(flat((r.get("run") or {}).get("config")).get(color)) if color else run_id(r)
            out["series"].append({"run": run_id(r), "label": cv, "color": cv, "ci": ci(cv) if color else min(len(out["series"]), MAX_COLORS), "points": pts})
        if not out["series"]:
            bad.append("这些运行的 metrics.jsonl 里没有「%s」" % y)
        out["colors"] = list(dict.fromkeys(s["color"] for s in out["series"]))
        return out

    disp = _display(d)
    groups = _groups(runs, y)
    if isinstance(spec.get("group"), list):   # several test sets side by side
        wanted = list(dict.fromkeys(g for g in spec["group"] if isinstance(g, str) and g))
        if not wanted or len(wanted) != len(spec["group"]):
            bad.append("group 要写一个测试集的名字，或者几个名字的列表（不能有空的或重复的）")
    else:
        wanted = [key("group") or (disp.get("default_group") if disp.get("default_group") in groups else None) or (groups[0] if groups else None)]
    group = wanted[0] if wanted else None
    out.update(group=group, groups=[g for g in wanted if g])
    if len(wanted) > 1 and GROUP_KEY not in (x, color, facet):
        bad.append("group 写了 %d 个测试集，但 x、color、facet 里没有 \"@group\"：不同测试集的数不能平均进同一格，"
                   "把其中一个写成 \"@group\"" % len(wanted))
        return out
    if color == GROUP_KEY:
        order = list(wanted)
    if kind == "scatter" and not xm:
        bad.append("散点图要写 x_metric（横轴的指标）")
    if kind == "line" and not x:
        bad.append("折线图要写 x（一个取值是数字的设置，或者 step）")
    ratio = (disp.get("ratio") or {}).get(y) if isinstance(disp.get("ratio"), dict) else None
    ratio = ratio if isinstance(ratio, list) and len(ratio) == 2 else None
    base = spec.get("baseline")
    if base is not None and not (isinstance(base, dict) and base):
        bad.append("baseline 要写成 {设置: 值}，指出哪些运行是对照组")
        base = None

    cells = {}
    for r in runs:
        cfg = flat((r.get("run") or {}).get("config"))
        of = lambda k, g: g if k == GROUP_KEY else text_of(cfg.get(k))
        for g in wanted:
            v = _metric(r, g, y)
            if v is None or (kind == "scatter" and xm and _metric(r, g, xm) is None):   # a point needs both of its numbers
                continue
            if isinstance(where, dict) and where and not matches(r, where, g):          # a where on "@group" leaves test sets out
                continue
            k = (of(facet, g) if facet else None, of(x, g) if x else run_id(r), of(color, g) if color else None)
            cells.setdefault(k, []).append((r, v, g))
    if not cells:
        bad.append("没有可画的数：选中的运行里找不到「%s」%s" % (y, ("（测试集 %s）" % "、".join(g for g in wanted if g)) if group else ""))
        return out
    xs = _ordered(list(dict.fromkeys(k[1] for k in cells)))
    if x == GROUP_KEY:
        xs = [g for g in wanted if g in xs]   # in the order the description lists them
    for (fv, xv, cv), items in sorted(cells.items(), key=lambda kv: (str(kv[0][0]), xs.index(kv[0][1]), ci(kv[0][2]) if color else 0)):
        vals = [v for _, v, _ in items]
        cell = {"x": xv, "color": cv, "facet": fv, "group": items[0][2], "value": sum(vals) / len(vals), "lo": None, "hi": None, "err": None,
                "n": len(vals), "runs": [run_id(r) for r, _, _ in items], "baseline": bool(base) and all(matches(r, base, g) for r, _, g in items),
                "ci": ci(cv) if color else 0, "xv": None}
        if len(vals) >= 2:
            cell.update(lo=min(vals), hi=max(vals), err="runs")
        elif ratio:
            w = wilson(_metric(items[0][0], items[0][2], ratio[0]), _metric(items[0][0], items[0][2], ratio[1]))
            if w:
                cell.update(lo=w[0], hi=w[1], err="binomial")
        if xm:
            xvals = [_metric(r, g, xm) for r, _, g in items]
            xvals = [v for v in xvals if v is not None]
            cell["xv"] = sum(xvals) / len(xvals) if xvals else None
        out["cells"].append(cell)
    if kind == "scatter":
        out["cells"] = [c for c in out["cells"] if c["xv"] is not None]
    out["colors"] = [v for v in order if any(c["color"] == v for c in out["cells"])] if color else []
    if len(out["colors"]) > MAX_COLORS:
        bad.append("颜色分了 %d 类，超过 %d 类：改用 facet 分面，或者用 where 少选几组" % (len(out["colors"]), MAX_COLORS))
    out["has_baseline"] = any(c["baseline"] for c in out["cells"])
    out["has_error"] = bool(out["cells"]) and all(c["err"] for c in out["cells"]) and spec.get("error", "auto") != "none"
    if spec.get("error", "auto") not in ("auto", "none"):
        bad.append("error 只能写 auto 或 none")
    if spec.get("error") == "none":
        out["error_off"] = True
        for c in out["cells"]:
            c.update(lo=None, hi=None, err=None)
    return out


def rule_problems(chart):
    """What a chart that carries a conclusion lacks: a control group and a range on every value. Step
    curves are exempt (they show how a run went, not a comparison)."""
    if chart.get("series") or (chart.get("type") == "line" and chart.get("x") == "step"):
        return []
    out = []
    if chart.get("cells") and not chart.get("has_baseline"):
        out.append("没有对照组（图表说明里写 baseline，指出哪些运行是对照；对照的运行也要在所选的运行里）")
    if chart.get("cells") and not chart.get("has_error"):
        lacking = [c for c in chart["cells"] if not c["err"]]
        out.append("没有误差范围：%s（同一格要有 2 次以上运行，或者运行记录里有分子和分母并在 display.ratio 里写明）"
                   % ("图表说明里关掉了" if chart.get("error_off") else "、".join("%s%s" % (c["x"], (" / " + c["color"]) if c["color"] else "") for c in lacking[:4])))
    return out


def auto_specs(runs, d=None):
    """The charts an attempt gets without anyone describing them: bars of the project's headline metric by
    the settings that differ between its runs, the training curve if the runs logged one, and cost against
    the headline metric if project.json display.cost names the cost metric."""
    d = d or {}
    runs = [r for r in runs or [] if usable(r)]
    if not runs:
        return []
    disp = _display(d)
    head = disp.get("headline") if isinstance(disp.get("headline"), dict) else {}
    primary = [m for m in (disp.get("primary_metrics") or []) if isinstance(m, str)] if isinstance(disp.get("primary_metrics"), list) else []
    y = next((m for m in [head.get("metric")] + primary if isinstance(m, str) and _groups(runs, m)), None)
    if y is None:   # the first number the runs report, counts aside
        for r in runs:
            m = (r.get("run") or {}).get("metrics")
            for g, v in (m.items() if isinstance(m, dict) else []):
                y = y or next((k for k, x in (v.items() if isinstance(v, dict) else []) if _num(x) and k not in ("n", "of")), None)
    specs = []
    if y:
        cfgs = [flat((r.get("run") or {}).get("config")) for r in runs]
        prefer = [k for k in (disp.get("settings") or []) if isinstance(k, str)] if isinstance(disp.get("settings"), list) else []
        keys = prefer + [k for c in cfgs for k in c if k not in prefer]
        varying = []
        for k in dict.fromkeys(keys):
            vals = {text_of(c.get(k)) for c in cfgs}
            if 1 < len(vals) and all(len(v) <= 40 for v in vals) and (k in prefer or len(vals) < len(runs) or len(runs) <= 4):
                varying.append((k, len(vals)))
        spec = {"type": "bar", "y": y}
        if head.get("metric") == y and isinstance(head.get("group"), str) and head["group"] in _groups(runs, y):
            spec["group"] = head["group"]
        if varying:
            spec["x"] = varying[0][0]
            second = next((k for k, n in varying[1:] if n <= MAX_COLORS), None)
            if second:
                spec["color"] = second
        specs.append(spec)
        cost = disp.get("cost")
        if isinstance(cost, str) and cost != y and _groups(runs, cost) and len(runs) > 1:
            specs.append(dict(spec, type="scatter", x_metric=cost))
    curve = next((k for r in runs for k in ((r.get("series") or {}).get("keys") or [])), None)
    if curve:
        specs.append({"type": "line", "x": "step", "y": curve})
    return specs
