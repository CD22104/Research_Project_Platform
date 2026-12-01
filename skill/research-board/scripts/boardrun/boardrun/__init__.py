"""boardrun: a run writes its own record into the project's board/runs/<id>/ while it runs.

    import boardrun
    with boardrun.Run(attempt="2026-11-22-warmup", kind="train", config=cfg) as run:
        for step, batch in ...:
            run.log(step, loss=loss, lr=lr)                     # curve       -> metrics.jsonl
        run.result("test_iid", accuracy=acc, n=602)            # final numbers -> run.json metrics[group]
        run.sample(id=x.id, input=x.text, output=y, score=s)     # a few outputs -> samples.jsonl
        run.artifact("curve.png")                                 # small file copied next to run.json
        big = run.output_dir()                                    # results/<id>/: large outputs, not shown
    # normal exit -> 完成; an exception -> 失败 (with the error); Ctrl-C or SIGTERM -> 被中断

Commands that are not Python:  python -m boardrun run --attempt <id> --kind eval -- <command ...>

While it runs, the run touches board/runs/<id>/heartbeat every minute, so the console can tell a
live run from a dead one even when it cannot see the process. A run refuses to start from code with
uncommitted changes (or no commit at all) unless allow_dirty=True: every run is tied to a commit.
A run of a core attempt (core: true in the attempt's front matter) refuses to start until the attempt's
一页纸 has the user's expectation (预期), or expect_skip says why the user skipped it (NoExpectation).

The record format is the skill research-board's references/board-format.md (run.json). Standard library only.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import warnings

__all__ = ["Run", "find_project", "new_id", "DirtyCode", "NoExpectation", "expectation_problem", "ratio_hint",
           "RUNNING", "DONE", "FAILED", "INTERRUPTED"]

RUNNING, DONE, FAILED, INTERRUPTED = "运行中", "完成", "失败", "被中断"
MAX_SAMPLES = 200                         # samples.jsonl rows kept per run (the console shows the first 20)
MAX_ARTIFACT_BYTES = 10 * 1024 * 1024     # the console serves files up to this size
ARTIFACT_TYPES = {".png", ".jpg", ".jpeg", ".svg", ".json", ".md"}  # what the console can show
MAX_PENDING = 20000                       # lines kept in memory while the shared disk refuses writes
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
FALLBACK_DIR = pathlib.Path.home() / ".local" / "state" / "boardrun"
RECORD_VERSION = 2                        # 2: the record is not edited once the run has ended (the console checks runs that say so)
HEARTBEAT_S = 60                          # seconds between heartbeat touches


class DirtyCode(RuntimeError):
    """The code has uncommitted changes (or no commit): the run would not be reproducible."""


class NoExpectation(RuntimeError):
    """A core attempt has neither the user's expectation in its 一页纸 nor an expect_skip with a reason."""


# ------------------------------------------------------------ core experiments: the user's expectation first
# The parts of the record format this check reads (references/board-format.md); boardrun stays independent of
# the skill's projects.py, and tests/test_boardrun.py keeps the two readings the same.
_COMMENT = re.compile(r"\s+#.*$")
_OP_LINE = re.compile(r"^\s*[-*]?\s*\**\s*(想回答|怎么做|预期|结果|所以)\s*\**\s*[:：]\s*\**\s*(.*)$")
NOT_WRITTEN = "用户没写"
EXPECT_MSG = """boardrun 没有启动：尝试 {id} 标了核心实验（core: {core}），但一页纸的「预期」{how}。
核心实验开始前要先请用户写下预期：
1. 问用户：「你预计这次结果会怎样、为什么？」用户说猜不到时，给几个结果的选项让用户选；选不出来说明实验还没讲清楚，先讲清楚。
2. 把用户的回答写进 board/attempts/{id}.md 一页纸的「预期」，注明是用户说的。
3. 用户明确说这次不写预期时，在这个文件的字段区加一行 expect_skip: <用户的原话或理由，日期>，再启动。
不要替用户写预期，也不要去掉 core 绕过。"""


