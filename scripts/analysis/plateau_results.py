"""Tables for RESULTS.md: the plateau experiments (dev and held-out), with paired bootstrap intervals.

    python scripts/analysis/plateau_results.py [--runs /data/116-1/users/xuyao/mtrl/runs] [--out reports/plateau/tables.md]

Reads runs/{run}/eval_sent_dev/scores.jsonl (1,500 dev segments, 300 per direction) and
runs/{run}/eval_wmt26_heldout_lines/scores.jsonl (held-out documents translated line by line).
Metrics are averaged per segment or document. On held-out, COMET-22 and chrF++ use en-is and en-et only
(the directions with references); CometKiwi and gate pass use all five directions.
Intervals: 95% paired bootstrap over segments/documents (2,000 resamples). For seed groups, the per-item
difference is first averaged over the seeds, then resampled.
"""
import argparse
import json
import os
import sys

import numpy as np

DEV_METRICS = ["comet22", "chrf", "cometkiwi22", "metricx24_ref"]
REF_DIRS = ("en-is", "en-et")
SEEDS = (0, 1, 2)


def load(runs, run, split):
    p = os.path.join(runs, run, f"eval_{split}", "scores.jsonl")
    if not os.path.exists(p):
        return None
    out = {}
    with open(p) as f:
        for line in f:
            x = json.loads(line)
            out[x["seg_id"]] = x
    return out


def extra_budget(runs, run):
    s = json.load(open(os.path.join(runs, run, "summary.json")))
    init = s.get("init_from")
    base = json.load(open(os.path.join(runs, init, "summary.json")))["budget"]["total_flops"] if init else 0.0
    return s["budget"]["total_flops"] - base


class Split:
    def __init__(self, runs, split):
        self.runs, self.split, self.cache = runs, split, {}

    def get(self, run):
        if run not in self.cache:
            self.cache[run] = load(self.runs, run, self.split)
        return self.cache[run]

    def ids(self, run, metric):
        d = self.get(run)
        ids = sorted(d)
        if self.split.startswith("wmt26") and metric in ("comet22", "chrf", "metricx24_ref"):
            ids = [i for i in ids if i.split("/")[0] in REF_DIRS]
        return ids

    def vec(self, run, metric, ids):
        d = self.get(run)
        if metric == "gate":
            return np.array([float(d[i]["gate_ok"]) for i in ids])
        return np.array([d[i]["metrics"].get(metric, np.nan) for i in ids], float)

    def mean(self, run, metric):
        return float(np.nanmean(self.vec(run, metric, self.ids(run, metric))))

    def diff(self, group_a, group_b, metric, n_boot=2000, seed=0):
        """Mean of a - b over paired items; a and b are equal-length lists of runs (paired by position)."""
        ids = self.ids(group_a[0], metric)
        d = np.nanmean([self.vec(a, metric, ids) - self.vec(b, metric, ids) for a, b in zip(group_a, group_b)], 0)
        rng = np.random.default_rng(seed)
        bs = np.nanmean(d[rng.integers(0, len(ids), (n_boot, len(ids)))], 1)
        return float(np.nanmean(d)), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def fmt_diff(t, nd=3):
    m, lo, hi = t
    star = "" if lo > 0 or hi < 0 else " (n.s.)"
    return f"{m:+.{nd}f} [{lo:+.{nd}f}, {hi:+.{nd}f}]{star}"


