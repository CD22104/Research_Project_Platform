"""Questions and claim cards: board/questions/<id>.md and board/claims/<id>.md (+ <id>.samples.jsonl).

A project's main question (project.json) splits into sub-questions; a claim card answers one of them and is
pinned to the runs it rests on. This module holds the pure parts: reading a card's samples, the review
checklist of a card, and the states of cards and questions. Nothing here writes, and nothing here raises on
badly written records: callers get an item that says what is wrong instead.
"""
import hashlib
import json
import re

import charts
import versions

CLAIM_STATUS = ("起草", "待确认", "确认", "被取代")
CLAIM_CHOICES = ("确认", "有意见")          # what the user can answer a 待确认 claim with in the console
CLAIM_SECTIONS = ("一句话结论", "依据的比较", "差多大", "总体图", "别的解释", "局限")  # written by the session, in this order
SAMPLE_ROLES = ("支持", "反例", "拿不准")
SAMPLES_MIN = 3
QUESTION_STATUS = ("已回答", "待确认", "有异议", "过期", "没开始", "存档")
MAX_SAMPLE_ROWS = 50                        # rows read from one <id>.samples.jsonl
MAX_INDEX_ROWS = 200000                     # rows of a run's samples.jsonl looked through when checking a card's samples
SAMPLE_KEYS = ("run", "id", "role", "why", "record")

# what each review item checks, as the console shows it
REVIEW_LABEL = {"sections": "结论、比较、差多大都写了", "evidence": "依据的运行都在、都跑完了",
                "numbers": "数字都引用运行记录", "chart": "总体图：有图、有对照组、有误差范围", "samples": "样本原文（至少 3 条，含反例）",
                "selfcheck": "自查：和预期的对照、别的解释、局限", "fresh": "依据没有过期"}
STALE_NUMBERS = 6                           # numbers compared, old against new, per newer run

_RUN_REF = re.compile(r"\{\{run:([^}\s]+)\}\}")
_ANY_REF = re.compile(r"\{\{[^}]*\}\}")
_FENCE = re.compile(r"```.*?```", re.S)
_CODE = re.compile(r"`[^`\n]*`")
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?\s*[%％]|(?<![A-Za-z0-9_.])\d+\.\d+")
_LEVEL = re.compile(r"\s*(?:置信|区间|CI\b)")   # "95% 区间": a confidence level, not a measurement


def _list(x):
    return x if isinstance(x, list) else []


def _text(x):
    return x.strip() if isinstance(x, str) else ""


def bare_numbers(text, known=()):
    """Measured-looking numbers written by hand: a percentage or a decimal that is not inside {{run:…}}.

    Not reported: whole numbers (counts, steps, dates), anything in backticks or a code block (where set
    numbers such as an expectation or a threshold go), a number glued to a name (v1.5), a confidence level
    (95% 区间), and anything inside one of the known names (model and dataset names from setup.json).
    """
    t = _FENCE.sub(" ", text or "")
    t = _CODE.sub(" ", _ANY_REF.sub(" ", t))
    for name in sorted({k for k in known if isinstance(k, str) and k.strip()}, key=len, reverse=True):
        t = t.replace(name, " ")
    out = []
    for m in _NUMBER.finditer(t):
        s = m.group(0)
        if s[-1] in "%％" and _LEVEL.match(t, m.end()):
            continue
        out.append(re.sub(r"\s+", "", s))
    return out


def run_refs(text):
    """{{run:<run>/<group>/<metric>}} in a text -> [(run, group or None, metric)]; a badly formed one has metric None."""
    out = []
    for spec in _RUN_REF.findall(text or ""):
        parts = spec.split("/")
        if len(parts) < 2:
            out.append((parts[0], None, None))
        else:
            out.append((parts[0], "/".join(parts[1:-1]) or None, parts[-1]))
    return out


def row_digest(row):
    """A sample row as one string that is equal exactly when the JSON values are equal."""
    return hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def claim_digest(body, samples):
    """What the user confirmed: the card's text and its samples. The field block is left out, so a session
    can change status to 确认 after the reply without the card counting as edited."""
    rows = [{k: s.get(k) for k in SAMPLE_KEYS} for s in samples or []]
    return hashlib.sha256((_text(body) + "\n" + row_digest(rows)).encode()).hexdigest()


