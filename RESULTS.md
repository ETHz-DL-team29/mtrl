# Results: RL post-training for low-resource MT (2026-12-05)

What was run, what it shows, and what is still open. All runs: en→{is, hy, be, kk, et} mixed, Qwen3.5-0.8B unless marked 2B, one A40 (48 GB). The full tables with every system and interval are in [`reports/plateau/tables.md`](reports/plateau/tables.md); regenerate them with

```bash
/data/116-1/users/xuyao/mtrl/envs/mtrl-score/bin/python scripts/analysis/plateau_results.py --out reports/plateau/tables.md
```

## Summary

1. **QE-reward RL beats SFT at equal compute, but only once SFT has plateaued.** GRPO without reasoning (kappa = 0), started from an SFT model trained to its plateau, beats spending the same FLOPs on more SFT. This holds at 0.8B and 2B, for every seed, from two separately trained SFT starting points, and on the held-out WMT26 documents (COMET-22 +0.035 at both sizes). Started from a short SFT warm-up instead, SFT wins.
2. **Reasoning does not pay off at 0.8B.** GRPO without reasoning beats GRPO with a 64-token think block on COMET-22 (dev +0.012, held-out +0.009) and costs about 21% less. With reasoning, GRPO no longer beats its equal-budget SFT control on COMET-22.
3. **The efficiency interventions save compute without improving quality.** Translation-only updates (−29% RL compute) and shared prefixes (K = 2, −11%) match the full update on held-out COMET-22 within noise; combining both (−39%) loses 0.010. They apply only to the reasoning setting, which itself does not pay off at this size.
4. **Open:** reasoning at 2B was not tested, nor a warm-up that teaches the model to reason (see "Open questions").

The proposal's headline (reasoning + selective updates + prefix reuse) is therefore not supported at 0.8B. What the data support is: *switching from SFT to QE-reward RL at the SFT plateau is the compute-efficient choice, at both model sizes.*

## Experiments

| Name | Configs / suite | What it tests |
| --- | --- | --- |
| Main suite | `configs/suites/main.yaml` | Experiments I–IV of the proposal, from a short SFT warm-up (300 steps) |
| Plateau | `configs/suites/plateau.yaml` | SFT to plateau (`p0_sft_plateau`, up to 7,500 steps, early stopping on dev chrF++), then GRPO kappa = 0 and an equal-budget SFT control, 3 seeds |
| Plateau round 2 | `configs/suites/plateau2.yaml` | From the same SFT plateau: GRPO kappa = 64 (full, translation-only, shared prefixes K = 2, both) and its SFT control, 3 seeds |
| Second start | `configs/suites/plateau_b.yaml` | A second SFT plateau (seed 1) with GRPO kappa = 0 and its control on top |
| 2B | `configs/suites/plateau_2b.yaml` | The plateau suite with Qwen3.5-2B |

`scripts/plateau_all.sh` runs round 2, the second start and 2B, with all evaluations, in order (restartable).

Common settings for the RL runs: GRPO, G = 8, 8 sources per step, 200 steps, reward = fixed MetricX-24-QE behind the gate. The SFT control continues SFT from the same checkpoint until it has spent the same extra FLOPs (`budget.match_budget_of`). "Extra budget" is everything spent after the shared SFT starting point: generation + reward scoring + backward.

### Evaluation

- **Dev:** `sent_dev`, 1,500 sentence segments (300 per direction) with references. COMET-22, chrF++, CometKiwi-22, MetricX-24 (ref), gate pass.
- **Held-out:** the 150 held-out WMT26 documents. Each document is translated line by line and rejoined (`scripts/evaluate.py --line-split`), because the models are trained on sentences and degrade on whole documents. Only en-is and en-et have references, so COMET-22 and chrF++ cover 60 documents; CometKiwi and gate pass cover all five directions.
- **Intervals:** 95% paired bootstrap over segments or documents (2,000 resamples); for seed groups the per-item difference is averaged over seeds first.

## 1. Short warm-up: SFT wins

From the 300-step SFT warm-up (dev chrF++ 19.5), every RL run in the main suite ended below SFT trained for the same budget: the matched SFT run reached dev chrF++ 24.9, the best RL runs about 20.1 (`reports/main/frontier.md`). At this point SFT still improves fast, so spending compute on it beats RL.

## 2. From the SFT plateau: GRPO wins

| Setting | Test | GRPO − SFT control: COMET-22 | chrF++ |
| --- | --- | --- | --- |
| 0.8B, 3 seeds | dev | +0.016 [+0.011, +0.021] | +0.66 [+0.19, +1.12] |
| 0.8B, second SFT start, 1 seed | dev | +0.011 [+0.004, +0.018] | +0.84 [+0.21, +1.47] |
| 2B, 3 seeds | dev | +0.019 [+0.014, +0.023] | +0.44 [−0.06, +0.93] (n.s.) |
| 0.8B, 3 seeds | held-out | +0.035 [+0.027, +0.043] | +3.22 [+2.60, +3.89] |
| 2B, seed 0 | held-out | +0.036 [+0.020, +0.052] | +2.78 [+2.02, +3.58] |

Held-out levels (COMET-22 / chrF++ on en-is + en-et):

| Model | Zero-shot | SFT plateau | SFT control (+ RL budget) | GRPO kappa = 0 |
| --- | --- | --- | --- | --- |
| 0.8B | 0.347 / 22.3 | 0.567 / 37.3 | 0.574 / 38.0 (3 seeds) | 0.609 / 41.2 (3 seeds) |
| 2B | 0.501 / 33.7 | 0.601 / 39.5 | 0.615 / 40.2 | 0.651 / 42.9 |

