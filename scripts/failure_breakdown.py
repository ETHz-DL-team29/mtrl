"""Failure types per system and the gain left on segments where both systems pass the rule gate (#9).

    python scripts/failure_breakdown.py --ref SFT SFT=exp1_sft_s11576 \
        GRPO=rlfix_lr5e-6_v2_s799,v1_grpo_from_sft_seed1_s599,v1_grpo_from_sft_seed2_s899

Each positional argument is `label=run[,run...]` (seeds) or a single run name, read from
runs/<run>/eval/<split>/{scores,rollouts}.jsonl. Failure rates count every (seed, segment) output:
rule-gate rejections by reason, and outputs cut at the token limit (finish_reason "length", which on
these models is almost always a repetition loop). "Both gate OK" keeps the segments where every seed
of the system and of --ref passes the gate, and reports the seed-mean difference on them.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

REASONS = ("length_ratio", "wrong_lang", "wrong_script", "copy_source", "empty")
DIFFS = (("comet22", "COMET-22", 100), ("chrf", "chrF++", 1), ("metricx24_ref", "MetricX-ref ↓", 1))


def read(path):
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def load(spec: str, split: str):
    label, _, runs = spec.partition("=")
    runs = (runs or label).split(",")
    seeds = []
    for run in runs:
        d = Path("runs") / run / "eval" / split
        finish = {r["seg_id"]: r["finish_reason"] for r in read(d / "rollouts.jsonl")}
        seeds.append({s["seg_id"]: {**s, "finish_reason": finish[s["seg_id"]]} for s in read(d / "scores.jsonl")})
    return label, seeds


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("systems", nargs="+")
    ap.add_argument("--split", default="ntrex_dev")
    ap.add_argument("--ref", required=True, help="system label the Both-Gate-OK gain is measured against")
    args = ap.parse_args()
    systems = dict(load(s, args.split) for s in args.systems)
    ref = systems[args.ref]

    head = ["Gate pass", *REASONS, "Cut at limit", "Both gate OK n"] + [f"Δ {lab}" for _, lab, _ in DIFFS]
    print("| System | " + " | ".join(head) + " |")
    print("|---|" + "---:|" * len(head))
    for label, seeds in systems.items():
        outs = [s for seed in seeds for s in seed.values()]
        reasons = Counter(s["gate_reason"] for s in outs)
        row = [f"{100 * reasons['ok'] / len(outs):.1f} %"] + [f"{100 * reasons[r] / len(outs):.1f} %" for r in REASONS]
        row.append(f"{100 * sum(s['finish_reason'] == 'length' for s in outs) / len(outs):.1f} %")
        if seeds is ref:
            row += ["–"] * (1 + len(DIFFS))
        else:
            ok = [i for i in ref[0] if all(seed[i]["gate_ok"] for seed in seeds + ref)]
            row.append(f"{len(ok)} / {len(ref[0])}")
            for m, _, k in DIFFS:
                mean = lambda ss, i: sum(s[i]["metrics"][m] for s in ss) / len(ss)
                row.append(f"{k * sum(mean(seeds, i) - mean(ref, i) for i in ok) / len(ok):+.2f}")
        print(f"| {label} | " + " | ".join(row) + " |")


if __name__ == "__main__":
    main()
