"""Markdown table of evaluated systems with paired bootstrap differences (#9 protocol).

    python scripts/summarize_evals.py --ref exp1_sft_s11576 \
        GRPO=rlfix_lr5e-6_v2_s799,v1_grpo_from_sft_seed1_s599,v1_grpo_from_sft_seed2_s899 exp1_sft_s11576
    python scripts/summarize_evals.py --split wmt26_test_sent --by-direction base exp1_sft_s11576

Each positional argument is a system: `label=run[,run...]` (seeds) or a single run name. Reads
runs/<run>/eval/<split>/scores.jsonl and rollouts.jsonl; references from
data/processed/<direction>/<data split>.jsonl (the split without a `_sent` suffix). Columns:
COMET-22 (primary), COMETKiwi22, MetricX-ref, chrF++ (segment means), BLEU (corpus), then the
difference to each --ref system with a 95 % paired bootstrap interval (1000 resamples).
"""
import argparse
import json
from pathlib import Path

from mtrl.analysis.paired import make_system, mean_metric, paired_bootstrap

COLS = [("comet22", "COMET-22", 1, 4), ("cometkiwi22", "COMETKiwi22", 1, 4), ("metricx24_ref", "MetricX-ref ↓", 1, 2),
        ("chrf", "chrF++", 1, 2), ("bleu", "BLEU", 1, 2)]
DIFFS = [("comet22", "COMET-22"), ("chrf", "chrF++"), ("bleu", "BLEU")]


def read(path):
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def load_run(run: str, split: str) -> dict:
    d = Path("runs") / run / "eval" / split
    hyp = {r["seg_id"]: r["translation"] for r in read(d / "rollouts.jsonl")}
    return {s["seg_id"]: {"metrics": s["metrics"], "hyp": hyp[s["seg_id"]]} for s in read(d / "scores.jsonl")}


def seg_ids(s, metric):
    return sorted(s.bleu_stats[0] if metric == "bleu" else s.values[metric])


def table(systems, refs):
    head = [c[1] for c in COLS] + [f"Δ {lab} vs {r.name}" for r in refs for _, lab in DIFFS]
    print("| System | n | " + " | ".join(head) + " |")
    print("|---|---|" + "---|" * len(head))
    for s in systems:
        row = [f"{c[2] * mean_metric(s, c[0], ids):.{c[3]}f}" if (ids := seg_ids(s, c[0])) else "–" for c in COLS]
        for r in refs:
            for m, _ in DIFFS:
                if r is s:
                    row.append("–")
                    continue
                d, lo, hi = paired_bootstrap(s, r, m)
                k = 100 if m == "comet22" else 1
                row.append(f"{k * d:+.2f} [{k * lo:+.2f}, {k * hi:+.2f}]")
        print(f"| {s.name} | {len(seg_ids(s, 'comet22'))} | " + " | ".join(row) + " |")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("systems", nargs="+")
    ap.add_argument("--split", default="ntrex_dev", help="eval label under runs/<run>/eval/")
    ap.add_argument("--ref", action="append", default=[], help="system label to compare against (repeatable)")
    ap.add_argument("--by-direction", action="store_true")
    args = ap.parse_args()

    data_split = args.split.removesuffix("_sent")
    specs = [(a.split("=", 1)[0], a.split("=", 1)[1].split(",")) if "=" in a else (a, [a]) for a in args.systems]
    runs = {label: [load_run(r, args.split) for r in rs] for label, rs in specs}
    directions = sorted({i.split("/")[0] for seeds in runs.values() for s in seeds for i in s})
    refs = {}
    for d in directions:
        for line in open(Path("data/processed") / d / f"{data_split}.jsonl", encoding="utf-8"):
            seg = json.loads(line)
            refs[seg["seg_id"]] = seg["ref"]
    groups = {"all": None} if not args.by_direction else {d: d for d in directions}
    for title, d in groups.items():
        sel = {lab: [{i: v for i, v in s.items() if d is None or i.startswith(d + "/")} for s in seeds]
               for lab, seeds in runs.items()}
        systems = {lab: make_system(lab, seeds, refs) for lab, seeds in sel.items() if all(seeds)}
        if args.by_direction:
            print(f"\n### {title}\n")
        table(list(systems.values()), [systems[r] for r in args.ref if r in systems])


if __name__ == "__main__":
    main()
