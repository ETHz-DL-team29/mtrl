"""Figures for the project report, then the single-file page: template.html with every <img data-fig=...>
inlined as a data URI -> index.html. Reads runs/<run>/{train_log,val_log}.jsonl and
runs/<name>/eval/ntrex_dev/scores.jsonl; numbers not in the logs (paired-bootstrap intervals of the dev
evaluations, thinking costs from docs/experiments_2026-12-02.md) are written in below.

    python reports/project_report/make_figures.py
"""
import base64
import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#e5e5e5", "grid.linewidth": 0.6,
                     "legend.frameon": False, "savefig.dpi": 150, "savefig.bbox": "tight"})


def read(run, name):
    return [json.loads(line) for line in open(ROOT / "runs" / run / name)]


def cum_pf(run):
    c, out = 0.0, {}
    for r in read(run, "train_log.jsonl"):
        c += r.get("B_test_flops", 0) + r.get("B_back_flops", 0)
        out[r["step"]] = c / 1e15
    return out


# Figure 1: COMET-22 gain over the SFT start against RL compute. Filled: 3-seed mean (segment scores averaged
# over seeds, then paired bootstrap) or a single run, with 95 % intervals; hollow: the individual seeds.
groups = [
    ("RL from SFT (GRPO 3-seed mean, DAPO)", "o", "C0", [(29.0, 3.26, 2.53, 4.04), (28.7, 3.35, 2.46, 4.25)],
     [(29.1, 3.14), (28.8, 3.04), (29.1, 3.59)]),
    ("Exp II from SFT (A; C and A+C 3-seed means)", "s", "C3",
     [(15.2, 2.74, 2.03, 3.54), (17.0, 3.65, 2.99, 4.48), (10.1, 2.59, 1.96, 3.30)],
     [(17.2, 3.30), (16.8, 4.15), (17.1, 3.51), (10.1, 2.88), (10.1, 1.67), (10.1, 3.22)]),
    ("RL from base (GRPO, DAPO)", "^", "C7", [(34.0, -1.13, -2.26, 0.02), (28.9, -1.16, -2.27, 0.04)], []),
]
fig, ax = plt.subplots(figsize=(6.4, 4.0))
for label, m, c, pts, seeds in groups:
    x, y, lo, hi = map(np.array, zip(*pts))
    ax.errorbar(x, y, yerr=[y - lo, hi - y], fmt=m, color=c, ms=6, capsize=3, lw=1, label=label)
    if seeds:
        ax.plot(*zip(*seeds), m, mfc="none", mec=c, ms=5, mew=0.9)
ax.plot([], [], "o", mfc="none", mec="0.4", ms=5, label="individual seeds")
for x, y, t in [(15.2, 2.74, "A"), (17.0, 3.65, "C"), (10.1, 2.59, "A+C")]:
    ax.annotate(t, (x, y), xytext=(7, -3), textcoords="offset points", fontsize=9)
ax.axhline(0, color="k", lw=0.8)
ax.text(0.5, 0.15, "SFT start (COMET-22 0.6658)", fontsize=9)
ax.set_xlim(0, 36)
ax.set_xlabel("RL compute $B = B_{test} + B_{back}$ (PFLOPs)")
ax.set_ylabel(r"$\Delta$COMET-22 vs SFT ($\times$100)")
ax.legend(loc="lower left", fontsize=8.5)
fig.savefig(OUT / "fig1_gain_vs_compute.png")

# Figure 2: COMET-22 per direction
systems = [("exp1_base", "Qwen3.5-2B base"), ("exp1_sft_s11576", "SFT (1 epoch)"),
           (["rlfix_lr5e-6_v2_s799", "v1_grpo_from_sft_seed1_s599", "v1_grpo_from_sft_seed2_s899"], "SFT → GRPO (3 seeds)"),
           ("v1_grpo_s299", "base → GRPO"), ("index_translate_2b", "Index-Translate-2B"), ("nllb_1.3b", "NLLB-200 1.3B")]
dirs = ["en-hy", "en-kk", "en-be", "en-is", "en-cs"]


def by_dir(name):
    d = {}
    for x in map(json.loads, open(ROOT / "runs" / name / "eval/ntrex_dev/scores.jsonl")):
        if x["metrics"].get("comet22") is not None:
            d.setdefault(x["seg_id"].split("/")[0], []).append(x["metrics"]["comet22"])
    return [np.mean(d[k]) for k in dirs]


