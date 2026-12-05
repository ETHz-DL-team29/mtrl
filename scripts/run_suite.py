"""Run a list of training runs (and final evaluations) one after another on the GPU.

    python scripts/run_suite.py configs/suites/main.yaml [--only NAME ...] [--train-only] [--dry-run]

A suite file lists training configs in dependency order (a run's `init_from` and
`budget.match_budget_of` must come earlier) and, optionally, runs to evaluate on the
held-out split afterwards:

    train: [configs/exp/r0_sft_warmup.yaml, configs/exp/e1_grpo.yaml, ...]
    final_eval: {runs: [exp/r0_sft_warmup, exp/e1_grpo], split: wmt26_heldout, limit: null}
    zeroshot_eval: [{name: zeroshot/qwen0.8b, model: Qwen/Qwen3.5-0.8B, n_params: 0.8e9}]
    overrides: {model: {name: Qwen/Qwen3.5-2B, n_params: 2.0e9}}   # optional: merged over every config
    rename: [exp/, exp2b/]                                         # optional: run-name prefix for the variant

Completed runs (summary.json present) are skipped, so the same command resumes a suite.
A failed run does not stop the suite; runs that depend on it then fail too and all
failures are listed at the end. Run it with the scoring env active, inside tmux.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

from mtrl.common.config import REPO_ROOT, load_env, resolve_env_name
from mtrl.train.config import load_train_config


def run_logged(cmd: list[str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in proc.stdout:
            if line.startswith(("[train]", "[eval]", "[evaluate]", "[score]")):
                sys.stdout.write(line)
                sys.stdout.flush()
            log.write(line)
            log.flush()
        return proc.wait()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("suite")
    ap.add_argument("--env")
    ap.add_argument("--only", nargs="*", help="only runs whose name contains one of these strings")
    ap.add_argument("--train-only", action="store_true", help="skip the final evaluations")
    ap.add_argument("--dry-run", action="store_true", help="list what would run")
    args = ap.parse_args()
    env = load_env(resolve_env_name(args.env))
    with open(args.suite, encoding="utf-8") as f:
        suite = yaml.safe_load(f)
    runs_dir, here = env.path("runs_dir"), Path(__file__).resolve().parent
    gen_py, score_py = env.python_for("generate", sys.executable), env.python_for("score", sys.executable)
    wanted = lambda name: not args.only or any(s in name for s in args.only)   # noqa: E731
    failed = []

    overrides, rename = suite.get("overrides") or {}, suite.get("rename")
    extra = ["--overrides", json.dumps(overrides)] + (["--rename", *rename] if rename else [])
    for path in suite.get("train", []):
        cfg, _, _ = load_train_config(str(REPO_ROOT / path), env.name, overrides, tuple(rename) if rename else None)
        name = cfg["run_name"]
        if not wanted(name):
            continue
        if (runs_dir / name / "summary.json").exists():
            print(f"== {name}: complete, skipping")
            continue
        print(f"== {name}: training ({path})", flush=True)
        if args.dry_run:
            continue
        t0 = time.time()
        rc = run_logged([gen_py, str(here / "train.py"), "--config", str(REPO_ROOT / path), "--env", env.name, *extra],
                        runs_dir / name / "logs" / "train.log")
        print(f"== {name}: {'ok' if rc == 0 else f'FAILED (exit {rc})'} in {(time.time() - t0) / 60:.1f} min", flush=True)
        if rc != 0:
            failed.append(f"{name}: see {runs_dir / name / 'logs' / 'train.log'}")

    fe = suite.get("final_eval") or {}
    jobs = [(r, ["--run", r]) for r in fe.get("runs", [])]
    jobs += [(z["name"], ["--model", z["model"], "--name", z["name"], "--n-params", str(z.get("n_params", 0.8e9)),
                          "--reasoning-budget", str(z.get("reasoning_budget", 0))])
             for z in suite.get("zeroshot_eval", [])]
    split = fe.get("split", "wmt26_heldout")
    for name, sel in jobs:
        if args.train_only or not wanted(name):
            continue
        if (runs_dir / name / f"eval_{split}" / "scores.jsonl").exists():
            print(f"== {name}: final evaluation exists, skipping (delete eval_{split}/ to redo)")
            continue
        out = runs_dir / name / f"eval_{split}"
        print(f"== {name}: final evaluation on {split}", flush=True)
        if args.dry_run:
            continue
        cmd = [score_py, str(here / "evaluate.py"), *sel, "--split", split, "--env", env.name]
        for key in ("limit", "max_new_tokens", "batch_size"):
            if fe.get(key):
                cmd += [f"--{key.replace('_', '-')}", str(fe[key])]
        if run_logged(cmd, out / "evaluate.log") != 0:
            failed.append(f"{name} (final eval): see {out / 'evaluate.log'}")

    if failed:
        raise SystemExit("suite finished with failures:\n  " + "\n  ".join(failed))
    print("suite finished")


if __name__ == "__main__":
    main()
