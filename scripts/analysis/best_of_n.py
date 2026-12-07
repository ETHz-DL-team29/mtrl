"""Best-of-N reranking with the reward (MetricX-QE behind the gate) against greedy decoding and GRPO.

    python scripts/analysis/best_of_n.py [--runs DIR]

Needs runs/{run}/eval_sent_dev_bo{N}/scores.jsonl (scripts/evaluate.py --samples N) and the greedy
runs/{run}/eval_sent_dev/scores.jsonl. For every n <= N, the pick among the first n samples is the one
with the highest reward (ties: lowest sample index). Reported per n: reference-based metrics of the picks,
the test-time FLOPs per segment, and how many translated segments it takes before best-of-n has spent
as much compute as the GRPO training run (the break-even point for training once vs reranking every time).

FLOPs per sample, following mtrl.common.flops_accounting: generation 2 * N_policy * (prompt + output
tokens), scoring 2 * N_scorer * scorer tokens. Scorer tokens per sample are not logged at evaluation, so
they are taken as the average per rollout in the GRPO run's own training budget (same task and prompt).
"""
import argparse
import json
import os

import numpy as np

METRICS = ["comet22", "chrf", "metricx24_ref", "cometkiwi22"]


def load(path):
    out = {}
    with open(path) as f:
        for line in f:
            x = json.loads(line)
            out.setdefault(x["seg_id"], {})[x["sample_idx"]] = x
    return out


def load_rollouts(path):
    out = {}
    with open(path) as f:
        for line in f:
            x = json.loads(line)
            out[(x["seg_id"], x["sample_idx"])] = x["n_prompt_tokens"] + x["n_translation_tokens"]
    return out


def boot(d, n_boot=2000, seed=0):
    rng = np.random.default_rng(seed)
    bs = np.nanmean(d[rng.integers(0, len(d), (n_boot, len(d)))], 1)
    return float(np.nanmean(d)), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="/data/116-1/users/xuyao/mtrl/runs")
    ap.add_argument("--grpo", nargs="+", default=["plateau/grpo_k0_s0", "plateau/grpo_k0_s1", "plateau/grpo_k0_s2"],
                    help="greedy GRPO runs to compare with (their mean); the first also gives the budget")
    args = ap.parse_args()
    R = args.runs
    g0 = json.load(open(os.path.join(R, args.grpo[0], "summary.json")))
    b = g0["budget"]
    rl_extra = g0["budget"]["total_flops"] - json.load(open(os.path.join(R, g0["init_from"], "summary.json")))["budget"]["total_flops"]
    n_rollouts = 200 * 8 * 8                     # steps * sources per step * G of the plateau GRPO runs
    score_tok = b["score_tokens"] / n_rollouts
    print(f"GRPO extra training budget: {rl_extra:.3e} FLOPs; scorer tokens per sample (from training): {score_tok:.1f}\n")

    grpo = [load(os.path.join(R, r, "eval_sent_dev", "scores.jsonl")) for r in args.grpo]
    for run, N in [("plateau/sft", 16), ("plateau/grpo_k0_s0", 8)]:
        p = os.path.join(R, run, f"eval_sent_dev_bo{N}", "scores.jsonl")
        if not os.path.exists(p):
            print(f"{run}: no best-of-{N} scores yet\n")
            continue
        s = load(p)
        toks = load_rollouts(os.path.join(R, run, f"eval_sent_dev_bo{N}", "rollouts.jsonl"))
        greedy = load(os.path.join(R, run, "eval_sent_dev", "scores.jsonl"))
        n_pol = 0.8e9 if "2b" not in run else 2.0e9
        ids = sorted(set(s) & set(greedy))
        greedy_tok = np.mean([toks[(i, 0)] for i in ids])    # a sample's length stands in for the greedy one
        gen_cost = 2 * n_pol * greedy_tok
        print(f"## {run}: best-of-n reranking on dev ({len(ids)} segments)\n")
        print("| n | COMET-22 | chrF++ | MetricX-ref | CometKiwi | Gate pass | FLOPs per segment | "
              "COMET-22 vs greedy GRPO | Break-even segments |")
        print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        row = lambda name, picks, flops, vs, be: print(
            f"| {name} | " + " | ".join(f"{np.nanmean([x['metrics'].get(m, np.nan) for x in picks]):.3f}" if m != "chrf"
                                         else f"{np.nanmean([x['metrics'].get(m, np.nan) for x in picks]):.2f}" for m in METRICS)
            + f" | {np.mean([x['gate_ok'] for x in picks]):.3f} | {flops:.2e} | {vs} | {be} |")
        gr_c = np.nanmean([[g[i][-1]["metrics"].get("comet22", np.nan) for i in ids] for g in grpo], 0)
        row("greedy", [greedy[i][-1] for i in ids], gen_cost,
            "%+.3f [%+.3f, %+.3f]" % boot(np.array([greedy[i][-1]["metrics"].get("comet22", np.nan) for i in ids]) - gr_c), "")
        n = 1
        while n <= N:
            picks = []
            for i in ids:
                cand = [s[i][k] for k in range(n) if k in s[i]]
                picks.append(max(cand, key=lambda x: (x["reward"] if x["reward"] is not None else -1.0, -x["sample_idx"])))
            flops = sum(2 * n_pol * np.mean([toks[(i, k)] for i in ids]) + 2 * 1.2e9 * score_tok for k in range(n))
            if n == 1:
                flops -= 2 * 1.2e9 * score_tok      # one sample needs no scoring
            d = np.array([x["metrics"].get("comet22", np.nan) for x in picks]) - gr_c
            be = f"{rl_extra / (flops - gen_cost):,.0f}" if flops > gen_cost else ""
            row(f"{n} (sampled)" if n == 1 else f"best of {n}", picks, flops, "%+.3f [%+.3f, %+.3f]" % boot(d), be)
            n *= 2
        print()


if __name__ == "__main__":
    main()