fig, ax = plt.subplots(figsize=(8.0, 3.6))
w = 0.8 / len(systems)
for j, (names, label) in enumerate(systems):
    v = np.mean([by_dir(n) for n in ([names] if isinstance(names, str) else names)], axis=0)
    ax.bar(np.arange(len(dirs)) + (j - (len(systems) - 1) / 2) * w, v, w, label=label, color=f"C{[7, 0, 3, 8, 2, 4][j]}")
ax.set_xticks(np.arange(len(dirs)), dirs)
ax.set_ylim(0.45, 0.92)
ax.set_ylabel("COMET-22 (ntrex_dev)")
ax.grid(axis="x", visible=False)
ax.legend(ncol=3, fontsize=8.5, loc="lower center", bbox_to_anchor=(0.5, 1.0))
fig.savefig(OUT / "fig2_per_direction.png")

# Figure 3: policy entropy, GRPO from SFT
fig, ax = plt.subplots(figsize=(6.4, 3.6))
for run, label, c in [("exp1_grpo_from_sft", "lr 2e-5", "C1"), ("rlfix_kl0.04", "lr 2e-5 + KL 0.04 to SFT", "C3"),
                      ("rlfix_lr5e-6_v2", "lr 5e-6 (v1)", "C0")]:
    tr = [r for r in read(run, "train_log.jsonl") if "entropy" in r]
    s = np.array([r["step"] for r in tr]); e = np.array([r["entropy"] for r in tr])
    k = 25
    ax.plot(s[k - 1:], np.convolve(e, np.ones(k) / k, "valid"), color=c, lw=1.5, label=label)
ax.set_xlabel("training step")
ax.set_ylabel("policy entropy (nats/token, 25-step mean)")
ax.set_xlim(0, 1000)
ax.legend(fontsize=9, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0))
fig.savefig(OUT / "fig3_entropy.png")

# Figure 4: validation chrF++ against cumulative compute, Exp II
fig, ax = plt.subplots(figsize=(6.4, 3.6))
for run, label, c, m in [("rlfix_lr5e-6_v2", "GRPO (seed 0)", "C0", "o"), ("exp2_ppo1", "A: 1 PPO epoch", "C1", "v"),
                         ("exp2_downsample4", "C: update 4 of 8 rollouts", "C2", "s"),
                         ("exp2_ppo1_downsample4", "A + C", "C3", "D")]:
    cb = cum_pf(run)
    val = read(run, "val_log.jsonl")
    ax.plot([cb[v["step"]] for v in val], [v["val_chrf"] for v in val], color=c, marker=m, ms=4, lw=1.3, label=label)
ax.set_xlabel("cumulative RL compute (PFLOPs)")
ax.set_ylabel("validation chrF++ (ntrex_val, 200 seg.)")
ax.legend(fontsize=9, loc="lower right")
fig.savefig(OUT / "fig4_val_vs_compute.png")

# Figure 5: thinking on the base model, quality and generated tokens (relative to thinking off)
fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.6, 3.0))
lab = ["off", "128", "256", "natural\n(≤ 4096)"]
a1.bar(lab, [0.6275, 0.5624, 0.5546, 0.5088], color=["C0", "C1", "C1", "C1"])
a1.set_ylim(0.45, 0.66); a1.set_ylabel("COMET-22"); a1.grid(axis="x", visible=False)
a2.bar(lab, [1, 3.2, 5.0, 58], color=["C0", "C1", "C1", "C1"])
a2.set_yscale("log"); a2.set_ylabel("generated tokens (× thinking off)"); a2.grid(axis="x", visible=False)
for i, v in enumerate([1, 3.2, 5.0, 58]):
    a2.annotate(f"{v:g}×", (i, v), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=9)
a2.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:g}"))
for a in (a1, a2):
    a.tick_params(axis="x", labelsize=9)
    a.set_xlabel("thinking (reasoning-token budget)")
fig.tight_layout()
fig.savefig(OUT / "fig5_thinking.png")

html = re.sub(r'data-fig="([^"]+)" src=""',
              lambda m: f'src="data:image/png;base64,{base64.b64encode((ROOT / m.group(1)).read_bytes()).decode()}"',
              (OUT / "template.html").read_text())
(OUT / "index.html").write_text(html)
print(f"index.html: {len(html) / 1e6:.2f} MB")
