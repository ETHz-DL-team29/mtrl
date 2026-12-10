"""docs/figures/compute_frontier_greedy.png: ntrex_dev COMET-22 against cumulative training compute
B = B_test + B_back (PFLOPs) after 1-epoch SFT (step 11576), for Continued SFT, Standard GRPO,
GRPO + PODS 4/8, GRPO + Single PPO Epoch + PODS 4/8 (s199 ... s999, mean of 3 seeds; band = min-max
over seeds), and GRPO + Prompt-Once Stop-Gradient (val-best checkpoint of each seed).
Reads runs/<run>/train_log.jsonl and runs/<run>_s<step>/eval/ntrex_dev/scores.jsonl."""
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
R = Path(os.environ.get("MTRL_RUNS_DIR", ROOT / "runs"))
GROUPS = [  # canonical method name, runs (seeds 0-2), color
    ("Standard GRPO", ["rlfix_lr5e-6_v2", "v1_grpo_from_sft_seed1", "v1_grpo_from_sft_seed2"], "#257de0"),
    ("GRPO + PODS 4/8", ["exp2_downsample4", "exp2_downsample4_seed1", "exp2_downsample4_seed2"], "#00b894"),
    ("GRPO + Single PPO Epoch + PODS 4/8",
     ["exp2_ppo1_downsample4", "exp2_ppo1_downsample4_seed1", "exp2_ppo1_downsample4_seed2"], "#f2a600"),
]
STOPGRAD_RUNS = ["exp2_shared_prefix", "exp2_shared_prefix_seed1", "exp2_shared_prefix_seed2"]
STEPS = [199, 399, 599, 799, 999]


def cum_pf(run):
    per = {r["step"]: r for r in map(json.loads, open(R / run / "train_log.jsonl"))}   # last record per step
    total, out = 0.0, {}
    for s in sorted(per):
        total += (per[s].get("B_back_flops", 0) + per[s].get("B_test_flops", 0)) / 1e15
        out[s] = total
    return out


def comet(name):
    p = R / name / "eval/ntrex_dev/scores.jsonl"
    if not p.exists():
        return None
    v = [r["metrics"]["comet22"] for r in map(json.loads, open(p))]
    return sum(v) / len(v)


fig, ax = plt.subplots(figsize=(9.6, 4.4))
sft0 = comet("exp1_sft_s11576")
pf = cum_pf("v1_sft_cont")
sft = [(0.0, sft0)] + [(pf[s], comet(f"v1_sft_cont_s{s}")) for s in sorted(pf) if comet(f"v1_sft_cont_s{s}") is not None]
ax.plot(*zip(*sft), color="#7a7a7a", lw=2, marker="o", ms=4, label="Continued SFT")
for label, runs, color in GROUPS:
    pts = [[(cum_pf(r)[s], comet(f"{r}_s{s}")) for r in runs] for s in STEPS]
    x = [sum(p[0] for p in row) / 3 for row in pts]
    ys = [[p[1] for p in row] for row in pts]
    ax.fill_between([0] + x, [sft0] + [min(y) for y in ys], [sft0] + [max(y) for y in ys], color=color, alpha=0.15, lw=0)
    ax.plot([0] + x, [sft0] + [sum(y) / 3 for y in ys], color=color, lw=2, marker="o", ms=4, label=label)
pts_sg = []
for r in STOPGRAD_RUNS:
    val = [v for v in map(json.loads, open(R / r / "val_log.jsonl"))]
    s = max(val, key=lambda v: v["val_chrf"])["step"]
    pts_sg.append((cum_pf(r)[s], comet(f"{r}_s{s}")))
ax.scatter(*zip(*pts_sg), color="#e0457b", marker="D", s=36, zorder=3,
           label="GRPO + Prompt-Once Stop-Gradient (val-best, 3 seeds)")
ax.set(xlabel="cumulative training compute after SFT s11576 (PFLOPs)", ylabel="COMET-22 (ntrex_dev, 1000 segments)")
ax.grid(color="#e6e6e6", lw=0.8)
ax.spines[["top", "right"]].set_visible(False)
ax.set_xlim(left=0)
ax.legend(frameon=False, loc="center left", bbox_to_anchor=(1.01, 0.5))
fig.tight_layout()
fig.savefig(ROOT / "docs/figures/compute_frontier_greedy.png", dpi=150)
