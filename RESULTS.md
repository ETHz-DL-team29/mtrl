# Results: RL post-training for low-resource MT (2026-12-07)

What was run, what it shows, and what is still open. All runs: en→{is, hy, be, kk, et} mixed, Qwen3.5-0.8B unless marked 2B, one A40 (48 GB). The full tables with every system and interval are in [`reports/plateau/tables.md`](reports/plateau/tables.md); regenerate them with

```bash
/data/116-1/users/xuyao/mtrl/envs/mtrl-score/bin/python scripts/analysis/plateau_results.py --out reports/plateau/tables.md
```

## Summary

1. **QE-reward RL beats SFT at equal compute, but only once SFT has plateaued.** GRPO without reasoning (kappa = 0), started from an SFT model trained to its plateau, beats spending the same FLOPs on more SFT. This holds at 0.8B and 2B, for every seed, from two separately trained SFT starting points, and on the held-out WMT26 documents (COMET-22 +0.035 at 0.8B, +0.050 at 2B, 3 seeds each). Started from a short SFT warm-up instead, SFT wins.
2. **Reasoning does not pay off at 0.8B.** GRPO without reasoning beats GRPO with a 64-token think block on COMET-22 (dev +0.012, held-out +0.009) and costs about 21% less. With reasoning, GRPO no longer beats its equal-budget SFT control on COMET-22.
3. **The efficiency interventions save compute without improving quality.** Translation-only updates (−29% RL compute) and shared prefixes (K = 2, −11%) match the full update on held-out COMET-22 within noise; combining both (−39%) loses 0.010. They apply only to the reasoning setting, which itself does not pay off at this size.
4. **Most of the RL gain comes in the first 25–50 steps, and RL from an early SFT model mainly suffers from reward hacking.** Keeping the best checkpoint by dev chrF++ (early stopping) costs only 12–25% of the RL budget. From SFT step 1,500 on, that early-stopped GRPO matches or beats SFT that spent the full budget, on held-out at 1,500 and 7,500 steps (section 4). Run to 200 steps from an early SFT model, GRPO keeps raising the reward while chrF++ and COMET-22 fall below the starting point.
5. **Best-of-N reranking with the same QE model is not a substitute** at the sampling temperature used for training (T = 1.0): best-of-16 from the SFT plateau stays far below greedy decoding (section 5). A fairer reranking baseline at lower temperature has not been run.
6. **Open:** reasoning at 2B was not tested, nor a warm-up that teaches the model to reason (see "Open questions").

The proposal's headline (reasoning + selective updates + prefix reuse) is therefore not supported at 0.8B. What the data support is: *switching from SFT to QE-reward RL once SFT gains have slowed is the compute-efficient choice, at both model sizes, and stopping RL early (25–50 steps) keeps most of the gain at a fraction of the cost.*

## Experiments

| Name | Configs / suite | What it tests |
| --- | --- | --- |
| Main suite | `configs/suites/main.yaml` | Experiments I–IV of the proposal, from a short SFT warm-up (300 steps) |
| Plateau | `configs/suites/plateau.yaml` | SFT to plateau (`p0_sft_plateau`, up to 7,500 steps, early stopping on dev chrF++), then GRPO kappa = 0 and an equal-budget SFT control, 3 seeds |
| Plateau round 2 | `configs/suites/plateau2.yaml` | From the same SFT plateau: GRPO kappa = 64 (full, translation-only, shared prefixes K = 2, both) and its SFT control, 3 seeds |
| Second start | `configs/suites/plateau_b.yaml` | A second SFT plateau (seed 1) with GRPO kappa = 0 and its control on top |
| 2B | `configs/suites/plateau_2b.yaml` | The plateau suite with Qwen3.5-2B |
| Switch point | `configs/suites/switch.yaml` | GRPO (keeping its best checkpoint) and an equal-budget SFT control from SFT snapshots at 500, 1,500 and 4,000 steps, plus GRPO from the 7,500-step plateau; seed 0 |
| Best-of-N | `scripts/evaluate.py --samples N` | Reranking N sampled translations with the reward, from the SFT plateau (N ≤ 16) and from GRPO (N ≤ 8) |