def read_claim_samples(path):
    """claims/<id>.samples.jsonl -> {"rows": [{"run", "id", "role", "why", "record"}], "bad": n}.
    One sample per line, copied as it is from the run; a line that is not a JSON object counts as bad."""
    rows, bad = [], 0
    with open(path, "rb") as f:
        for line in f:
            if not line.strip():
                continue
            if len(rows) + bad >= MAX_SAMPLE_ROWS:
                break
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if not isinstance(row, dict):
                bad += 1
                continue
            rows.append({k: row.get(k) for k in SAMPLE_KEYS})
    return {"rows": rows, "bad": bad}


def read_sample_index(path):
    """A run's samples.jsonl -> {sample id: digest of the row}, to compare a card's samples with."""
    out = {}
    with open(path, "rb") as f:
        for i, line in enumerate(f):
            if i >= MAX_INDEX_ROWS:
                break
            if not line.endswith(b"\n") or not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("id"), (str, int)) and not isinstance(row.get("id"), bool):
                out.setdefault(str(row["id"]), row_digest(row))
    return out


SAMPLE_CHECKS = ("一致", "不一致", "运行里没留这条", "没有这次运行", "没写清楚")


def check_sample(sample, index_of):
    """How one of a card's samples compares with the run it names. index_of(run id) gives that run's
    {sample id: digest} (read_sample_index), {} when the run kept no samples, None when there is no such run."""
    run, sid, record = sample.get("run"), sample.get("id"), sample.get("record")
    if not (isinstance(run, str) and run and isinstance(sid, (str, int)) and not isinstance(sid, bool) and isinstance(record, dict)):
        return "没写清楚"
    index = index_of(run)
    if index is None:
        return "没有这次运行"
    have = index.get(str(sid))
    if have is None:
        return "运行里没留这条"
    return "一致" if have == row_digest(record) else "不一致"


def _run_table(d):
    return {str((r.get("run") or {}).get("id") or r.get("id")): r for r in d.get("runs") or []}


def known_names(setup):
    """Names from setup.json whose digits are not measurements (a model called "M 5.5"), and the way such a
    name is shortened in a sentence: its last words ("Claude Sonnet 5.5" is also written "Sonnet 5.5"). A
    shortened form starts with a word that has a letter and keeps a digit, so a bare "5.5" is never one."""
    out = []
    for key in ("models", "datasets", "methods"):
        for x in _list((setup or {}).get(key)):
            if isinstance(x, dict):
                out += [x.get(k) for k in ("id", "name", "version") if isinstance(x.get(k), str)]
    for name in list(out):
        words = name.split()
        for i in range(1, len(words)):
            tail = " ".join(words[i:])
            if any(ch.isalpha() for ch in words[i]) and any(ch.isdigit() for ch in tail) and tail not in out:
                out.append(tail)
    return out


def _started(r):
    return str((r.get("run") or {}).get("started") or "")


def _metric_groups(r):
    m = (r.get("run") or {}).get("metrics")
    return {g: v for g, v in (m.items() if isinstance(m, dict) else []) if isinstance(v, dict)}


def run_datasets(r):
    """The datasets a run used: what it declared (run.json datasets, from boardrun's Run(datasets=...)), else
    the names of its metric groups (a group is named after its dataset)."""
    declared = (r.get("run") or {}).get("datasets")
    if isinstance(declared, list):
        return [x for x in declared if isinstance(x, str) and x]
    return list(_metric_groups(r))


def run_when(r):
    """When a run's work was done: backfill.at for a run that re-records earlier work, else when it started."""
    back = (r.get("run") or {}).get("backfill")
    at = back.get("at") if isinstance(back, dict) else None
    return at if isinstance(at, str) and at else _started(r)


