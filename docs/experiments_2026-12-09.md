# Experiment log, 2026-12-09

Runs of 2026-12-08 22:20 to 2026-12-09, same server as on 2026-12-04 (RTX 4070 SUPER, 12 GB). Protocol
unchanged: checkpoints selected on `ntrex_val` (best val chrF++, 200 segments) and reported on `ntrex_dev`
(1000 segments, 200 per direction, greedy). Paired bootstrap, 1000 resamples, 95 % interval; Δ COMET-22
is ×100. 3-seed rows average each segment's score over the seeds before the bootstrap. Compute
$B = B_{\text{test}} + B_{\text{back}}$ in PFLOPs (PF), counted after 1-epoch SFT (step 11576). BLEU is
sacrebleu corpus BLEU from summed sufficient statistics (`scripts/summarize_evals.py`).

## Summary

| Question | Result (`ntrex_dev` unless stated) |
|---|---|
| Equal-compute RL vs continued SFT | GRPO +1.74 [+0.98, +2.57] over SFT continued to the same 29 PF; Single PPO Epoch + PODS 4/8 +1.40 [+0.51, +2.36] over SFT at 10 PF |
| Prompt-Once Stop-Gradient (`shared_prefix: true`) | +0.48 [+0.08, +0.91] over full GRPO, at 17.5 vs 29.0 PF (−40 % compute) |
| Quality vs cumulative compute | PODS 4/8 and Prompt-Once Stop-Gradient reach and exceed GRPO's quality with ~40 % less compute; continued SFT stays far below all RL curves |
| WMT26 held-out test set (990 documents) | Same ordering as `ntrex_dev`: PODS 4/8 > GRPO > SFT + 29 PF > SFT > base; GRPO +3.49 [+3.04, +3.99] over SFT, +2.60 [+2.03, +3.15] over equal-compute SFT |
| Reward ablation (seed 0) | Reference MetricX-24 reward matches QE reward on COMET-22; adding chrF++ raises chrF++ (+0.48) but not COMET-22 (−0.62, n.s.) and destabilizes late training |

## Equal-compute continued SFT baseline

SFT continued from step 11576 (`configs/train/baselines/sft_continued.yaml`, same data and lr, micro-batch 1 × 8
accumulation, run `v1_sft_cont`) to step 14499 (30.1 PF). Checkpoints evaluated every 500 steps, plus the ones
nearest +10.1 PF (Single PPO Epoch + PODS 4/8) and +29.0 PF (GRPO), plus val-best.

| System | Compute (PF) | COMET-22 | chrF++ | BLEU | Δ COMET-22 vs SFT s11576 |
|---|---|---|---|---|---|
| SFT s11576 (1 epoch) | 0 | 0.6658 | 32.41 | 8.99 | – |
| SFT continued s12599 (≈ 10.1 PF RL) | 10.5 | 0.6777 | 32.71 | 10.20 | +1.19 [+0.14, +2.23] |
| SFT continued s14199 (val-best) | 27.0 | 0.6817 | 33.89 | 10.23 | +1.59 [+0.54, +2.55] |
| SFT continued s14399 (≈ 29.0 PF GRPO) | 29.1 | 0.6809 | 34.07 | 10.21 | +1.51 [+0.48, +2.48] |
| GRPO, 3 seeds | 29.0 | 0.6983 | 34.94 | 11.01 | +3.26 [+2.46, +4.10] |

| Comparison at equal compute | Δ COMET-22 | Δ chrF++ | Δ BLEU |
|---|---|---|---|
| GRPO (3 seeds, 29.0 PF) − Continued SFT s14399 (29.1 PF) | **+1.74 [+0.98, +2.57]** | +0.87 [+0.39, +1.37] | +0.80 [+0.26, +1.43] |
| GRPO + PODS 4/8 (3 seeds, 17.0 PF) − Continued SFT s14399 (29.1 PF) | **+2.14 [+1.38, +2.94]** | +0.81 [+0.35, +1.31] | +0.87 [+0.27, +1.47] |
| GRPO + Single PPO Epoch + PODS 4/8 (3 seeds, 10.1 PF) − Continued SFT s12599 (10.5 PF) | **+1.40 [+0.51, +2.36]** | +1.72 [+1.15, +2.30] | +0.36 [−0.31, +0.97] |

Extra SFT helps (+1.5) but gives under half of what RL gives with the same compute. The SFT val chrF++
fluctuated between 33.3 and 35.6 with no clear upward trend.

## Prompt-Once Stop-Gradient (`algorithm.shared_prefix: true`)

All 8 rollouts of a group share the prompt, so the prompt is run once under `no_grad` and its cache (KV for the
6 attention layers, conv / recurrent state for the 18 GatedDeltaNet layers) is reused for the 8 completions
(`configs/train/efficiency/grpo_prompt_stopgrad.yaml`, `src/mtrl/train/rl.py`). The prompt receives no gradient.
Verification (`scripts/pilots/check_shared_prefix.py`): log-prob gap to the full forward 0.0056 in fp32 (bf16
noise level), gradient cosine 0.81–0.99 per layer, update pass 0.63 → 0.39 s.

