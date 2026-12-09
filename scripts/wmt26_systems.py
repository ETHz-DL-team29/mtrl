"""WMT26 participant systems on our wmt26_test documents, scored with our pipeline (#9).

    python scripts/wmt26_systems.py                       # training env: write rollouts + score.yaml
    python scripts/score.py --config runs/wmt26_systems/<slug>/eval/wmt26_test/score.yaml   # scoring env

Reads every data/raw/wmt26_systems/*.jsonl (the data/systems/ files of
github.com/wmt-conference/wmt26-general-mt, fetched at the commit named in SOURCE there) except
PseudoRef, and for each system writes runs/wmt26_systems/{slug}/eval/wmt26_test/rollouts.jsonl
with the directions of the config it covers completely (all documents), plus a score.yaml with
the same metrics as scripts/eval_adapter.py. Outputs are documents, scored per document like our
own sentence-level runs (runs/<name>/eval/wmt26_test_sent/).

en-hy / en-kk / en-be have no human reference: their reference is PseudoRef, built from the
cESA-best of these systems' outputs, so reference-based metrics (COMET-22, MetricX-ref, chrF++,
BLEU) overestimate the participants there; compare them on COMETKiwi22 and MetricX-QE only.
"""
import argparse
import re
from pathlib import Path

import yaml

from eval_adapter import SCORER_PARAMS

from mtrl.common.train_config import load_train_config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/train/exp1_v1/grpo_from_sft.yaml", help="directions")
    ap.add_argument("--env")
    ap.add_argument("--systems-dir", default="data/raw/wmt26_systems")
    args = ap.parse_args()
    run = load_train_config(args.config, args.env)

    from mtrl.common.jsonl_io import write_jsonl
    from mtrl.data.wmt26_converter import read_pseudoref, system_rollouts
    from mtrl.train.common import load_split

    segs = load_split(run, "wmt26_test", None)
    directions = run.train.data["directions"]
    for path in sorted(Path(args.systems_dir).glob("*.jsonl")):
        if path.stem == "PseudoRef":
            continue
        hyps = read_pseudoref(path)
        rolls, covered = [], []
        for d in directions:
            r = system_rollouts(hyps, [s for s in segs if s.direction == d], path.stem)
            if r is not None:
                rolls += r
                covered.append(d)
        if not covered:
            continue
        slug = re.sub(r"[^A-Za-z0-9.+-]+", "_", path.stem).strip("_")
        run_name = f"wmt26_systems/{slug}/eval/wmt26_test"
        out = run.env.path("runs_dir") / run_name
        out.mkdir(parents=True, exist_ok=True)
        write_jsonl(out / "rollouts.jsonl", [r.to_dict() for r in rolls])
        cfg = {"run_name": run_name, "seed": 0, "directions": covered, "split": "wmt26_test",
               "n_per_direction": None, "limit": None, "models": [{"name": path.stem, "n_params": 0.0}],
               "thinking": [False], "greedy": True, "sampling": {"n": 0, "temperature": 0.0, "top_p": 1.0},
               "max_tokens": {"thinking_off": 1, "thinking_on": 1}, "chunk_size": 50, "prompt_template": "{src}",
               "metrics": ["metricx24_qe", "metricx24_ref", "cometkiwi22", "comet22", "chrf", "bleu"],
               "scorer_params": SCORER_PARAMS, "gate": {"copy_ratio_max": 0.8},
               "analysis": {"low_variance_eps": 0.02}}
        (out / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
        print(f"[systems] {path.stem}: {', '.join(covered)} -> {out / 'score.yaml'}")


if __name__ == "__main__":
    main()