def claim_stale(claim, d):
    """Why what a card rests on is out of date: [{"why", …}], empty when nothing says so. The card is never
    changed: the user sees the reasons, with old numbers next to new ones, and decides.

    新运行    a finished run that is not in the evidence has the same settings as an evidence run (the keys of
              project.json display.settings; the same kind, a test set in common) and its work was done after
              it (run_when: a run that re-records earlier work counts from when that work was done):
              {"why", "run": the newer run, "of": the evidence run, "numbers": [{"group", "metric", "old", "new"}]}
    数据版本  the newest run that recorded a fingerprint of a dataset recorded a different one than an
              evidence run that used the dataset (run_datasets) did; "newest" is by when the record was made,
              since a fingerprint is of the files as they were then:
              {"why", "dataset", "run": the evidence run, "latest": that newest run}
    指标代码  the same for the fingerprint of the metric code: {"why", "run", "latest"}
    Without display.settings the first cannot be told; without fingerprints (runs started before boardrun
    recorded them, or setup.json names no paths) the other two cannot: see cannot_tell().
    """
    runs = _run_table(d)
    evidence = [e for e in _list((claim.get("meta") or {}).get("evidence")) if isinstance(e, str) and e in runs]
    usable = sorted((r for r in d.get("runs") or [] if charts.usable(r)), key=lambda r: (_started(r), charts.run_id(r)))
    out = []
    disp = ((d.get("project") or {}).get("display") or {}) if isinstance((d.get("project") or {}).get("display"), dict) else {}
    keys = [k for k in disp.get("settings") or [] if isinstance(k, str)] if isinstance(disp.get("settings"), list) else []
    cited = {}
    for rid, group, metric in run_refs(claim.get("body") or ""):
        cited.setdefault(rid, []).append((group, metric))
    drawn = [(g, ch.get("y")) for ch in _list(claim.get("charts")) if ch.get("y") for g in (_list(ch.get("groups")) or [ch.get("group")])]
    sig = lambda r: tuple(charts.text_of(charts.flat((r.get("run") or {}).get("config")).get(k)) for k in keys)
    for e in evidence:
        E = runs[e]
        if not keys:
            break
        newer = [r for r in usable if charts.run_id(r) not in evidence and (r.get("run") or {}).get("kind") == (E.get("run") or {}).get("kind")
                 and sig(r) == sig(E) and run_when(r) > run_when(E) and set(_metric_groups(r)) & set(_metric_groups(E))]
        if not newer:
            continue
        newer.sort(key=lambda r: (run_when(r), charts.run_id(r)))
        R, old, new = newer[-1], _metric_groups(E), _metric_groups(newer[-1])
        want = [gm for gm in dict.fromkeys(cited.get(e, []) + drawn) if gm[0] in old and gm[0] in new]
        if not want:
            want = [(g, m) for g in old if g in new for m in old[g] if m not in ("n", "of")]
        numbers = [{"group": g, "metric": m, "old": old[g].get(m), "new": new[g].get(m)} for g, m in want[:STALE_NUMBERS]
                   if isinstance(old[g].get(m), (int, float)) and isinstance(new[g].get(m), (int, float))]
        out.append({"why": "新运行", "run": charts.run_id(R), "of": e, "numbers": numbers})

    def pins(r):
        p = (r.get("run") or {}).get("pins")
        return p if isinstance(p, dict) else {}

    latest_data, latest_code = {}, None
    for r in usable:   # oldest first, so the newest that recorded one wins
        for g, sha in (pins(r).get("data") or {}).items() if isinstance(pins(r).get("data"), dict) else []:
            if isinstance(sha, str):
                latest_data[g] = (charts.run_id(r), sha)
        if isinstance(pins(r).get("metric_code"), str):
            latest_code = (charts.run_id(r), pins(r)["metric_code"])
    for e in evidence:
        mine = pins(runs[e])
        for g in run_datasets(runs[e]):
            sha = (mine.get("data") or {}).get(g) if isinstance(mine.get("data"), dict) else None
            if isinstance(sha, str) and g in latest_data and latest_data[g][1] != sha:
                out.append({"why": "数据版本", "dataset": g, "run": e, "latest": latest_data[g][0]})
        if isinstance(mine.get("metric_code"), str) and latest_code and latest_code[1] != mine["metric_code"]:
            out.append({"why": "指标代码", "run": e, "latest": latest_code[0]})
    return out


