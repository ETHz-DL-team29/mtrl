"""Evaluate the base model and / or trained adapters with greedy decoding (training env):

    python scripts/eval_adapter.py configs/train/ym/wide_all_ref.yaml            # that run's latest checkpoint
    python scripts/eval_adapter.py configs/train/quick_rl.yaml --base            # base model, same data/prompt
    python scripts/eval_adapter.py configs/train/quick_rl.yaml --adapter path/to/adapter --name ym_wide_all_ref

Data, prompt and decoding come from the config's `eval` section (split, limit per
direction, max_new_tokens, batch_size, copy_ratio_max, sampling); --split / --limit override them.
Decoding is greedy unless eval.sampling ({temperature, top_p, top_k}) is set: then one
sample per segment, seeded with the config's seed. --doc-split translates each segment (a WMT26
document) sentence by sentence and joins the sentences back (mtrl.data.doc_split); the outputs
and scores are per document, written under the label {split}_sent instead of {split}.
Writes runs/{name}/eval/{split}_segments.jsonl and {split}_summary.json (light metrics,
mtrl.train.evaluate), and runs/{name}/eval/{split}/ with the outputs as Rollout records
and a score.yaml for scripts/score.py (COMET-22, COMETKiwi22 in the scoring env). name is
the run name, "base" for --base, or --name.
"""
import argparse
import json
from pathlib import Path

import yaml

from mtrl.common.train_config import load_train_config

SCORER_PARAMS = {"metricx24_qe": 1.2e9, "metricx24_ref": 1.2e9, "cometkiwi22": 0.56e9, "comet22": 0.56e9}   # as configs/zeroshot.yaml


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--env")
    ap.add_argument("--base", action="store_true", help="evaluate the base model without adapter")
    ap.add_argument("--adapter", help="adapter directory (default: the run's latest checkpoint)")
    ap.add_argument("--name", help="output name under runs/ (default: run name, or 'base')")
    ap.add_argument("--split")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-new-tokens", type=int, help="override eval.max_new_tokens")
    ap.add_argument("--batch-size", type=int, help="override eval.batch_size")
    ap.add_argument("--doc-split", action="store_true", help="translate sentence by sentence, score per document")
    args = ap.parse_args()
    run = load_train_config(args.config, args.env)

    from mtrl.common.env_setup import setup_env

    setup_env(run.env)
    from mtrl.common.jsonl_io import write_jsonl
    from mtrl.scoring.client import ensure_server, stop_server
    from mtrl.scoring.rule_gate import load_lid
    from mtrl.train.checkpoint import latest_adapter
    from mtrl.train.common import load_split
    from mtrl.train.evaluate import evaluate
    from mtrl.train.policy import load_policy

    t = run.train
    split = args.split or t.eval["split"]
    limit = args.limit if args.limit is not None else t.eval.get("limit")
    if args.max_new_tokens:
        t.eval["max_new_tokens"] = args.max_new_tokens
    if args.batch_size:
        t.eval["batch_size"] = args.batch_size
    label = f"{split}_sent" if args.doc_split else split
    adapter = None
    if not args.base:
        adapter = args.adapter or latest_adapter(run.ckpt_dir)
        if adapter is None:
            raise SystemExit(f"no checkpoint in {run.ckpt_dir}; pass --adapter or --base")
    name = args.name or ("base" if args.base else t.run_name)
    out_dir = run.env.path("runs_dir") / name / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)

    segs = load_split(run, split, limit)
    print(f"[eval] {name}: {len(segs)} segments of {split}, adapter={adapter}", flush=True)
    tok, model = load_policy(t.model["name"], run.env, adapter)
    if t.eval["sampling"]:
        import torch

        torch.manual_seed(t.seed)
    scorer, proc = ensure_server(run.env, log_path=out_dir / "scorer.log")
    try:
        rolls, rows, summary = evaluate(model, tok, segs, [run.lang(x.direction) for x in segs],
                                        template=t.prompt_template, thinking=t.thinking,
                                        max_new_tokens=t.eval["max_new_tokens"], batch_size=t.eval["batch_size"],
                                        model_name=t.model["name"], scorer=scorer,
                                        lid_model=load_lid(run.env.path("fasttext_lid")),
                                        copy_ratio_max=t.eval["copy_ratio_max"],
                                        max_reasoning_tokens=t.eval["max_reasoning_tokens"],
                                        sampling=t.eval["sampling"], doc_split=args.doc_split,
                                        decode_kwargs=t.eval.get("decode_kwargs"))
    finally:
        if proc is not None:
            stop_server(proc)
    write_jsonl(out_dir / f"{label}_segments.jsonl", rows)
    summary["_meta"] = {"batch_size": t.eval["batch_size"], "adapter": str(adapter) if adapter else None, "split": split, "limit": limit,
                        "doc_split": args.doc_split,
                        "config": args.config, "max_new_tokens": t.eval["max_new_tokens"],
                        "max_reasoning_tokens": t.eval["max_reasoning_tokens"], "sampling": t.eval["sampling"]}
    (out_dir / f"{label}_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    score_dir = write_for_score(run, name, split, rolls, label)
    print(json.dumps({k: v for k, v in summary.items() if k != "_meta"}, indent=1, ensure_ascii=False))
    print(f"[eval] COMET-22 / COMETKiwi22 (scoring env): python scripts/score.py --config {score_dir / 'score.yaml'}")


def write_for_score(run, name: str, split: str, rolls, label: str) -> Path:
    """runs/{name}/eval/{label}/: the outputs as Rollout records plus a zero-shot-style
    config, so scripts/score.py scores them with the full metric set (run_name is the
    path below runs_dir, which is where score.py looks for rollouts.jsonl)."""
    from mtrl.common.jsonl_io import write_jsonl

    t = run.train
    run_name = f"{name}/eval/{label}"
    d = run.env.path("runs_dir") / run_name
    d.mkdir(parents=True, exist_ok=True)
    write_jsonl(d / "rollouts.jsonl", [r.to_dict() for r in rolls])
    cfg = {"run_name": run_name, "seed": t.seed, "directions": t.data["directions"], "split": split,
           "n_per_direction": None, "limit": None, "models": [t.model], "thinking": [t.thinking],
           "greedy": not t.eval["sampling"],
           "sampling": {"n": 1, **t.eval["sampling"]} if t.eval["sampling"] else {"n": 0, "temperature": 0.0, "top_p": 1.0},
           "max_tokens": {"thinking_off": t.eval["max_new_tokens"], "thinking_on": t.eval["max_new_tokens"]},
           "chunk_size": 50, "prompt_template": t.prompt_template,
           "metrics": ["metricx24_qe", "metricx24_ref", "cometkiwi22", "comet22", "chrf", "bleu"],
           "scorer_params": SCORER_PARAMS, "gate": {"copy_ratio_max": t.eval["copy_ratio_max"]},
           "analysis": {"low_variance_eps": 0.02}}
    (d / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    return d


if __name__ == "__main__":
    main()
