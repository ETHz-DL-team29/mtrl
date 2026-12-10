"""docs/figures/compute_frontier_rep_penalty.png: ntrex_dev COMET-22 against cumulative training compute after
1-epoch SFT (step 11576, PFLOPs), seed 0, every checkpoint decoded greedily with repetition penalty 1.1
(configs/train/ablations/eval_rep_penalty.yaml), next to standard greedy decoding (dashed).
Reads runs/<run>/train_log.jsonl and runs/<run>_s<step>[_rep_penalty]/eval/ntrex_dev/scores.jsonl."""
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
R = Path(os.environ.get("MTRL_RUNS_DIR", ROOT / "runs"))


def cum_pf(run):
    per = {r["step"]: r for r in map(json.loads, open(R / run / "train_log.jsonl"))}
    total, out = 0.0, {}
    for s in sorted(per):
        total += (per[s].get("B_back_flops", 0) + per[s].get("B_test_flops", 0)) / 1e15
        out[s] = total
    return out


def comet(name):
    v = [r["metrics"]["comet22"] * 100 for r in map(json.loads, open(R / name / "eval/ntrex_dev/scores.jsonl"))]
    return sum(v) / len(v)


SERIES = [  # canonical method name, run, eval name (rep penalty), eval name (greedy), steps, color
    ("Continued SFT", "v1_sft_cont", "v1_sft_cont_s{}_rep_penalty", "v1_sft_cont_s{}",
     [11999, 12599, 13199, 13799, 14399], "#7a7a7a"),
    ("Standard GRPO", "rlfix_lr5e-6_v2", "rlfix_s{}_rep_penalty", "rlfix_lr5e-6_v2_s{}", [199, 399, 599, 799], "#257de0"),
    ("GRPO + Prompt-Once Stop-Gradient", "exp2_shared_prefix", "exp2_shared_prefix_s{}_rep_penalty",
     "exp2_shared_prefix_s{}", [199, 399, 599, 999], "#e0457b"),
]
fig, ax = plt.subplots(figsize=(9.8, 4.4))
sft_rep, sft_greedy = comet("exp1_sft_rep_penalty"), comet("exp1_sft_s11576")
for label, run, rep, greedy, steps, color in SERIES:
    pf = cum_pf(run)
    x = [0.0] + [pf[s] for s in steps]
    ax.plot(x, [sft_rep] + [comet(rep.format(s)) for s in steps], color=color, lw=2, marker="o", ms=4,
            label=f"{label}, repetition penalty")
    g = [(pf[s], comet(greedy.format(s))) for s in steps if (R / greedy.format(s) / "eval/ntrex_dev/scores.jsonl").exists()]
    if len(g) < 2:              # greedy evals exist only for some checkpoints of this run
        continue
    ax.plot([0.0] + [p[0] for p in g], [sft_greedy] + [p[1] for p in g], color=color, lw=1.2, ls="--", alpha=0.7,
            label=f"{label}, greedy")
ax.set(xlabel="cumulative training compute after SFT s11576 (PFLOPs)", ylabel="COMET-22 (ntrex_dev, 1000 segments)")
ax.grid(color="#e6e6e6", lw=0.8)
ax.spines[["top", "right"]].set_visible(False)
ax.set_xlim(left=0)
ax.legend(frameon=False, loc="center left", bbox_to_anchor=(1.01, 0.5))
fig.tight_layout()
fig.savefig(ROOT / "docs/figures/compute_frontier_rep_penalty.png", dpi=150)