def cannot_tell(claim, d):
    """What staleness cannot be checked for a card, as text for its page: [text]."""
    runs, out = _run_table(d), []
    disp = (d.get("project") or {}).get("display")
    if not (isinstance(disp, dict) and isinstance(disp.get("settings"), list) and disp["settings"]):
        out.append("项目没写 display.settings，判断不了有没有同配置的新运行")
    blind = [e for e in _list((claim.get("meta") or {}).get("evidence")) if isinstance(e, str) and e in runs
             and not isinstance((runs[e].get("run") or {}).get("pins"), dict)]
    if blind:
        out.append("这些运行没有记数据和指标代码的指纹，它们变没变查不了：%s" % "、".join(blind))
    for e in _list((claim.get("meta") or {}).get("evidence")):
        pins = (runs[e].get("run") or {}).get("pins") if isinstance(e, str) and e in runs else None
        if not isinstance(pins, dict):
            continue
        used, data = run_datasets(runs[e]), pins.get("data") if isinstance(pins.get("data"), dict) else {}
        lacking = [g for g in used if not isinstance(data.get(g), str)]
        if lacking:   # the run has fingerprints, but not of what it used: nothing would ever say this data changed
            out.append("运行「%s」用的数据集「%s」没有指纹，它变没变查不了：分组名要和 setup.json 里写了 path 的数据集 id 一样，"
                       "或者启动运行时用 datasets 声明用了哪些数据集" % (e, "、".join(lacking)))
    return out


def stale_text(s):
    if s.get("why") == "新运行":
        return "运行「%s」和依据里的「%s」配置相同，而且更新" % (s.get("run"), s.get("of"))
    if s.get("why") == "数据版本":
        return "数据集「%s」变了：依据的运行「%s」用的版本和最新的运行「%s」不同" % (s.get("dataset"), s.get("run"), s.get("latest"))
    return "算指标的代码变了：依据的运行「%s」用的版本和最新的运行「%s」不同" % (s.get("run"), s.get("latest"))


def claim_review(claim, d):
    """The checklist a claim card has to pass before the user confirms it.

    claim  a scanned card: {"meta", "sections", "samples": [{…, "check"}], "samples_bad"}
    d      the scanned project (runs, setup)
    -> {"pass": bool, "items": [{"key", "label", "ok", "note"}]}; note says what is missing.
    Computed on every scan and never stored, so it cannot go out of date.
    """
    meta, secs = claim.get("meta") or {}, claim.get("sections") or {}
    runs = _run_table(d)
    items = []

    def item(key, problems):
        items.append({"key": key, "label": REVIEW_LABEL[key], "ok": not problems, "note": "；".join(problems)})

    item("sections", ["缺「%s」" % s for s in ("一句话结论", "依据的比较", "差多大") if not _text(secs.get(s))])

    evidence, bad = [e for e in _list(meta.get("evidence")) if isinstance(e, str)], []
    if not evidence:
        bad.append("evidence 是空的：写这条结论依据的运行编号")
    for e in evidence:
        run = (runs.get(e) or {}).get("run")
        if run is None:
            bad.append("运行「%s」不存在" % e)
        elif run.get("status") != "完成":
            bad.append("运行「%s」没有跑完（%s）" % (e, run.get("status") or "没写状态"))
        elif run.get("kind") == "smoke":
            bad.append("运行「%s」是冒烟测试，不能当依据" % e)
    item("evidence", bad)

    bad, known = [], known_names(d.get("setup"))
    for s in ("一句话结论", "差多大"):
        nums = bare_numbers(secs.get(s), known)
        if nums:
            bad.append("「%s」里有没有出处的数 %s：测出来的数用 {{run:…}} 引用，预期、阈值这类定下来的数写进反引号"
                       % (s, "、".join(nums[:5])))
    for rid, group, metric in run_refs(claim.get("body") or "\n".join(str(v) for v in secs.values())):
        m = ((runs.get(rid) or {}).get("run") or {}).get("metrics")
        v = (m.get(group) if group else m) if isinstance(m, dict) else None
        v = v.get(metric) if isinstance(v, dict) and metric else None
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            bad.append("{{run:%s}} 在运行记录里找不到这个数" % "/".join(x for x in (rid, group, metric) if x))
        elif rid not in evidence:
            bad.append("引用了运行「%s」的数，但它不在 evidence 里" % rid)
    item("numbers", list(dict.fromkeys(bad)))

    drawn, bad = _list(claim.get("charts")), []
    if not drawn:
        bad.append("「总体图」里没有图表说明（```chart 代码块，从 evidence 的运行实时画）")
    elif all(ch.get("series") for ch in drawn):
        bad.append("只有训练曲线，没有比较各组的图")
    for i, ch in enumerate(drawn, 1):
        bad += ["图 %d：%s" % (i, p) for p in _list(ch.get("problems")) + charts.rule_problems(ch)]
    item("chart", bad)

    samples, bad = _list(claim.get("samples")), []
    if claim.get("samples_bad"):
        bad.append("样本文件里有 %d 行不是 JSON 对象" % claim["samples_bad"])
    if len(samples) < SAMPLES_MIN:
        bad.append("只有 %d 条样本，至少 %d 条" % (len(samples), SAMPLES_MIN))
    if not any(s.get("role") == "反例" for s in samples):
        bad.append("没有反例")
    for s in samples:
        name = "%s / %s" % (s.get("run"), s.get("id"))
        if s.get("role") not in SAMPLE_ROLES:
            bad.append("样本 %s 的 role 要写 %s 之一" % (name, " / ".join(SAMPLE_ROLES)))
        if s.get("check") == "不一致":
            bad.append("样本 %s 和运行里的原文不一致" % name)
        elif s.get("check") == "运行里没留这条":
            bad.append("样本 %s：运行里没留这条，核对不了" % name)
        elif s.get("check") == "没有这次运行":
            bad.append("样本 %s：没有这次运行" % name)
        elif s.get("check") != "一致":
            bad.append("样本 %s 没写清楚：每行要有 run、id、role 和原样的 record" % name)
        elif s.get("run") not in evidence:
            bad.append("样本 %s 的运行不在 evidence 里" % name)
    item("samples", bad)

    bad = ["缺「%s」" % s for s in ("别的解释", "局限") if not _text(secs.get(s))]
    if _text(secs.get("差多大")) and "预期" not in secs["差多大"]:
        bad.append("「差多大」里没有和预期对照（预期是什么、结果落在哪）")
    item("selfcheck", bad)

    item("fresh", [stale_text(s) for s in _list(claim.get("stale"))])
    return {"pass": all(i["ok"] for i in items), "items": items}


