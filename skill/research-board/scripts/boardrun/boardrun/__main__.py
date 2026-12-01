"""python -m boardrun run --attempt <id> [--kind eval] [--id <run id>] [--resumed-from <run id>]
                          [--config '<json>'] [--project <dir>] [--task <task id>] [--allow-dirty]
                          [--dataset <id> ...] [--backfill-at <date> [--backfill-commit <c>] [--backfill-source <path>]
                          [--backfill-note <text>]] -- <command ...>

Records a command that is not Python (or not changed to use boardrun) as a run: exit code 0 is 完成,
any other code 失败, Ctrl-C / SIGTERM 被中断. The command sees BOARDRUN_ID and BOARDRUN_OUTPUT
(its results/<id>/ directory). Exits with the command's exit code; without running it, 3 when the code has
uncommitted changes, 4 when the attempt is a core experiment without the user's expectation.
--dataset names a setup.json dataset the run uses (repeat it for more than one); --backfill-at marks a run
that re-records work done earlier (see Run).
"""
import argparse
import json
import os
import signal
import subprocess
import sys

from . import DONE, FAILED, INTERRUPTED, DirtyCode, NoExpectation, Run


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print(__doc__, file=sys.stderr)
        return 2
    cut = argv.index("--")
    ap = argparse.ArgumentParser(prog="python -m boardrun")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--attempt", required=True)
    r.add_argument("--kind", default="eval")
    r.add_argument("--id", dest="run_id")
    r.add_argument("--resumed-from")
    r.add_argument("--config", type=json.loads, default=None)
    r.add_argument("--project")
    r.add_argument("--task")
    r.add_argument("--allow-dirty", action="store_true")
    r.add_argument("--dataset", action="append", default=None)
    r.add_argument("--backfill-at")
    r.add_argument("--backfill-commit")
    r.add_argument("--backfill-source")
    r.add_argument("--backfill-note")
    a = ap.parse_args(argv[:cut])
    cmd = argv[cut + 1:]
    if not cmd:
        ap.error("no command after --")
    backfill = {"at": a.backfill_at, "commit": a.backfill_commit, "source": a.backfill_source, "note": a.backfill_note}
    if not a.backfill_at:
        if any(v for v in backfill.values()):
            ap.error("--backfill-commit, --backfill-source and --backfill-note need --backfill-at")
        backfill = None
    try:
        run = Run(a.attempt, kind=a.kind, config=a.config, resumed_from=a.resumed_from, run_id=a.run_id,
                  project_dir=a.project, task=a.task, allow_dirty=a.allow_dirty, datasets=a.dataset, backfill=backfill)
    except (ValueError, TypeError) as e:   # a wrong --backfill-at, run id or task id: nothing was written
        print("boardrun: %s" % e, file=sys.stderr)
        return 2
    except DirtyCode as e:
        print("boardrun: %s" % e, file=sys.stderr)
        return 3
    except NoExpectation as e:
        print(e, file=sys.stderr)
        return 4
    env = dict(os.environ, BOARDRUN_ID=run.id, BOARDRUN_OUTPUT=str(run.output_dir()))
    try:
        child = subprocess.Popen(cmd, env=env)
    except OSError as e:
        run.finish(FAILED, "could not start: %s" % e, exit_code=127)
        return 127
    stopped = []

    def forward(signum, frame):
        stopped.append(signum)
        child.send_signal(signum)
    old = {s: signal.signal(s, forward) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        code = child.wait()
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    if stopped or code in (-signal.SIGTERM, -signal.SIGINT, -signal.SIGKILL):
        run.finish(INTERRUPTED, "signal %s" % (stopped[0] if stopped else -code), exit_code=code)
    elif code == 0:
        run.finish(DONE, exit_code=0)
    else:
        run.finish(FAILED, "exit code %d" % code, exit_code=code)
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
