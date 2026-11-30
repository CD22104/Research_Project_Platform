"""A small project with a question tree and claim cards, built inside a test's copy of the fixtures (it is not
in fixtures/, so the tests that list the fixture projects stay as they are)."""
import json
import os

RUNS = {"r1": ("off", 0.79), "r2": ("on", 0.81)}
SAMPLE_ROWS = {"r1": [{"id": "s1", "input": "x1", "output": "b", "gold": "a"}],
               "r2": [{"id": "s1", "input": "x1", "output": "a", "gold": "a"}, {"id": "s2", "input": "x2", "output": "b", "gold": "a"},
                      {"id": "s3", "input": "x3", "output": "a", "gold": "b"}]}
CARD_SAMPLES = [{"run": "r2", "id": "s1", "role": "支持", "why": "预热后判对了", "record": SAMPLE_ROWS["r2"][0]},
                {"run": "r2", "id": "s2", "role": "反例", "why": "预热后还是错", "record": SAMPLE_ROWS["r2"][1]},
                {"run": "r2", "id": "s3", "role": "拿不准", "why": "标签可能有问题", "record": SAMPLE_ROWS["r2"][2]}]
CARD = """---
id: %(id)s
question: %(question)s
status: %(status)s
evidence: [r1, r2]
---
## 一句话结论
加预热之后准确率更高。

## 依据的比较
同一套设置，只差预热，各一次运行，比测试集准确率。

## 差多大
基线 {{run:r1/test/accuracy}}，预热 {{run:r2/test/accuracy}}。预期是高 `1–3%%`，结果落在预期里。

## 总体图
```chart
{"title": "预热对准确率的影响", "y": "accuracy", "x": "warmup", "baseline": {"warmup": "off"}}
```

## 别的解释
只有一个种子，可能是偶然。

## 局限
只在一个数据集上试过。
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def add_card(board, cid, question="warmup", status="待确认", samples=CARD_SAMPLES):
    write(os.path.join(board, "claims", cid + ".md"), CARD % {"id": cid, "question": question, "status": status})
    if samples is not None:
        write(os.path.join(board, "claims", cid + ".samples.jsonl"),
              "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in samples))


def make_tree(root, name="tree"):
    """-> the project's board/ directory. Questions: stable › warmup (one card waiting, complete), stable › length (none)."""
    board = os.path.join(root, name, "board")
    write(os.path.join(board, "project.json"), json.dumps(
        {"name": name, "title": "问题树项目", "question": "怎样让训练更稳？", "status": "进行中",
         "display": {"ratio": {"accuracy": ["correct", "n"]}}}, ensure_ascii=False))
    write(os.path.join(board, "setup.json"), json.dumps(
        {"datasets": [{"id": "test", "name": "测试集", "samples_from": None}], "metrics": [{"id": "accuracy", "name": "准确率", "better": "higher"}, {"id": "n", "name": "条数", "better": None},
                                                                       {"id": "correct", "name": "答对条数", "better": None}]},
        ensure_ascii=False))
    write(os.path.join(board, "examples", "data", "test.jsonl"), '{"id": "s1", "input": "x1", "gold": "a"}\n')
    write(os.path.join(board, "tracks", "t1.md"), "---\nid: t1\ntitle: 预热\nstatus: 进行中\n---\n## 假设\n预热有用。\n")
    write(os.path.join(board, "attempts", "2026-11-10-warmup.md"),
          "---\nid: 2026-11-10-warmup\ntitle: 预热能否稳住训练\ntrack: t1\ndate: 2026-11-10\nstatus: 进行中\nquestions: [warmup]\n---\n"
          "## 一页纸\n- 想回答：预热有没有用？\n- 怎么做：加和不加各跑一次。\n- 预期：有用。\n\n## 例子\n没有可展示的样例。\n")
    for rid, (warm, acc) in RUNS.items():
        write(os.path.join(board, "runs", rid, "run.json"), json.dumps(
            {"id": rid, "kind": "eval", "attempt": "2026-11-10-warmup", "status": "完成", "config": {"warmup": warm},
             "started": "2026-11-10T00:00:00Z", "ended": "2026-11-10T01:00:00Z",
             "metrics": {"test": {"accuracy": acc, "correct": round(acc * 100), "n": 100}}}, ensure_ascii=False))
        write(os.path.join(board, "runs", rid, "samples.jsonl"), "".join(json.dumps(r) + "\n" for r in SAMPLE_ROWS[rid]))
    write(os.path.join(board, "questions", "stable.md"), "---\nid: stable\ntitle: 训练开头为什么不稳？\n---\n")
    write(os.path.join(board, "questions", "warmup.md"), "---\nid: warmup\ntitle: 预热能不能稳住开头？\nparent: stable\n---\n")
    write(os.path.join(board, "questions", "length.md"), "---\nid: length\ntitle: 预热多长最好？\nparent: stable\n---\n")
    add_card(board, "warmup-helps")
    return board