def live_answer(card, answers):
    """The user's reply to a card, if it still applies. A 确认 always does (a card edited after it is reported,
    not un-confirmed). A 有意见 was given on the text as it then was: once the card is revised it no longer
    counts, and the card waits for the user again."""
    i = (card.get("meta") or {}).get("id")
    a = (answers or {}).get("c:" + i) if isinstance(i, str) else None
    if not a or a.get("answer") not in CLAIM_CHOICES:
        return None
    if a["answer"] == "有意见" and a.get("digest") and card.get("digest") and a["digest"] != card["digest"]:
        return None
    return a


def claim_states(claims, answers):
    """{claim id: 起草 / 待确认 / 有异议 / 确认 / 被取代}. A reply in the console counts at once, before any
    session changes the file; a card replaced by a confirmed one is 被取代."""
    state = {}
    for c in claims or []:
        m = c.get("meta") or {}
        i = m.get("id")
        if not isinstance(i, str):
            continue
        s = m.get("status") if m.get("status") in CLAIM_STATUS else "起草"
        a = live_answer(c, answers)
        if s == "待确认" and a:
            s = "确认" if a["answer"] == "确认" else "有异议"
        state[i] = s
    for c in claims or []:
        m = c.get("meta") or {}
        if state.get(m.get("id")) == "确认":
            for old in _list(m.get("replaces")):
                if old in state and old != m.get("id"):
                    state[old] = "被取代"
    return state


def one_line(claim):
    """The card's 一句话结论: its first line of prose, as plain text for lists and to-dos (the marks of
    inline code and bold are taken off: nothing renders them there)."""
    for line in _text(((claim.get("sections") or {}).get("一句话结论"))).split("\n"):
        line = line.strip().lstrip("-*").strip()
        if line:
            return re.sub(r"\*\*([^*\n]+)\*\*", r"\1", re.sub(r"`([^`\n]+)`", r"\1", line))
    return ""


