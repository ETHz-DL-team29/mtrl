# Experiment log, 2026-12-04

Stabilized SFT / RL baselines (lr 5e-6) and update-compute reduction methods (Single PPO Epoch,
PODS 4/8 rollout down-sampling, and their combination), run 2026-12-04. Environment: one server
with Ubuntu 26.04 LTS, AMD Ryzen 7 9700X (8 cores / 16 threads), NVIDIA GeForce RTX 4070 SUPER
(12 GB), 32 GB RAM.
Evaluation as on 2026-12-03: checkpoint selected on `ntrex_val` (best val chrF++, 200 segments), reported
on `ntrex_dev` (1000 segments, 200 per direction, greedy). Paired bootstrap: 1000 resamples, 95 % interval.
Compute: $B = B_{test} + B_{back}$ from the train logs, in PFLOPs (PF).

Configs: `configs/train/baselines/`, `configs/train/efficiency/`. Down-sampling code: `algorithm.update_rollouts`
(`src/mtrl/train/rl.py`), PODS max-variance subset.

## Summary

| Run | Start | COMET-22 | vs SFT | vs GRPO | B (PF) | Train h |
|---|---|---|---|---|---|---|
| GRPO seed 0 (`rlfix_lr5e-6_v2`, s799) | SFT | 0.6971 | +3.14 [+2.30, +4.01] | – | 29.1 | 0.88 |
| GRPO seed 1 (s599) | SFT | 0.6962 | +3.04 [+2.23, +3.90] | – | 28.8 | 0.87 |
| GRPO seed 2 (s899) | SFT | 0.7016 | +3.59 [+2.81, +4.46] | – | 29.1 | 0.87 |
| **GRPO, 3-seed mean** | SFT | **0.6983** | **+3.26 [+2.53, +4.04]** | – | 29.0 | 0.87 |
| DAPO (s599) | SFT | 0.6992 | +3.35 [+2.46, +4.25] | +0.21 n.s. (vs s0) | 28.7 | 0.85 |
| GRPO (s299) | base | 0.6545 | −1.13 [−2.26, +0.02] | – | 34.0 | 1.01 |
| DAPO (s199) | base | 0.6542 | −1.16 [−2.27, +0.04] | – | 28.9 | 0.84 |
| GRPO + Single PPO Epoch (`ppo_epochs: 1`), seed 0 (s799) | SFT | 0.6931 | +2.74 [+2.03, +3.54] | −0.40 [−1.13, +0.28] (vs s0) | 15.2 | 0.65 |
| GRPO + PODS 4/8 (update 4 of 8 rollouts), seed 0 / 1 / 2 (s899 / s899 / s599) | SFT | 0.6987 / 0.7073 / 0.7009 | +3.30 / +4.15 / +3.51 | | 17.2 / 16.8 / 17.1 | 0.71 / 0.66 / 0.69 |
| **GRPO + PODS 4/8, 3-seed mean** | SFT | **0.7023** | **+3.65 [+2.99, +4.48]** | **+0.40 [−0.02, +0.84]** | 17.0 | 0.69 |
| GRPO + Single PPO Epoch + PODS 4/8, seed 0 / 1 / 2 (s699 / s399 / s999) | SFT | 0.6945 / 0.6825 / 0.6979 | +2.88 / +1.67 / +3.22 | | 10.1 | 0.57 / 0.59 / 0.57 |
| **GRPO + Single PPO Epoch + PODS 4/8, 3-seed mean** | SFT | **0.6917** | **+2.59 [+1.96, +3.30]** | **−0.67 [−1.09, −0.22]** | 10.1 | 0.58 |

3-seed means: each segment's score is averaged over the seeds, then the paired bootstrap runs against the
GRPO 3-seed average (or the SFT start).

## Findings

1. **lr 5e-6 is stable everywhere.** All nine runs kept entropy in 1.2–1.8, including GRPO and DAPO from
   base, which collapsed at lr 2e-5.
2. **RL from SFT gains +3.3 COMET-22 over SFT, reproducibly** (GRPO seed sd 0.003; DAPO the same).
3. **RL from base stays below SFT** (−1.1), though above the base model (+2.7). Not yet an equal-compute
   comparison (completed on 2026-12-09).
4. **PODS 4/8 rollout down-sampling is a strong efficiency result.** Over 3 seeds it is +0.40 [−0.02, +0.84]
   over full GRPO at 41 % less RL compute (17.0 vs 29.0 PF) and 21 % less wall time. Gain per PF:
   $\eta$ = 0.21 vs 0.11.
5. **Single PPO Epoch + PODS 4/8 saves 65 % compute (33 % wall time) but loses 0.67 COMET-22, significantly**,
   and varies more across seeds (+1.67 to +3.22 over SFT). Seed 1's val-best checkpoint is an early one (s399);
   with one PPO epoch each batch is used once and the result depends more on the seed and the checkpoint choice.
6. Single PPO Epoch alone is single seed (−0.40 n.s.); no conclusion.

Decision: PODS 4/8 (`algorithm.update_rollouts: 4`) is the default down-sampling setting. Single PPO Epoch + PODS 4/8
only when compute is very tight, at about −0.7 COMET-22.

## Next

- Equal-compute continued SFT baseline.
- Quality against cumulative compute: dev evaluation of intermediate checkpoints.
- Prompt-Once Stop-Gradient (encode the shared prompt once per group without gradient).
- Checkpoint selection on a larger or less noisy validation signal.