- The extra budget is small: about 1e16 FLOPs at 0.8B, 9% of what the SFT plateau cost (1.1e17).
- GRPO is also more reliable: held-out gate pass 98–100% against 86–96% for SFT (fewer off-target, copied or empty outputs). One SFT control seed (`sft_ctrl_s2`) ended below its own starting point.
- 0.8B with GRPO (0.610) beats 2B with SFT alone (0.601) on held-out COMET-22.
- On dev, chrF++ peaked early in some GRPO runs (second start: 34.4 at step 50, 33.3 at step 200) while MetricX kept improving, a sign of the policy drifting toward the reward.

## 3. Reasoning and the efficiency interventions (0.8B)

All from the same SFT plateau, kappa = 64 unless stated. Extra budget and dev means over 3 seeds; held-out is seed 0 only.

| Run | Extra budget | Dev COMET-22 | Dev chrF++ | Held-out COMET-22 | Held-out chrF++ |
| --- | --- | --- | --- | --- | --- |
| GRPO, kappa = 0 | 1.00e16 | 0.701 | 33.19 | 0.610 | 41.48 |
| GRPO, full update | 1.27e16 | 0.689 | 32.76 | 0.601 | 41.10 |
| Translation-only update | 0.90e16 | 0.698 | 32.96 | 0.600 | 40.47 |
| Shared prefixes, K = 2 | 1.13e16 | 0.698 | 33.07 | 0.597 | 40.75 |
| Both | 0.77e16 | 0.693 | 32.62 | 0.590 | 40.56 |
| SFT control (= full update) | 1.27e16 | 0.697 | 32.68 | 0.593 | 39.43 |

Paired differences:

| Comparison | Dev COMET-22 | Held-out COMET-22 (seed 0) |
| --- | --- | --- |
| kappa = 0 − kappa = 64 | +0.012 [+0.009, +0.015] | +0.009 [+0.002, +0.016] |
| kappa = 64 − SFT control | −0.008 [−0.013, −0.003] | +0.008 [−0.002, +0.018] (n.s.) |
| Translation-only − full | +0.009 [+0.006, +0.012] | −0.001 (n.s.), chrF++ −0.62 |
| Shared K = 2 − full | +0.009 [+0.006, +0.012] | −0.004 (n.s.), chrF++ −0.34 |
| Both − full | +0.004 [+0.001, +0.007] | −0.010 [−0.019, −0.002] |

The interventions do what they are meant to do on compute: translation-only cuts the backward pass by 44%, shared prefixes halve generation. On quality they are neutral to slightly negative on held-out, after looking slightly positive on dev.

Where the RL compute goes (seed 0): at kappa = 0 the backward pass is 61% of the extra budget at 0.8B (69% at 2B), generation 21%, reward scoring 19%. A selective update at kappa = 0 could therefore save at most about 60%.

## Caveats

- **Reward-related metrics.** CometKiwi and MetricX are close to the MetricX-QE reward, so GRPO's large gains there (CometKiwi +0.07–0.09 on dev) overstate the improvement. COMET-22 and chrF++ (reference-based) are the fair metrics.
- **Seeds.** The held-out comparisons of the round-2 variants and of 2B use seed 0 only.
- **References.** Only en-is and en-et have held-out references; hy, be, kk are judged by CometKiwi and the gate alone.
- **Reasoning collapse.** The SFT targets contain no reasoning, so after SFT the model writes a draft translation in the think block. The kappa = 64 runs measure "draft, then translate", not reasoning.
- **Untuned.** Learning rates and the RL length (200 steps) were not tuned. The 0.8B SFT plateau runs stopped at the 7,500-step cap while still improving slightly (dev chrF++ 32.2); the 2B one stopped early at step 6,000.
- **Document-level metrics.** Whole-document MetricX saturates (scores of 20–25), and COMET-22 may truncate long documents; line-by-line evaluation avoids most of this.

## Open questions

1. **Reasoning at 2B.** GRPO kappa = 64 (full, translation-only, shared prefixes) from `plateau2b/sft`. About one day for seed 0.
2. **Cheaper RL without reasoning.** Stop RL early (dev chrF++ often peaks by step 50 of 200) and test token-subset updates at kappa = 0, where the backward pass is 61% of the cost. About half a day.
3. **A warm-up that teaches reasoning.** Sample reasoning from the model, keep traces whose translations score well, SFT on them, then GRPO with reasoning. 2–3 days including code; worth it only if (1) shows reasoning helping at 2B.

## Run notes

- **GPU numbering.** CUDA's default order puts an L40S at index 0; everything runs with `CUDA_DEVICE_ORDER=PCI_BUS_ID` so that GPU 0 is the A40.
- **2B memory.** The 2B SFT run ran out of memory at step 166 with `micro_batch: 2` (2026-11-26); it runs with `micro_batch: 1` and `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`. The failed attempt is in `runs/_failed/`.
- **Not implemented:** the cESA reward audit, LTB diagnostics, the large reference models, the response-masking variant of prefix reuse, and mid-run resume.
- **Data and runs** are on `/data/116-1/users/xuyao/mtrl/runs/` (not in the repo). Per-run logs: `train.log`, `eval_sent_dev.log`, `eval_heldout_lines.log`; chain log: `runs/logs/plateau_all.log`.