def _value(raw):
    v = raw.strip()
    if v in ("", "null"):
        return None
    if v.startswith("[") and v.endswith("]"):
        return [x.strip() for x in v[1:-1].split(",") if x.strip()]
    return v


def _front_matter(text):
    """({key: value}, body) of a record file; ({}, text) without a complete '---' block."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            break
    else:
        return {}, text
    meta = {}
    for line in lines[1:end]:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        key, sep, val = _COMMENT.sub("", s).partition(":")
        if sep and key.strip():
            meta[key.strip()] = _value(val)
    return meta, "\n".join(lines[end + 1:])


def _section(body, title):
    """Text under '## title' (code fences respected; the last one when it appears twice), or None."""
    out, buf, fenced = None, None, False
    for line in body.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            if buf is not None:
                out = "\n".join(buf).strip()
            buf = [] if line[3:].strip() == title else None
        elif buf is not None:
            buf.append(line)
    return "\n".join(buf).strip() if buf is not None else out


def attempt_expectation(text):
    """(front matter, first line of the 一页纸's 预期 or "") of an attempt file's text."""
    meta, body = _front_matter(text)
    expect = ""
    for line in (_section(body, "一页纸") or "").split("\n"):
        m = _OP_LINE.match(line)
        if m and m.group(1) == "预期":
            expect = m.group(2).strip().rstrip("*").strip()
    return meta, expect


def expectation_problem(project, attempt, kind):
    """Why a run of this attempt must not start yet (the message for the session), or None.
    Checked: attempts whose core is anything but false or empty (an unknown value counts as core). Not checked:
    smoke runs, runs without an attempt, attempts whose file is not there (the record check reports those)."""
    if attempt is None or kind == "smoke" or not ID_RE.match(attempt):
        return None
    try:
        text = (pathlib.Path(project) / "board" / "attempts" / (attempt + ".md")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    meta, expect = attempt_expectation(text)
    core = meta.get("core")
    if core is None or core == "false":
        return None
    skip = meta.get("expect_skip")
    if (isinstance(skip, str) and skip.strip()) or (expect and not expect.startswith(NOT_WRITTEN)):
        return None
    how = "写的是「%s」" % NOT_WRITTEN if expect else "还没写"
    if "expect_skip" in meta:
        how += "，expect_skip 也是空的"
    return EXPECT_MSG.format(id=attempt, core=core if isinstance(core, str) else ", ".join(core), how=how)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id():
    """A fresh run id: UTC time plus 8 random hex digits, e.g. 20261122T051500Z-1a2b3c4d."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)


def find_project(start=None):
    """The project directory: $BOARD_PROJECT_DIR if set, else the nearest directory at or above
    `start` (default: the current directory) that has board/project.json."""
    env = os.environ.get("BOARD_PROJECT_DIR")
    if env:
        return pathlib.Path(env).resolve()
    here = pathlib.Path(start or os.getcwd()).resolve()
    for d in [here, *here.parents]:
        if (d / "board" / "project.json").is_file():
            return d
    raise FileNotFoundError("no board/project.json at or above %s (set BOARD_PROJECT_DIR or pass project_dir)" % here)


def _gpus():
    v = os.environ.get("CUDA_VISIBLE_DEVICES")
    if v is None:
        return None
    return [int(x) if x.strip().isdigit() else x.strip() for x in v.split(",") if x.strip()]


def _run(cmd, cwd=None):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _tmux():
    return _run(["tmux", "display-message", "-p", "#S"]) if os.environ.get("TMUX") else None


# Records, not code: sessions update them while runs go on, so they never make the code count as changed.
NOT_CODE = ("board", "NOTES.md", "REPORT.md", "CLAUDE.md")


def _commit(code_dir):
    """Short commit of the code, with -dirty when tracked code files have uncommitted changes (the records
    in NOT_CODE do not count); None without a commit."""
    head = _run(["git", "rev-parse", "--short=12", "HEAD"], cwd=code_dir)
    if not head:
        return None
    dirty = _run(["git", "status", "--porcelain", "--untracked-files=no", "--", "."]
                 + [":(exclude)" + p for p in NOT_CODE], cwd=code_dir)
    return head + ("-dirty" if dirty else "")


def code_dir(project):
    """Where the running code lives: when the current directory is inside the project and inside a git
    work tree that is itself inside the project (a worktree under .worktrees/, or a repository cloned
    into the project), that work tree; otherwise the project itself."""
    cwd = pathlib.Path(os.getcwd()).resolve()
    if cwd == project or project in cwd.parents:
        top = _run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
        if top:
            t = pathlib.Path(top).resolve()
            if t == project or project in t.parents:
                return t
    return project


PIN_FILES = 20000   # files of one path that are hashed; a directory with more gets no fingerprint


def _file_sha(path, cache):
    """sha256 of a file's content; remembered by path, size and mtime so a large dataset is read once."""
    st = os.stat(path)
    key = "%s|%d|%d" % (path, st.st_size, st.st_mtime_ns)
    if key not in cache:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        cache[key] = h.hexdigest()
    cache["__used__"].add(key)
    return cache[key]


def _path_sha(base, rel, cache):
    """Fingerprint of a file, or of every file under a directory (names and contents); None if it cannot be read."""
    path = os.path.realpath(os.path.join(str(base), os.path.expanduser(rel)))
    if os.path.isfile(path):
        return _file_sha(path, cache)
    if not os.path.isdir(path):
        return None
    files = sorted(os.path.join(d, f) for d, _, names in os.walk(path) for f in names)
    if len(files) > PIN_FILES:
        return None
    h = hashlib.sha256()
    for f in files:
        h.update(("%s\0%s\n" % (os.path.relpath(f, path), _file_sha(f, cache))).encode())
    return h.hexdigest()


def _dataset_named(dataset_id, named):
    """The setup.json dataset a run means by an id: the one with that id, or one whose id is a numbered
    pattern that covers it ("val_sub{n}" for "val_sub3"); None if there is none."""
    for d in named:
        if d["id"] == dataset_id:
            return d
    for d in named:
        if "{n}" in d["id"] and re.fullmatch(re.escape(d["id"]).replace(re.escape("{n}"), r"\d+"), dataset_id):
            return d
    return None


def fingerprints(project, code=None, state_dir=None, only=None):
    """What the run's numbers depend on besides the commit, as fingerprints the console compares later:
    {"data": {dataset id: sha256 | None}, "metric_code": sha256 | None}, or {} when there is nothing to pin.

    setup.json: a dataset's "path" (a file or a directory, or a list of them; relative to the project, or
    absolute) and "metric_code" (the files that compute the metrics; relative to the code directory). A path
    that cannot be read gives None. Never raises: a run is not stopped for this.
    only  the dataset ids this run uses (Run(datasets=...)): just these are read and recorded, under the ids
          given; one that setup.json does not name, or names without a path, gives None. Without it, every
          dataset that names a path is.
    """
    try:
        with open(os.path.join(str(project), "board", "setup.json"), encoding="utf-8") as f:
            setup = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(setup, dict):
        return {}
    paths = lambda v: [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x.strip()]
    named = [d for d in setup.get("datasets") or [] if isinstance(d, dict) and isinstance(d.get("id"), str) and paths(d.get("path"))]
    if only is not None:
        wanted = [(i, _dataset_named(i, named)) for i in dict.fromkeys(only)]
    else:
        wanted = [(d["id"], d) for d in named]
    if not wanted and not paths(setup.get("metric_code")):
        return {}   # nothing to pin: nothing is read and nothing is remembered
    state = pathlib.Path(state_dir or os.path.expanduser("~/.local/state/research-board/pins"))
    memo = state / (hashlib.sha256(str(project).encode()).hexdigest()[:16] + ".json")
    try:
        cache = json.loads(memo.read_text(encoding="utf-8"))
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    cache["__used__"] = set()

    def combined(base, items):
        try:
            shas = [_path_sha(base, x, cache) for x in items]
        except OSError:
            return None
        if any(x is None for x in shas):
            return None
        return shas[0] if len(shas) == 1 else hashlib.sha256("\n".join(shas).encode()).hexdigest()

    out = {}
    data = {i: combined(project, paths(d["path"])) if d else None for i, d in wanted}
    if data:
        out["data"] = data
    if paths(setup.get("metric_code")):
        out["metric_code"] = combined(code or project, paths(setup["metric_code"]))
    try:   # keep only what this call used, so the memo does not grow; a call for some of the datasets keeps the rest
        used = cache.pop("__used__")
        state.mkdir(parents=True, exist_ok=True)
        tmp = memo.with_suffix(".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps({k: v for k, v in cache.items() if only is not None or k in used}), encoding="utf-8")
        os.replace(tmp, memo)
    except OSError:
        pass
    return out


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


BACKFILL_KEYS = ("at", "commit", "source", "note")
_BACKFILL_AT = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$")


def check_backfill(backfill, now=None):
    """A run that re-records work done earlier says so: {"at": when the work was done (a date, or a UTC time
    like run.json's started), "commit": the code it was done with, "source": where its output is, "note"}.
    Only "at" is required. -> the dict to record (None for None); ValueError on anything else, so a wrong one
    is refused before the run starts."""
    if backfill is None:
        return None
    if not isinstance(backfill, dict):
        raise ValueError("backfill must be a dict like {'at': '2026-11-25', 'commit': ..., 'source': ...}")
    unknown = [k for k in backfill if k not in BACKFILL_KEYS]
    if unknown:
        raise ValueError("backfill has unknown keys %s (it takes %s)" % (", ".join(map(str, unknown)), ", ".join(BACKFILL_KEYS)))
    at = backfill.get("at")
    if not (isinstance(at, str) and _BACKFILL_AT.match(at)):
        raise ValueError("backfill needs 'at': when the work was really done, as YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ (UTC)")
    try:
        datetime.datetime.strptime(at[:10], "%Y-%m-%d")
        if len(at) > 10:
            datetime.datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        raise ValueError("backfill 'at' is not a real date or time: %r" % at)
    if at > (now or _now()):
        raise ValueError("backfill 'at' is in the future: %r" % at)
    out = {"at": at}
    for k in BACKFILL_KEYS[1:]:
        v = backfill.get(k)
        if v is not None:
            if not (isinstance(v, str) and v.strip()):
                raise ValueError("backfill %r must be a non-empty string or left out" % k)
            out[k] = v.strip()
    return out


RATIO_NAMES = 5   # metric names a hint lists


def ratio_hint(metrics, display):
    """A hint for a run that recorded proportions without their counts, or None.

    metrics  run.json metrics: {group: {name: number}}
    display  project.json display; display.ratio is {proportion: [numerator column, denominator column]}
    A group is named when it has numbers strictly between 0 and 1 and none of them has both of its
    display.ratio columns recorded in that group: the console cannot draw a 95% interval for a single run
    then, and a claim card's chart needs one. One paired proportion in the group is enough to say the author
    knows the convention; the rest (an agreement score, a latency) are not asked about.
    """
    ratio = display.get("ratio") if isinstance(display, dict) else None
    ratio = ratio if isinstance(ratio, dict) else {}
    lacking = []
    for group, vals in (metrics.items() if isinstance(metrics, dict) else []):
        if not isinstance(vals, dict):
            continue
        frac = [k for k, v in vals.items() if isinstance(v, float) and 0 < v < 1]
        paired = [k for k in frac if isinstance(ratio.get(k), list) and len(ratio[k]) == 2 and all(_number(vals.get(c)) for c in ratio[k])]
        if frac and not paired:
            lacking.append((group, frac))
    if not lacking:
        return None
    return ("proportions recorded without their counts (%s). A single run then has no error range in charts, and a "
            "claim card's chart needs one: also record the numerator and the denominator (e.g. correct=361, n=602) and name "
            "them in board/project.json display.ratio ({\"accuracy\": [\"correct\", \"n\"]}). Ignore this for numbers that "
            "are not proportions." % "; ".join("%s: %s%s" % (g, ", ".join(ks[:RATIO_NAMES]), " ..." if len(ks) > RATIO_NAMES else "") for g, ks in lacking))


class Run:
    """One training, evaluation or data run, recorded in <project>/board/runs/<id>/.

    attempt       the attempt this run belongs to (id in board/attempts/), or None
    kind          train / eval / data / smoke / anything else
    config        settings of this run (a JSON-serialisable dict), shown as a table
    resumed_from  id of the run this one continues (after moving servers or a crash)
    run_id        a readable id instead of the generated one; must not exist yet
    project_dir   the project directory; found from the current directory when omitted
    task          the task card (board/tasks/<id>.md) this run belongs to, or None
    allow_dirty   start even if the code has uncommitted changes or no commit (debugging only)
    heartbeat_s   seconds between touches of runs/<id>/heartbeat (0 turns the heartbeat off)
    datasets      ids of the setup.json datasets this run uses: only these are fingerprinted, and a claim card
                  that rests on the run goes out of date when one of these changes. Without it every dataset
                  with a path is fingerprinted and the names of the run's metric groups say which it used
    backfill      for a run that re-records work done earlier (an analysis that only lived in a document):
                  {"at": when it was really done, "commit": ..., "source": ..., "note": ...}; see check_backfill.
                  started and commit stay what they are: when and with what code this record was made
    """

    def __init__(self, attempt, kind="eval", config=None, resumed_from=None, run_id=None, project_dir=None,
                 max_samples=MAX_SAMPLES, task=None, allow_dirty=False, heartbeat_s=HEARTBEAT_S, pins_dir=None,
                 datasets=None, backfill=None):
        if attempt is not None and not (isinstance(attempt, str) and attempt):
            raise ValueError("attempt must be an attempt id or None")
        if not (isinstance(kind, str) and kind):
            raise ValueError("kind must be a non-empty string")
        if config is not None and not isinstance(config, dict):
            raise TypeError("config must be a dict")
        if task is not None and not (isinstance(task, str) and ID_RE.match(task)):
            raise ValueError("task must be a task id (board/tasks/<id>.md) or None")
        if datasets is not None and not (isinstance(datasets, (list, tuple)) and all(isinstance(x, str) and x for x in datasets)):
            raise TypeError("datasets must be a list of dataset ids (board/setup.json) or None")
        backfill = check_backfill(backfill)
        json.dumps(config or {})  # fails early on settings that cannot be recorded
        self.project = pathlib.Path(project_dir).resolve() if project_dir else find_project()
        if not (self.project / "board" / "project.json").is_file():
            raise FileNotFoundError("%s has no board/project.json" % self.project)
        self.id = run_id or new_id()
        if not ID_RE.match(self.id):
            raise ValueError("run id may only use letters, digits, '.', '_' and '-': %r" % self.id)
        code = code_dir(self.project)
        commit = _commit(code)
        if not allow_dirty and (commit is None or commit.endswith("-dirty")):
            raise DirtyCode("%s: %s. Commit first so the run is tied to a commit, or pass allow_dirty=True "
                            "(--allow-dirty) for debugging." % (code, "no commit yet" if commit is None else "uncommitted changes"))
        why = expectation_problem(self.project, attempt, kind)
        if why:
            raise NoExpectation(why)
        self.dir = self.project / "board" / "runs" / self.id
        self.dir.mkdir(parents=True, exist_ok=False)  # a resumed run gets a new id; never overwrite a record
        self.record = {"id": self.id, "boardrun": RECORD_VERSION, "kind": kind, "attempt": attempt, "status": RUNNING,
                       "server": socket.gethostname().split(".")[0], "gpus": _gpus(), "pid": os.getpid(),
                       "tmux": _tmux(), "started": _now(), "ended": None, "commit": commit, "task": task,
                       "resumed_from": resumed_from, "config": dict(config or {}), "metrics": {}, "artifacts": {}}
        if code != self.project:
            self.record["code_dir"] = str(code)
        if backfill:
            self.record["backfill"] = backfill
        if datasets is not None:
            self.record["datasets"] = list(dict.fromkeys(datasets))
        try:   # fingerprints of the data and the metric code named in setup.json: a claim card is pinned to them
            pins = fingerprints(self.project, code, pins_dir, only=self.record.get("datasets"))
        except Exception as e:
            pins = {}
            warnings.warn("boardrun %s: fingerprints not recorded: %s" % (self.id, e), RuntimeWarning)
        if pins:
            self.record["pins"] = pins
        blind = [i for i in self.record.get("datasets") or [] if not isinstance((pins.get("data") or {}).get(i), str)]
        if blind:   # said, not refused: the id may be new, or the files may be on a disk that is away
            warnings.warn("boardrun %s: no fingerprint for dataset %s (not in board/setup.json, no path there, or the path "
                          "cannot be read): a claim card cannot tell when it changes" % (self.id, ", ".join(blind)), RuntimeWarning)
        self.max_samples, self.n_samples, self.n_dropped = max_samples, 0, 0
        self._pending = {"metrics.jsonl": [], "samples.jsonl": []}
        self._dirty, self._warned, self._finished = False, set(), False
        self._lock = threading.RLock()
        self._old_sigterm = None
        self._write_record()  # the first write must succeed: better to fail before the work starts
        self._stop = threading.Event()
        if heartbeat_s and heartbeat_s > 0:
            self._beat()
            threading.Thread(target=self._heartbeat, args=(heartbeat_s,), name="boardrun-heartbeat", daemon=True).start()

    # ------------------------------------------------------------ what the run reports
    def log(self, step, **values):
        """One point of the training curves: run.log(120, loss=0.31, lr=1e-4)."""
        bad = [k for k, v in values.items() if not _number(v)]
        if bad or not _number(step):
            raise TypeError("log() takes numbers only (not: %s)" % ", ".join(bad or ["step"]))
        self._append("metrics.jsonl", {"step": step, **values})

    def result(self, group, **metrics):
        """Final numbers of one group (usually a test set): run.result("test_iid", accuracy=0.95, n=602).
        Calling it again for the same group replaces those metrics."""
        if not (isinstance(group, str) and group):
            raise ValueError("group must be a non-empty string (a dataset id from setup.json)")
        bad = [k for k, v in metrics.items() if not _number(v)]
        if bad:
            raise TypeError("result() takes numbers only (not: %s)" % ", ".join(bad))
        with self._lock:
            self.record["metrics"].setdefault(group, {}).update(metrics)
            self._save()

    def sample(self, **row):
        """One example output (input, output, score ...). Returns False once max_samples were written: the
        rest are not kept (run.json says how many, as samples_dropped). A claim card can only quote samples
        that were kept, so log the ones a conclusion will need first (every wrong answer, say) or raise max_samples."""
        with self._lock:
            if self.n_samples >= self.max_samples:
                self.n_dropped += 1
                self._warn("samples", "kept the first %d samples; later ones are not kept. A claim card can only quote kept "
                                      "samples: pass Run(max_samples=...) or log the ones a conclusion needs first (e.g. every "
                                      "wrong answer)" % self.max_samples)
                return False
            self.n_samples += 1
            self._append("samples.jsonl", row)
            return True

    def artifact(self, path, name=None):
        """Register a file. Small images, JSON and Markdown are copied next to run.json so the console
        shows them; anything else is recorded by its path only."""
        src = pathlib.Path(path).resolve()
        name = name or src.name
        if src.suffix.lower() in ARTIFACT_TYPES and src.is_file() and src.stat().st_size <= MAX_ARTIFACT_BYTES:
            dst = self.dir / src.name
            try:
                if src != dst:
                    shutil.copyfile(src, dst)
                value = src.name
            except OSError as e:
                self._warn("copy", "could not copy %s into the run record: %s" % (src, e))
                value = str(src)
        else:
            value = str(src)
        with self._lock:
            self.record["artifacts"][name] = value
            self._save()
        return value

    def output_dir(self):
        """<project>/results/<id>/ for large outputs (full predictions, logs); created on first use."""
        d = self.project / "results" / self.id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def finish(self, status=DONE, error=None, exit_code=None):
        """Mark the run ended. Called by `with`; call it yourself when not using `with`."""
        with self._lock:
            if self._finished:
                return
            self._finished = True
            self._stop.set()
            self.record.update(status=status, ended=_now())
            if self.n_dropped:
                self.record["samples_dropped"] = self.n_dropped
            if status == DONE:
                self._hint_ratio()
            if exit_code is not None:
                self.record["exit_code"] = exit_code
            if error:
                self.record["error"] = str(error)[:2000]
            for attempt in range(3):  # the final state matters most: retry a soft-mounted disk a few times
                self._flush()
                self._save()
                if not self._dirty and not any(self._pending.values()):
                    return
                time.sleep(2 * (attempt + 1))
            self._fallback()

    # ------------------------------------------------------------ with-block and signals
    def __enter__(self):
        if threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
            self._old_sigterm = signal.signal(signal.SIGTERM, self._on_sigterm)
        return self

    def __exit__(self, exc_type, exc, tb):
        self._restore_sigterm()
        if exc_type is None:
            self.finish(DONE)
        elif issubclass(exc_type, KeyboardInterrupt):
            self.finish(INTERRUPTED, "KeyboardInterrupt")
        elif issubclass(exc_type, SystemExit):
            code = exc.code if exc is not None else None
            self.finish(DONE if code in (0, None) else FAILED, None if code in (0, None) else "exit code %s" % code)
        else:
            self.finish(FAILED, "%s: %s" % (exc_type.__name__, exc))
        return False  # never swallow the exception

    def _on_sigterm(self, signum, frame):
        self.finish(INTERRUPTED, "SIGTERM")
        self._restore_sigterm()
        os.kill(os.getpid(), signal.SIGTERM)  # then die the way SIGTERM normally does

    def _restore_sigterm(self):
        if self._old_sigterm is not None:
            signal.signal(signal.SIGTERM, self._old_sigterm)
            self._old_sigterm = None

    # ------------------------------------------------------------ heartbeat
    def _beat(self):
        try:
            tmp = self.dir / (".heartbeat.tmp.%d" % os.getpid())
            tmp.write_text(_now() + "\n", encoding="utf-8")
            os.replace(tmp, self.dir / "heartbeat")
        except OSError as e:
            self._warn("heartbeat", "heartbeat not written (will retry): %s" % e)

    def _heartbeat(self, every):
        while not self._stop.wait(every):
            self._beat()

    # ------------------------------------------------------------ writing (the shared disk may refuse)
    def _write_record(self):
        tmp = self.dir / (".run.json.tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.record, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.dir / "run.json")  # readers never see a half-written file

    def _save(self):
        try:
            self._write_record()
            self._dirty = False
        except OSError as e:
            self._dirty = True
            self._warn("record", "run.json not written (will retry): %s" % e)

    def _append(self, fname, row):
        with self._lock:
            pend = self._pending[fname]
            pend.append(json.dumps(row, ensure_ascii=False))
            if len(pend) > MAX_PENDING:
                del pend[: len(pend) - MAX_PENDING]
            self._flush()
            if self._dirty:
                self._save()

    def _flush(self):
        for fname, pend in self._pending.items():
            if not pend:
                continue
            try:
                with open(self.dir / fname, "a", encoding="utf-8") as f:
                    f.write("".join(line + "\n" for line in pend))
                pend.clear()
            except OSError as e:
                self._warn(fname, "%s not written (kept in memory, will retry): %s" % (fname, e))

    def _fallback(self):
        """The shared disk kept failing at the end: keep the record locally and say where."""
        try:
            FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
            path = FALLBACK_DIR / ("%s.json" % self.id)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"record": self.record, "pending": self._pending, "dir": str(self.dir)}, f, ensure_ascii=False)
            self._warn("fallback", "run record kept at %s; copy it to %s when the shared disk is back" % (path, self.dir))
        except OSError as e:
            self._warn("fallback", "run record could not be saved anywhere: %s" % e)

    def _hint_ratio(self):
        try:
            with open(self.project / "board" / "project.json", encoding="utf-8") as f:
                display = (json.load(f) or {}).get("display")
            hint = ratio_hint(self.record["metrics"], display)
        except Exception:   # a hint is never worth failing the end of a run for
            return
        if hint:
            self._warn("ratio", hint)

    def _warn(self, key, msg):
        if key not in self._warned:  # once per kind of trouble, not once per step
            self._warned.add(key)
            warnings.warn("boardrun %s: %s" % (self.id, msg), RuntimeWarning, stacklevel=3)
