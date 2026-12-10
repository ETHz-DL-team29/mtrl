"""docs/figures/rl_stability_entropy.png: GRPO from SFT s11576, validation chrF++ and rollout entropy
against prompts seen (B x steps), for lr 2e-5, lr 2e-5 + KL to SFT, lr 5e-6, and lr 5e-6 with B = 4.
Reads runs/<run>/{train_log,val_log}.jsonl (synced from the server)."""
import json
import os
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
R = Path(os.environ.get("MTRL_RUNS_DIR", ROOT / "runs"))
RUNS = [  # run, label, prompts per step, color (categorical slots 1-4, fixed order)
    ("exp1_grpo_from_sft", "lr 2e-5", 1, "#f47230"),
    ("rlfix_kl0.04", "lr 2e-5 + KL 0.04 to SFT", 1, "#f2a600"),
    ("rlfix_lr5e-6_v2", "lr 5e-6", 1, "#257de0"),
    ("rlfix_v1_lr5e-6_b4", "lr 5e-6, B = 4", 4, "#00b894"),
]


def read(run, name):
    return [json.loads(line) for line in open(R / run / name)]


fig, (ax_v, ax_e) = plt.subplots(1, 2, figsize=(12, 4.2))
for run, label, b, color in RUNS:
    val = read(run, "val_log.jsonl")
    x = [(v["step"] + 1) * b for v in val]
    y = [v["val_chrf"] for v in val]
    ax_v.plot(x, y, color=color, lw=2, marker="o", ms=4, label=label)
    ax_v.annotate(f"{y[-1]:.1f}", (x[-1], y[-1]), xytext=(5, 0), textcoords="offset points",
                  va="center", fontsize=9, color="#333333")

    steps = {r["step"]: r for r in read(run, "train_log.jsonl") if not r.get("skipped")}
    xs = sorted(steps)
    w = max(1, 50 // b)                                  # 50-prompt window
    ent = [sum(steps[s]["entropy"] for s in xs[i - w + 1:i + 1]) / w for i in range(w - 1, len(xs))]
    ax_e.plot([(s + 1) * b for s in xs[w - 1:]], ent, color=color, lw=2, label=label)

ax_v.set(title="Validation chrF++ (ntrex_val, 200 segments)", xlabel="prompts seen", ylabel="chrF++")
ax_e.set(title="Rollout entropy (50-prompt mean)", xlabel="prompts seen", ylabel="entropy")
for ax in (ax_v, ax_e):
    ax.grid(color="#e6e6e6", lw=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlim(0, 2050)
ax_v.legend(frameon=False, loc="lower left")
fig.suptitle("GRPO from SFT s11576", x=0.01, ha="left", fontsize=12)
fig.tight_layout()
fig.savefig(ROOT / "docs/figures/rl_stability_entropy.png", dpi=150)