def available(split, runs):
    return all(split.get(r) is not None for r in runs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="/data/116-1/users/xuyao/mtrl/runs")
    ap.add_argument("--out", default=None, help="also write the tables to this Markdown file")
    args = ap.parse_args()
    dev, ho = Split(args.runs, "sent_dev"), Split(args.runs, "wmt26_heldout_lines")
    lines = []
    p = lines.append

    def seeds(pat):
        return [pat.format(s=s) for s in SEEDS]

    # ---- dev: means per system (seed groups averaged)
    p("## Dev (sent_dev, 1,500 segments)\n")
    p("| System | Seeds | Extra budget (FLOPs) | COMET-22 | chrF++ | CometKiwi | MetricX-ref | Gate pass |")
    p("| --- | --- | --- | --- | --- | --- | --- | --- |")
    groups = [
        ("0.8B SFT plateau (start)", ["plateau/sft"]),
        ("0.8B GRPO, kappa=0", seeds("plateau/grpo_k0_s{s}")),
        ("0.8B SFT control (= GRPO kappa=0)", seeds("plateau/sft_ctrl_s{s}")),
        ("0.8B GRPO, kappa=64", seeds("plateau/grpo_k64_s{s}")),
        ("0.8B translation-only, kappa=64", seeds("plateau/trans_k64_s{s}")),
        ("0.8B shared prefixes K=2, kappa=64", seeds("plateau/shared2_k64_s{s}")),
        ("0.8B both, kappa=64", seeds("plateau/combo_k64_s{s}")),
        ("0.8B SFT control (= GRPO kappa=64)", seeds("plateau/sft_ctrl_k64_s{s}")),
        ("0.8B second SFT plateau (start)", ["plateau_b/sft"]),
        ("0.8B GRPO, kappa=0, second start", ["plateau_b/grpo_k0"]),
        ("0.8B SFT control, second start", ["plateau_b/sft_ctrl"]),
        ("2B SFT plateau (start)", ["plateau2b/sft"]),
        ("2B GRPO, kappa=0", seeds("plateau2b/grpo_k0_s{s}")),
        ("2B SFT control (= GRPO kappa=0)", seeds("plateau2b/sft_ctrl_s{s}")),
    ]
    for name, rs in groups:
        if not available(dev, rs):
            continue
        b = np.mean([extra_budget(args.runs, r) for r in rs])
        cells = [f"{np.mean([dev.mean(r, m) for r in rs]):.3f}" if m != "chrf" else f"{np.mean([dev.mean(r, m) for r in rs]):.2f}"
                 for m in DEV_METRICS + ["gate"]]
        p(f"| {name} | {len(rs)} | {b:.2e} | " + " | ".join(cells) + " |")

    p("\n## Dev: paired differences (a - b), 95% interval\n")
    p("| Comparison | COMET-22 | chrF++ | MetricX-ref (lower is better) |")
    p("| --- | --- | --- | --- |")
    comps = [
        ("0.8B GRPO kappa=0 - SFT control (3 seeds)", seeds("plateau/grpo_k0_s{s}"), seeds("plateau/sft_ctrl_s{s}")),
        ("0.8B GRPO kappa=64 - SFT control (3 seeds)", seeds("plateau/grpo_k64_s{s}"), seeds("plateau/sft_ctrl_k64_s{s}")),
        ("0.8B GRPO kappa=0 - GRPO kappa=64 (3 seeds)", seeds("plateau/grpo_k0_s{s}"), seeds("plateau/grpo_k64_s{s}")),
        ("0.8B translation-only - full update, kappa=64", seeds("plateau/trans_k64_s{s}"), seeds("plateau/grpo_k64_s{s}")),
        ("0.8B shared prefixes K=2 - full update, kappa=64", seeds("plateau/shared2_k64_s{s}"), seeds("plateau/grpo_k64_s{s}")),
        ("0.8B both - full update, kappa=64", seeds("plateau/combo_k64_s{s}"), seeds("plateau/grpo_k64_s{s}")),
        ("0.8B second start: GRPO kappa=0 - SFT control", ["plateau_b/grpo_k0"], ["plateau_b/sft_ctrl"]),
        ("2B GRPO kappa=0 - SFT control (3 seeds)", seeds("plateau2b/grpo_k0_s{s}"), seeds("plateau2b/sft_ctrl_s{s}")),
    ]
    for name, a, b in comps:
        if not available(dev, a + b):
            continue
        p(f"| {name} | {fmt_diff(dev.diff(a, b, 'comet22'))} | {fmt_diff(dev.diff(a, b, 'chrf'), 2)} | "
          f"{fmt_diff(dev.diff(a, b, 'metricx24_ref'), 2)} |")

    # ---- held-out
    p("\n## Held-out WMT26 documents (150, translated line by line)\n")
    p("COMET-22 and chrF++: en-is and en-et (60 documents with references). CometKiwi and gate pass: all five directions.\n")
    p("| System | COMET-22 | chrF++ | CometKiwi | Gate pass |")
    p("| --- | --- | --- | --- | --- |")
    ho_runs = ["zeroshot/qwen0.8b", "plateau/sft"] + [r for s in SEEDS for r in (f"plateau/grpo_k0_s{s}", f"plateau/sft_ctrl_s{s}")] + \
        ["plateau/grpo_k64_s0", "plateau/trans_k64_s0", "plateau/shared2_k64_s0", "plateau/combo_k64_s0", "plateau/sft_ctrl_k64_s0",
         "plateau_b/sft", "plateau_b/grpo_k0", "plateau_b/sft_ctrl",
         "zeroshot/qwen2b", "plateau2b/sft"] + [r for s in SEEDS for r in (f"plateau2b/grpo_k0_s{s}", f"plateau2b/sft_ctrl_s{s}")]
    for r in ho_runs:
        if ho.get(r) is None:
            continue
        p(f"| `{r}` | {ho.mean(r, 'comet22'):.3f} | {ho.mean(r, 'chrf'):.2f} | {ho.mean(r, 'cometkiwi22'):.3f} | {ho.mean(r, 'gate'):.3f} |")

    p("\n## Held-out: paired differences (a - b), 95% interval\n")
    p("| Comparison | COMET-22 | chrF++ | CometKiwi |")
    p("| --- | --- | --- | --- |")
    hcomps = [
        ("0.8B GRPO kappa=0 - SFT control (3 seeds)", seeds("plateau/grpo_k0_s{s}"), seeds("plateau/sft_ctrl_s{s}")),
        ("0.8B GRPO kappa=64 - SFT control (seed 0)", ["plateau/grpo_k64_s0"], ["plateau/sft_ctrl_k64_s0"]),
        ("0.8B GRPO kappa=0 - GRPO kappa=64 (seed 0)", ["plateau/grpo_k0_s0"], ["plateau/grpo_k64_s0"]),
        ("0.8B translation-only - full update, kappa=64 (seed 0)", ["plateau/trans_k64_s0"], ["plateau/grpo_k64_s0"]),
        ("0.8B shared prefixes K=2 - full update, kappa=64 (seed 0)", ["plateau/shared2_k64_s0"], ["plateau/grpo_k64_s0"]),
        ("0.8B both - full update, kappa=64 (seed 0)", ["plateau/combo_k64_s0"], ["plateau/grpo_k64_s0"]),
        ("0.8B second start: GRPO kappa=0 - SFT control", ["plateau_b/grpo_k0"], ["plateau_b/sft_ctrl"]),
        ("2B GRPO kappa=0 - SFT control (3 seeds)", seeds("plateau2b/grpo_k0_s{s}"), seeds("plateau2b/sft_ctrl_s{s}")),
        ("2B GRPO kappa=0 - 0.8B GRPO kappa=0 (seed 0)", ["plateau2b/grpo_k0_s0"], ["plateau/grpo_k0_s0"]),
    ]
    for name, a, b in hcomps:
        if not available(ho, a + b):
            continue
        p(f"| {name} | {fmt_diff(ho.diff(a, b, 'comet22'))} | {fmt_diff(ho.diff(a, b, 'chrf'), 2)} | "
          f"{fmt_diff(ho.diff(a, b, 'cometkiwi22'))} |")

    # ---- switch point: GRPO (final and best checkpoint) vs equal-budget SFT from SFT snapshots
    p("\n## Switch point: GRPO from SFT snapshots (seed 0)\n")
    p("GRPO kappa = 0 for 200 steps from the SFT model after N steps; `best` = its checkpoint with the best dev chrF++ "
      "(200 segments per direction, checked every 25 steps), which used only part of the RL budget. The SFT control spends "
      "the full RL budget. Held-out: COMET-22 / chrF++ on en-is + en-et.\n")
    p("| SFT steps | Start (dev COMET-22) | Best at step | GRPO final − control, dev COMET-22 | best − control, dev COMET-22 | "
      "GRPO final − control, held-out COMET-22 | best − control, held-out COMET-22 | best − control, held-out chrF++ |")
    p("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for n in (500, 1500, 4000, 7500):
        start = "plateau/sft" if n == 7500 else f"switch/sft_step{n}"
        g, b = f"switch/grpo_at{n}", f"switch/grpo_at{n}/best"
        c = "plateau/sft_ctrl_s0" if n == 7500 else f"switch/ctrl_at{n}"
        if not (available(dev, [start, g, b, c]) and available(ho, [g, b, c])):
            continue
        bstep = json.load(open(os.path.join(args.runs, b, "summary.json")))["steps"]
        p(f"| {n} | {dev.mean(start, 'comet22'):.3f} | {bstep} | {fmt_diff(dev.diff([g], [c], 'comet22'))} | "
          f"{fmt_diff(dev.diff([b], [c], 'comet22'))} | {fmt_diff(ho.diff([g], [c], 'comet22'))} | "
          f"{fmt_diff(ho.diff([b], [c], 'comet22'))} | {fmt_diff(ho.diff([b], [c], 'chrf'), 2)} |")

    # ---- where the RL compute goes (kappa = 0)
    p("\n## Compute split of the RL phase (seed 0, extra over the SFT start)\n")
    p("| Run | Generation | Reward scoring | Backward | Total |")
    p("| --- | --- | --- | --- | --- |")
    for r in ["plateau/grpo_k0_s0", "plateau/grpo_k64_s0", "plateau/trans_k64_s0", "plateau/shared2_k64_s0", "plateau/combo_k64_s0",
              "plateau2b/grpo_k0_s0"]:
        try:
            s = json.load(open(os.path.join(args.runs, r, "summary.json")))
        except FileNotFoundError:
            continue
        base = json.load(open(os.path.join(args.runs, s["init_from"], "summary.json")))["budget"]
        b = s["budget"]
        gen, sc = b["b_test_gen"], b["b_test_score"]
        back = b["b_back"] - base["b_back"]
        tot = gen + sc + back
        p(f"| `{r}` | {gen:.2e} ({gen / tot:.0%}) | {sc:.2e} ({sc / tot:.0%}) | {back:.2e} ({back / tot:.0%}) | {tot:.2e} |")

    text = "\n".join(lines) + "\n"
    sys.stdout.write(text)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w") as f:
            f.write("<!-- generated by scripts/analysis/plateau_results.py -->\n\n" + text)


if __name__ == "__main__":
    main()