| Run | val-best | COMET-22 | Δ vs GRPO (3 seeds) | Compute (PF) | Train h |
|---|---|---|---|---|---|
| Prompt-Once Stop-Gradient seed 0 (`exp2_shared_prefix`) | s999 | 0.7032 | +0.49 [−0.21, +1.16] | 17.5 | 0.74 |
| Prompt-Once Stop-Gradient seed 1 | s899 | 0.7049 | +0.66 [+0.10, +1.19] | 17.1 | 0.75 |
| Prompt-Once Stop-Gradient seed 2 | s699 | 0.7012 | +0.29 [−0.23, +0.83] | 17.9 | 0.77 |
| **Prompt-Once Stop-Gradient, 3 seeds** | | **0.7031** | **+0.48 [+0.08, +0.91]** | 17.5 | 0.75 |
| Full GRPO, 3 seeds | | 0.6983 | – | 29.0 | 0.87 |
| GRPO + PODS 4/8, 3 seeds | | 0.7023 | +0.40 [−0.05, +0.78] | 17.0 | 0.69 |

Prompt-Once Stop-Gradient vs SFT s11576: +3.73 [+2.95, +4.54]. chrF++ and BLEU do not differ from GRPO
(−0.09 [−0.33, +0.17], +0.13 [−0.17, +0.42]). Prompt-Once Stop-Gradient uses 40 % less compute (matching
PODS 4/8) and 14 % less wall time, with statistically significant quality gain over full GRPO. Prompt-Once
Stop-Gradient and PODS 4/8 are orthogonal changes; their combination (`configs/train/efficiency/grpo_prompt_stopgrad_pods4.yaml`)
is queued as the next main run.

![COMET-22 against cumulative compute](figures/compute_curve_2026-12-09.png)

`docs/figures/make_compute_curve_2026-12-09.py`. Curves: mean of 3 seeds at s199 … s999, band = min–max
over seeds; Prompt-Once Stop-Gradient: val-best checkpoint of each seed. All RL variants rise fastest in the
first 5–10 PF; full GRPO needs about twice PODS 4/8's compute to reach the same COMET-22.

## WMT26 held-out test set

Fixed list specified before testing (2026-12-08 22:30); each system tested once. All 198 documents × 5
directions; documents split into sentences with pysbd (every newline is a boundary, code and URLs kept whole),
translated per sentence (greedy, ≤ 8 × source tokens + 32 per sentence), joined back losslessly, scored per
document. `en-hy` / `en-kk` / `en-be` have no human reference: their reference is the organizers' PseudoRef,
so COMETKiwi22 / MetricX-QE should be inspected alongside reference-based metrics on those directions.

| System | COMET-22 | COMETKiwi22 | MetricX-ref ↓ | chrF++ | BLEU | Δ COMET-22 vs SFT |
|---|---|---|---|---|---|---|
| Qwen3.5-2B base | 0.5380 | 0.5058 | 21.97 | 33.27 | 12.66 | −3.77 [−4.52, −3.04] |
| SFT s11576 (1 epoch) | 0.5757 | 0.5512 | 20.61 | 36.10 | 13.63 | – |
| Continued SFT s14399 (+29 PF) | 0.5845 | 0.5587 | 20.43 | 37.08 | 13.91 | +0.89 [+0.28, +1.50] |
| GRPO, 3 seeds (29.0 PF) | 0.6105 | 0.5827 | 19.73 | 38.51 | 16.94 | +3.49 [+3.04, +3.99] |
| GRPO + PODS 4/8, 3 seeds (17.0 PF) | 0.6141 | 0.5854 | 19.61 | 38.64 | 17.34 | +3.85 [+3.41, +4.33] |

GRPO − Continued SFT s14399: +2.60 [+2.03, +3.15]; GRPO + PODS 4/8 − GRPO: +0.36 [+0.12, +0.59].

## Reward ablation (seed 0)

GRPO from SFT s11576, only the reward changed (`configs/train/ablations/grpo_reward_*.yaml`), seed 0,
val-best checkpoint, compared with MetricX-QE GRPO seed 0 (`gate × (1 − MetricX-24-QE / 25)`).
`MetricX-ref`: `gate × (1 − MetricX-24-ref / 25)`. `MetricX-ref + chrF++`:
`gate × (0.5 (1 − MetricX-24-ref / 25) + 0.5 chrF++ / 100)`.

| Reward | val-best | COMET-22 | chrF++ | BLEU | Δ COMET-22 | Δ chrF++ | Δ BLEU |
|---|---|---|---|---|---|---|---|
| MetricX-QE (GRPO seed 0) | s799 | 0.6971 | 34.89 | 10.69 | – | – | – |
| MetricX-ref | s999 | 0.6971 | 35.03 | 10.86 | −0.00 [−0.73, +0.69] | +0.14 [−0.27, +0.55] | +0.17 [−0.38, +0.70] |
| MetricX-ref + chrF++ | s399 | 0.6909 | 35.37 | 10.74 | −0.62 [−1.35, +0.11] | +0.48 [+0.10, +0.91] | +0.05 [−0.50, +0.61] |

- The reference-free QE reward matches the reference-based MetricX reward on COMET-22.
- Adding chrF++ raises chrF++ significantly but does not improve COMET-22 and became unstable after step ~850
  (entropy 1.3 → 2.1, truncated rollouts 3 % → 15 %, gate pass 0.96 → 0.84).

## Remaining items from 2026-12-09

- Evaluate Prompt-Once Stop-Gradient (3 seeds) and the Prompt-Once Stop-Gradient + PODS 4/8 combination (3 seeds)
  on the held-out WMT26 test set under standard greedy decoding.
- Note: the exploratory ParIce `en-is` SFT data-mixing runs (`parice_*`) and the 36-system WMT26 external
  participant leaderboard scoring were out of scope for the compute-efficiency RL thesis and have been removed
  from the main repository.