def question_states(questions, claims, answers, stale=(), archived=()):
    """{question id: {"status", "claim", "claims", "children"}}.

    status    有异议 (the user objected to a card) / 待确认 (a card waits for the user) / 过期 (the confirmed card
              is in `stale`) / 已回答 / 没开始; what needs the user comes first. A question whose version is in
              `archived` (ids of versions set aside) is 存档 unless a card of it still waits for the user
    claim     the card to show on the question's row: the confirmed one, else the one waiting
    claims    every card answering this question that is not replaced, drafts included
    children  {status: n} over the direct sub-questions
    """
    states = claim_states(claims, answers)
    by_q = {}
    for c in claims or []:
        m = c.get("meta") or {}
        if isinstance(m.get("id"), str) and isinstance(m.get("question"), str) and states.get(m["id"]) != "被取代":
            by_q.setdefault(m["question"], []).append(m["id"])
    out = {}
    for q in questions or []:
        i = (q.get("meta") or {}).get("id")
        if not isinstance(i, str):
            continue
        ids = by_q.get(i, [])
        of = lambda s: [c for c in ids if states[c] == s]
        confirmed, waiting, objected = of("确认"), of("待确认"), of("有异议")
        if objected:
            status = "有异议"
        elif waiting:
            status = "待确认"
        elif confirmed:
            status = "过期" if any(c in stale for c in confirmed) else "已回答"
        else:
            status = "没开始"
        if q.get("version") is not None and q.get("version") in archived and status not in ("有异议", "待确认"):
            status = "存档"
        show = (confirmed or objected or waiting or [None])[-1]
        out[i] = {"status": status, "claim": show, "claims": ids, "children": {}}
    for q in questions or []:
        m = q.get("meta") or {}
        if m.get("id") in out and m.get("parent") in out and m["parent"] != m["id"]:
            kids = out[m["parent"]]["children"]
            kids[out[m["id"]]["status"]] = kids.get(out[m["id"]]["status"], 0) + 1
    return out


# ---- core attempts (core: true): the plan before the runs start, and a review before the conclusion is confirmed
PLAN_ITEMS = ("指标", "数据划分", "测试集只在最后用一次", "对照组")
_PLAN_LINE = re.compile(r"^\s*[-*]?\s*\**\s*(%s)\s*\**\s*[:：]\s*\**\s*(.*)$" % "|".join(PLAN_ITEMS))
CORE_OPEN = ("计划中", "进行中")
ATTEMPT_POSITIVE = ("成功", "部分成功")     # the conclusions a core attempt's review stands in front of
ATTEMPT_REVIEW_LABEL = {"numbers": "一页纸「结果」里的数字都引用运行记录", "example": "有一条例子", "error": "总体图有误差范围"}
MAX_REVIEW_ROWS = 20


def is_core(meta):
    """core: true (anything but an explicit false counts, as boardrun reads it)."""
    return (meta or {}).get("core") not in (None, "false")


def parse_plan(text):
    """The 方案清单 section of an attempt -> {item: text} for the four fixed items."""
    out = {}
    for line in (text or "").split("\n"):
        m = _PLAN_LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2).strip().rstrip("*").strip()
    return out


def plan_problems(meta, sections):
    """A core attempt that has not concluded yet: its plan says the metric, the data split, that the test set
    is used once at the end, and the control group. [message]"""
    if not is_core(meta) or (meta or {}).get("status") not in CORE_OPEN:
        return []
    if "方案清单" not in (sections or {}):
        return ["核心实验没有「方案清单」一节：开跑前写清 %s（每项一行）" % "、".join(PLAN_ITEMS)]
    plan = parse_plan(sections["方案清单"])
    return ["「方案清单」缺「%s」" % k for k in PLAN_ITEMS if not plan.get(k)]