`scripts/plateau_all.sh` runs round 2, the second start and 2B; `scripts/switch_all.sh` runs the switch-point and best-of-N experiments and the remaining held-out evaluations. Both include all evaluations and are restartable.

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
| 0.8B, second SFT start, 1 seed | held-out | +0.025 [+0.014, +0.036] | +2.93 [+2.27, +3.63] |
| 2B, 3 seeds | held-out | +0.050 [+0.039, +0.061] | +3.34 [+2.68, +4.00] |

Held-out levels (COMET-22 / chrF++ on en-is + en-et):

| Model | Zero-shot | SFT plateau | SFT control (+ RL budget) | GRPO kappa = 0 |
| --- | --- | --- | --- | --- |
| 0.8B | 0.347 / 22.3 | 0.567 / 37.3 | 0.574 / 38.0 (3 seeds) | 0.609 / 41.2 (3 seeds) |
| 2B | 0.501 / 33.7 | 0.601 / 39.5 | 0.611 / 39.6 (3 seeds) | 0.661 / 43.0 (3 seeds) |

- The extra budget is small: about 1e16 FLOPs at 0.8B, 9% of what the SFT plateau cost (1.1e17).
- GRPO is also more reliable: held-out gate pass 98–100% against 86–96% for SFT (fewer off-target, copied or empty outputs). One SFT control seed (`sft_ctrl_s2`) ended below its own starting point.
- 0.8B with GRPO (0.609) beats 2B with SFT alone (0.601, or 0.611 with the extra budget) on held-out COMET-22.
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

## 4. When to switch, and early-stopped RL (0.8B, seed 0)

The SFT run was repeated with snapshots at 500, 1,500 and 4,000 steps (`switch/sft`; it reproduces `plateau/sft`: dev chrF++ 20.39 against 20.45 at step 500, identical FLOPs). From each snapshot, and from the 7,500-step plateau, GRPO ran 200 steps with a dev check every 25 steps and kept its best checkpoint by dev chrF++. The SFT control spent the full RL budget (about 1e16 FLOPs) from the same snapshot.

| SFT steps | Start dev COMET-22 | GRPO final − control, held-out COMET-22 | Best checkpoint (RL budget used) | Best − control, held-out COMET-22 | Best − control, held-out chrF++ |
| --- | --- | --- | --- | --- | --- |
| 500 | 0.489 | −0.059 [−0.072, −0.047] | step 25 (12%) | −0.020 [−0.033, −0.008] | +0.87 [+0.15, +1.64] |
| 1,500 | 0.577 | −0.026 [−0.044, −0.009] | step 50 (24%) | +0.034 [+0.019, +0.048] | +4.04 [+3.23, +4.85] |
| 4,000 | 0.638 | −0.009 (n.s.) | step 25 (12%) | −0.008 (n.s.) | +0.28 (n.s.) |
| 7,500 | 0.685 | +0.020 [+0.009, +0.030] | step 50 (25%) | +0.012 [+0.000, +0.023] | +2.57 [+1.91, +3.24] |

- **Full-length GRPO only wins from the plateau.** From earlier snapshots, 200 GRPO steps end below SFT; from 500 and 1,500 SFT steps they even end below their own starting point on dev. The reward keeps rising while chrF++ falls (from step 500: dev chrF++ 20.4 → 22.9 at step 25 → 19.4 at step 200, reward 0.24 → 0.40). That is reward hacking against MetricX-QE, and it explains most of the main-suite loss in section 1.
- **Early stopping moves the switch point earlier and cuts the cost.** The best checkpoint always came at step 25 or 50, so it used 12–25% of the RL budget. From 1,500 SFT steps on it matches or beats SFT that spent the full budget: clearly at 1,500 and 7,500 steps, a tie at 4,000. At 500 steps SFT still wins on COMET-22.
- **The 4,000-step point is a tie on every comparison;** with one seed per point, the curve is noisy and a single point should not be over-read.
- **Selection bias:** the best checkpoint is chosen on 200 dev segments per direction, which are part of the 1,500-segment dev set. Dev comparisons of `best` therefore favour GRPO; the held-out columns are unaffected.

