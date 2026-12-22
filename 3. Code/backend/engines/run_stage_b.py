"""STAGE B for one client, one ARM: the decider at one simulation seed.

    python run_stage_b.py CLIENT_DIR ARM

CLIENT_DIR/stage_b/ARM holds `argv.json`: the exact argument list for the
comparison engine's own `tools/run_client.py`. This writes, beside it:

    progress.jsonl   the engine's own log lines, as they happen
    out/             comparison.json and comparison.html, as run_client writes
    error.json       only when the arm could not run at all

WHY argv.json AND NOT A SETTINGS DICT

`build_loop_package.py` builds each cluster task as a literal argument list and
ships it as `--exec-json`. Keeping that shape means the arm this server runs
can be diffed against the arm the cluster ran, token for token. A settings dict
translated into arguments somewhere else cannot be checked that way.

WHY run_client.py AND NOT compare_client DIRECTLY

`run_client.py` is the decider's entry point: it decides how a proposal record
becomes a labelled candidate, in what order, and what the advisor stand-in is.
Rebuilding that here would be a second implementation of someone else's
contract, and it would drift. So the file is imported and called as it stands.

The only thing added is the `log` hook -- which `compare_client` already
offers as a parameter -- because an arm takes minutes and `run_client.py`
leaves the default `print`. Nothing in the engine's tree is edited.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import traceback
from pathlib import Path

JOB = Path(sys.argv[1]).resolve()
ARM = sys.argv[2]
OUT = JOB / "stage_b" / ARM
ENGINE_ROOT = Path(os.environ["DECIDER_ROOT"]).resolve()


class Emit:
    """Append-only progress sink, flushed and fsynced per line: the reader is
    a different process. Write failures are swallowed -- a broken listener
    must not kill a ten-minute arm."""

    def __init__(self, path: Path):
        self.t0 = time.time()
        self.fh = path.open("a", encoding="utf-8")

    def __call__(self, stage: str, **info):
        try:
            self.fh.write(json.dumps(
                {"t": round(time.time(), 3),
                 "elapsed_s": round(time.time() - self.t0, 1),
                 "stage": stage, **info}, default=str) + "\n")
            self.fh.flush()
            os.fsync(self.fh.fileno())
        except OSError:
            pass

    def close(self):
        try:
            self.fh.close()
        except OSError:
            pass


def load_run_client():
    """Import the decider's own script by path.

    It is a script, not a module, and it lives in another team's tree -- so it
    is loaded where it sits rather than copied somewhere importable. Its first
    act is to put its own root on sys.path, which is what `cmpengine` needs.
    """
    path = ENGINE_ROOT / "tools" / "run_client.py"
    if not path.is_file():
        raise FileNotFoundError(f"the decider has no tools/run_client.py at {path}")
    spec = importlib.util.spec_from_file_location("_lpl_run_client", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    emit = Emit(OUT / "progress.jsonl")
    try:
        argv = json.loads((OUT / "argv.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        (OUT / "error.json").write_text(json.dumps(
            {"code": "no_input", "message": str(e)[:2000]}), encoding="utf-8")
        emit("failed", code="no_input", message=str(e)[:300])
        emit.close()
        return 1

    emit("start", arm=ARM, argv=argv)
    try:
        rc = load_run_client()
    except BaseException as e:                                  # noqa: BLE001
        (OUT / "error.json").write_text(json.dumps({
            "code": "decider_unavailable", "message": str(e)[:2000],
            "trace": traceback.format_exc()[-4000:]}), encoding="utf-8")
        emit("failed", code="decider_unavailable", message=str(e)[:300])
        emit.close()
        return 1

    # Which spending figure the projections inside the comparison act on.
    # Applied after `load_run_client`, because that is what puts the engine's
    # root on sys.path and makes `cmpengine` importable at all. Stage A's
    # folder carries it: the arm is started from the same run, and the
    # decision has to answer about the same client the projection did.
    # Two candidate locations for the same reason `adapters/e2e._stage_a`
    # has two: the optimiser's workdir is `<run>/engine` and the decider's is
    # `<run>`, so stage A's folder sits under one or the other depending on
    # which port wrote it.
    import spending_mode as _sm
    _mode = "withdrawal_rate"
    for _c in (JOB / "engine" / "stage_a", JOB / "stage_a"):
        try:
            _opts = json.loads((_c / "options.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        _mode = str(_opts.get("spending_mode") or _mode)
        break
    emit("spending_mode", mode=_mode, applied=_sm.apply(_mode))

    original = rc.compare_client

    def with_log(persona, ci, proposals, settings=None):
        """The engine's own `log` parameter, pointed at our sink.

        Its four lines are the stage boundaries that matter: the candidate
        list, the back-test window and its seconds, the projection's seconds.
        Each is forwarded as a progress line AND echoed to stdout, so a run
        started by hand still looks the way the team expects.
        """
        def log(msg):
            emit("engine", line=str(msg)[:500])
            print(msg, flush=True)
        return original(persona, ci, proposals, settings, log=log)

    rc.compare_client = with_log
    try:
        rc.main(argv)
        emit("complete", arm=ARM)
        return 0
    except SystemExit as e:                 # argparse, or the script's own exit
        code = int(e.code or 0)
        if code:
            (OUT / "error.json").write_text(json.dumps(
                {"code": "exit", "message": f"run_client.py exited {code}"}),
                encoding="utf-8")
            emit("failed", code="exit", message=f"exit {code}")
        else:
            emit("complete", arm=ARM)
        return code
    except BaseException as e:              # noqa: BLE001
        (OUT / "error.json").write_text(json.dumps({
            "code": type(e).__name__,
            "message": str(e)[:2000],
            "trace": traceback.format_exc()[-4000:],
        }), encoding="utf-8")
        emit("failed", code=type(e).__name__, message=str(e)[:300])
        return 1
    finally:
        rc.compare_client = original
        emit.close()


if __name__ == "__main__":
    sys.exit(main())