def attempt_review(attempt, d):
    """What a core attempt has to pass before the user confirms 成功 or 部分成功: the numbers in its one-pager's
    结果 come from run records, it has an example, and a chart of its runs has a range on every value.
    -> {"pass", "items": [{"key", "label", "ok", "note"}]}, like a card's review."""
    secs, op = attempt.get("sections") or {}, attempt.get("onepager") or {}
    items = []

    def item(key, problems):
        items.append({"key": key, "label": ATTEMPT_REVIEW_LABEL[key], "ok": not problems, "note": "；".join(problems)})

    result = op.get("结果") or {}
    nums = bare_numbers("%s\n%s" % (result.get("text") or "", result.get("extra") or ""), known_names(d.get("setup")))
    item("numbers", ["有没有出处的数 %s：测出来的数用 {{run:…}} 引用，预期、阈值这类定下来的数写进反引号" % "、".join(nums[:5])] if nums else [])
    example = _text(secs.get("例子"))
    item("example", [] if example and not example.startswith("没有可展示的样例") else ["「例子」一节没有真实样例"])
    compared = [ch for ch in _list(attempt.get("charts")) if ch.get("cells")]
    item("error", [] if any(ch.get("has_error") for ch in compared)
         else ["没有一张图的每个值都有误差范围（同一格要有 2 次以上运行，或者运行记录里有分子和分母并在 display.ratio 里写明）"])
    return {"pass": all(i["ok"] for i in items), "items": items}


def read_reviews(path):
    """claims/<id>.review.jsonl -> the reviews others wrote for a card, oldest first:
    [{"by", "at", "pass", "items": [{"label", "ok", "note"}], "note"}]. A place kept for a reviewing session;
    nothing reads these to decide anything yet."""
    out = []
    with open(path, "rb") as f:
        for line in f:
            if len(out) >= MAX_REVIEW_ROWS:
                break
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("by"), str):
                items = [{"label": str(i.get("label") or i.get("key") or ""), "ok": bool(i.get("ok")), "note": str(i.get("note") or "")}
                         for i in _list(row.get("items")) if isinstance(i, dict)]
                out.append({"by": row["by"], "at": row.get("at") if isinstance(row.get("at"), str) else None,
                            "pass": bool(row.get("pass")), "items": items, "note": str(row.get("note") or "")})
    return out


def stale_ids(d):
    """Cards whose evidence is out of date and that still ask for something: not the cards of a version the
    user has set aside (版本存档). Those keep their reasons on the card (c["stale"]) and are left alone."""
    archived = versions.archived_versions(d)
    return {c["meta"]["id"] for c in d.get("claims") or [] if c.get("stale") and isinstance(c["meta"].get("id"), str)
            and not versions.is_archived(d, c, archived)}