## 5. Best-of-N reranking (0.8B dev)

N translations sampled at T = 1.0 (the training temperature), the one with the highest reward kept. Full table: [`reports/plateau/best_of_n.md`](reports/plateau/best_of_n.md).

| System | COMET-22 | chrF++ | FLOPs per segment |
| --- | --- | --- | --- |
| SFT plateau, greedy | 0.685 | 32.22 | 1.7e11 |
| SFT plateau, one sample | 0.482 | 21.77 | 1.7e11 |
| SFT plateau, best of 16 | 0.593 | 26.99 | 5.0e12 |
| GRPO, greedy | 0.698 | 33.10 | 1.8e11 |
| GRPO, best of 8 | 0.681 | 31.33 | 2.6e12 |

- At T = 1.0, sampling from the SFT model is much worse than greedy decoding (COMET-22 0.48 against 0.69), and reranking 16 samples does not close the gap. GRPO's samples are far better (0.61 for one sample), so RL has sharpened the output distribution, but greedy decoding still beats best-of-8.
- The comparison is unfavourable to reranking: best-of-N is normally run at a lower temperature, or with the greedy output among the candidates. A reranking baseline at T ≈ 0.5 is the fair version and has not been run.
- Compute: best-of-8 costs about 2.3e12 FLOPs per segment more than greedy, so the one-off GRPO budget (1e16) equals about 4,300 reranked segments.

## Caveats

- **Reward-related metrics.** CometKiwi and MetricX are close to the MetricX-QE reward, so GRPO's large gains there (CometKiwi +0.07–0.09 on dev) overstate the improvement. COMET-22 and chrF++ (reference-based) are the fair metrics.
- **Seeds.** The held-out comparisons of the round-2 variants and the switch-point runs use seed 0 only.
- **References.** Only en-is and en-et have held-out references; hy, be, kk are judged by CometKiwi and the gate alone.
- **Reasoning collapse.** The SFT targets contain no reasoning, so after SFT the model writes a draft translation in the think block. The kappa = 64 runs measure "draft, then translate", not reasoning.
- **Untuned.** Learning rates and the RL length (200 steps) were not tuned. The 0.8B SFT plateau runs stopped at the 7,500-step cap while still improving slightly (dev chrF++ 32.2); the 2B one stopped early at step 6,000.
- **Document-level metrics.** Whole-document MetricX saturates (scores of 20–25), and COMET-22 may truncate long documents; line-by-line evaluation avoids most of this.

## Open questions

1. **Reasoning at 2B.** GRPO kappa = 64 (full, translation-only, shared prefixes) from `plateau2b/sft`. About one day for seed 0.
2. **A fair reranking baseline.** Best-of-N at T ≈ 0.5 with the greedy output among the candidates, from the SFT plateau; compare with early-stopped GRPO at equal compute. About two hours.
3. **Early stopping on held-out, with seeds.** The switch-point runs use one seed; 2 more seeds at 1,500 and 7,500 SFT steps would settle the early-stopping result. About 6 hours. Token-subset updates at kappa = 0 (backward pass = 61% of the cost) are a smaller follow-up.
4. **A warm-up that teaches reasoning.** Sample reasoning from the model, keep traces whose translations score well, SFT on them, then GRPO with reasoning. 2–3 days including code; worth it only if (1) shows reasoning helping at 2B.

## Run notes

- **GPU numbering.** CUDA's default order puts an L40S at index 0; everything runs with `CUDA_DEVICE_ORDER=PCI_BUS_ID` so that GPU 0 is the A40.
- **2B memory.** The 2B SFT run ran out of memory at step 166 with `micro_batch: 2` (2026-11-26); it runs with `micro_batch: 1` and `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`. The failed attempt is in `runs/_failed/`.
- **Not implemented:** the cESA reward audit, LTB diagnostics, the large reference models, the response-masking variant of prefix reuse, and mid-run resume.
- **Data and runs** are on `/data/116-1/users/xuyao/mtrl/runs/` (not in the repo). Per-run logs: `train.log`, `eval_sent_dev.log`, `eval_heldout_lines.log`; chain log: `runs/logs/plateau_all.log`.