def changes_since(d, since):
    """What happened in a project since the user last said they had looked (an ISO time, or None for never):
    {"since", "cards_new": [id], "cards_stale": [id], "runs_done": [[attempt id or None, n]]}.
    cards_new   cards that are past drafting and whose file changed after `since`
    cards_stale confirmed cards that are out of date now (listed until a new card replaces them)
    runs_done   finished runs (smoke tests aside) that ended after `since`, counted per attempt
    """
    states = claim_states(d.get("claims") or [], d.get("answers") or {})
    try:
        t = None if since is None else __import__("calendar").timegm(__import__("time").strptime(since, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        t = None
    new = [c["meta"]["id"] for c in d.get("claims") or [] if states.get(c["meta"].get("id")) in ("待确认", "有异议", "确认")
           and (t is None or (c.get("mtime") or 0) >= t + 1)]   # the mark's time is in whole seconds: what changed within that second was on the page
    stale = [i for i in sorted(stale_ids(d)) if states.get(i) == "确认"]
    done = {}
    for r in d.get("runs") or []:
        ended = (r.get("run") or {}).get("ended")
        if charts.usable(r) and isinstance(ended, str) and (since is None or t is None or ended > since):
            a = (r.get("run") or {}).get("attempt")
            done[a] = done.get(a, 0) + 1
    return {"since": since if t is not None else None, "cards_new": new, "cards_stale": stale,
            "runs_done": sorted(done.items(), key=lambda kv: -kv[1])}


def problems(d):
    """What a session writing questions/ and claims/ can fix: [(where, what)]. Quiet for a project that has neither."""
    out = []
    questions, claims = d.get("questions") or [], d.get("claims") or []
    asking = stale_ids(d)   # stale cards that still ask for a new card: not those of a version set aside
    q_ids = {q["meta"].get("id") for q in questions if isinstance(q["meta"].get("id"), str)}
    c_ids = {c["meta"].get("id") for c in claims if isinstance(c["meta"].get("id"), str)}
    parent = {q["meta"]["id"]: q["meta"].get("parent") for q in questions if isinstance(q["meta"].get("id"), str)}
    for q in questions:
        m, f = q["meta"], q["file"]
        if not isinstance(m.get("id"), str):
            out.append((f, "没有 id（字段区写 id: <英文短名>，和文件名一致）"))
            continue
        if f != "questions/%s.md" % m["id"]:
            out.append((f, "文件名要和 id 一致：questions/%s.md" % m["id"]))
        if not _text(m.get("title")):
            out.append((f, "没有 title：把子问题本身写成一句话"))
        if m.get("parent") is not None and m["parent"] not in q_ids:
            out.append((f, "parent「%s」不是 questions/ 里的子问题" % m["parent"]))
        seen, p = {m["id"]}, m.get("parent")
        while isinstance(p, str) and p in parent:
            if p in seen:
                out.append((f, "parent 绕成了一圈：子问题不能是自己的上一层"))
                break
            seen.add(p)
            p = parent[p]
        if "status" in m:
            out.append((f, "子问题不写 status：状态由程序按挂着的结论卡算"))
    for a in d.get("attempts") or []:
        for q in _list(a["meta"].get("questions")):
            if q not in q_ids:
                out.append((a["file"], "questions 里的「%s」不是 questions/ 里的子问题" % q))
        for msg in plan_problems(a.get("meta"), a.get("sections")):
            out.append((a["file"], msg))
        if is_core(a.get("meta")) and a["meta"].get("status") == "待确认" and a["meta"].get("proposed") in ATTEMPT_POSITIVE:
            for it in ((d.get("attempt_reviews") or {}).get(a["meta"].get("id")) or {}).get("items") or []:
                if not it["ok"]:
                    out.append((a["file"], "核心实验的检查没过（%s）：%s" % (it["label"], it["note"])))
    answers, reviews = d.get("answers") or {}, d.get("claim_reviews") or {}
    for c in claims:
        m, f = c["meta"], c["file"]
        if not isinstance(m.get("id"), str):
            out.append((f, "没有 id（字段区写 id: <英文短名>，和文件名一致）"))
            continue
        i = m["id"]
        if f != "claims/%s.md" % i:
            out.append((f, "文件名要和 id 一致：claims/%s.md" % i))
        if m.get("status") not in CLAIM_STATUS:
            out.append((f, "status「%s」不认识（%s）" % (m.get("status"), " / ".join(CLAIM_STATUS))))
        if not isinstance(m.get("question"), str):
            out.append((f, "没写 question：这条结论回答哪个子问题（questions/ 里的 id）"))
        elif m["question"] not in q_ids:
            out.append((f, "question「%s」不是 questions/ 里的子问题" % m["question"]))
        for old in _list(m.get("replaces")):
            if old not in c_ids:
                out.append((f, "replaces 里的结论「%s」不存在" % old))
        for k in ("data_version", "code_commit"):
            if k in m:
                out.append((f, "不用写 %s：数据和代码的版本从 evidence 里的运行读" % k))
        a = answers.get("c:" + i)
        confirmed = bool(a) and a.get("answer") == "确认"
        if m.get("status") == "确认" and not confirmed:
            out.append((f, "标了「确认」，但控制台没有用户对它的确认记录：结论由用户在控制台确认，先改回「待确认」"))
        if confirmed and a.get("digest") and c.get("digest") and a["digest"] != c["digest"]:
            out.append((f, "用户确认之后，正文或样本被改过：确认过的结论不改，要改就新写一张结论卡，用 replaces 取代它"))
        if confirmed and c.get("stale") and i in asking:
            out.append((f, "这条确认过的结论过期了（%s）：不要改它，核对后新写一张结论卡，用 replaces 取代它；结论没变也写一张，依据换成新的运行"
                        % "；".join(stale_text(s) for s in c["stale"][:3])))
        if m.get("status") == "待确认":
            for it in (reviews.get(i) or {}).get("items") or []:
                if not it["ok"]:
                    out.append((f, "检查没过（%s）：%s" % (it["label"], it["note"])))
    return out
