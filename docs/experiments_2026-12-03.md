# Experiment log, 2026-12-03

Everything run overnight 2026-12-02 → 03 and on 2026-12-03 (LinuxServer, RTX 4070 SUPER 12 GB,
main at 856b509 plus PR #21 for the KL run). Evaluation as on 2026-12-02: `ntrex_dev`, the first
200 per direction of en-hy / en-kk / en-be / en-is / en-cs (1000 segments), greedy, scored with
`scripts/score.py`. Checkpoints are now selected on `ntrex_val` (best val chrF++, 200 segments)
and reported on `ntrex_dev`, except where marked †. Paired bootstrap: 1000 resamples of the
1000 segment differences, 95 % interval.

## Summary

| # | Experiment | Result | Decision |
|---|---|---|---|
| 1 | Speed (PR #20) | RL step 6.9 → 3.2 s, SFT step 1.13 → 0.63 s, same losses | all runs below use it |
| 2 | SFT lr sweep, 1000 steps | 1e-4 best; 3e-4 and 1e-3 worse from the start, 1e-3 diverges | keep 1e-4 |
| 3 | SFT to 1 epoch (step 11576, 3.6 h) | COMET-22 0.6367 → 0.6658, chrF++ 30.3 → 32.4 | SFT s11576 is the RL start |
| 4 | GRPO from SFT, v0 settings (lr 2e-5) | +2.0 COMET-22 at s399†, then entropy 1.5 → 5 and collapse | v0 RL lr is too high |
| 5 | GRPO from SFT, lr 2e-5 + k3 KL 0.04 to SFT (#8, PR #21) | collapses at ~300 steps, KL rises to 0.86 | KL 0.04 does not fix it |
| 6 | GRPO from SFT, lr 5e-6 | stable for 1000 steps; **+3.14 COMET-22** over SFT | the v1 RL setting |
| 7 | #12 v1 on lr 5e-6 (B = 4, `zero_var_eps` 0.02, T = 1.0) | same as #6 (−0.04 COMET-22, n.s.) at 2.25× the prompts | not used for now |

![GRPO from SFT: validation and entropy](figures/rlfix_2026-12-03.png)

All systems on the same 1000 segments:

| System | COMET-22 | COMETKiwi22 | MetricX-ref ↓ | chrF++ | Gate |
|---|---|---|---|---|---|
| Qwen3.5-2B base (`exp1_base`) | 0.6275 | 0.6183 | 14.31 | 28.79 | 0.896 |
| SFT step 2499 (`exp1_sft`) | 0.6367 | 0.6301 | 13.86 | 30.30 | 0.897 |
| SFT step 11576, 1 epoch (`exp1_sft_s11576`) | 0.6658 | 0.6477 | 12.83 | 32.41 | 0.925 |
| GRPO from base, s599† (`exp1_grpo_s599`) | 0.6575 | 0.6482 | 13.33 | 28.79 | 0.969 |
| GRPO from base, s1890 (`exp1_grpo_s1890`) | 0.6320 | 0.6325 | 13.78 | 28.82 | 0.958 |
| GRPO from SFT, lr 2e-5, s199† | 0.6824 | 0.6793 | 11.84 | 34.43 | 0.976 |
| GRPO from SFT, lr 2e-5, s399† | 0.6856 | 0.6815 | 11.83 | 33.79 | 0.979 |
| GRPO from SFT, lr 2e-5, s701 (last) | 0.6204 | 0.6282 | 13.60 | 30.39 | 0.897 |
| GRPO from SFT, lr 2e-5 + KL to SFT, s99 (`rlfix_kl0.04_s99`) | 0.6933 | 0.6809 | 11.70 | 34.49 | 0.964 |
| **GRPO from SFT, lr 5e-6, s799** (`rlfix_lr5e-6_v2_s799`) | **0.6971** | 0.6894 | **11.42** | 34.89 | 0.978 |
| GRPO from SFT, lr 5e-6, B = 4, s449 (`rlfix_v1_lr5e-6_b4_s449`) | 0.6967 | **0.6903** | 11.45 | **35.03** | **0.984** |
| Index-Translate-2B (reference point) | 0.8359 | 0.8104 | 5.87 | 42.09 | 0.994 |
| NLLB-200 1.3B (reference point) | 0.8590 | 0.8273 | 4.69 | 47.20 | 0.987 |

† checkpoint chosen on `ntrex_dev` itself (overnight script), so optimistic.

## 1. Speed (PR #20)

Stopping `generate()` on `<|im_end|>` and one `generate` per RL step (all prompts of the step
batched): RL steps 0–99 of the same config (`exp1_grpo_from_sft` vs `verify_rl_speed`) take
6.9 → 3.2 s (generation 5.0 → 1.7 s), validation 75 → 41 s, with the same reward, entropy and
rollout length. SFT at batch 2 × 4 instead of 1 × 8 (same examples per step): 1.13 → 0.63 s per
step, target tokens equal at 300 / 300 steps, per-step loss difference −0.04 on average
(padding changes the bf16 rounding). `causal-conv1d` is installed in the `mtrl` env.

## 2. SFT learning rate

![Overnight runs](figures/overnight_2026-12-03.png)

1000 steps each, constant lr, val on 200 segments: lr 1e-4 reaches 30.3 chrF++ at step 999;
3e-4 peaks at 28.6 (step 299) and ends at 25.6; 1e-3 is at 20.3 after 100 steps and ends at
14.6 (MetricX-ref 23.3). The 2026-12-02 concern (every update clipped at lr 1e-4) does not mean
the lr is too low.

## 3. SFT to one epoch

`exp1_sft` resumed from step 2499 to 12500 steps (100k pairs); `max_hours` 3.6 stopped it at
step 11576. Val chrF++ still rises slowly (34.4 at step 11499, best 35.2 at 10499). On
`ntrex_dev`: COMET-22 0.6367 → 0.6658, chrF++ 30.30 → 32.41, gate 0.897 → 0.925.

## 4. GRPO with the v0 settings

**From base, continued to step 1890** (`exp1_grpo`, lr 2e-5, KL 0.04 to base): val chrF++ stays
between 27 and 31; s1890 on dev is 0.6320 COMET-22, below s599 (0.6575†). Entropy rises from 1.6
to 3–6 after step ~500 and stays there.

**From SFT s11576** (`exp1_grpo_from_sft`, lr 2e-5, no KL; the config check forbade KL with an
init adapter): s199 and s399 are the best results of the night (0.6824 / 0.6856 COMET-22†), but
entropy rises from 1.5 to 5 after step ~400, val chrF++ drops 35.9 → 30.7, and s701 is below the
SFT start (0.6204). DAPO from base collapses the same way (entropy about 9 at step ~800).

## 5. KL to the SFT adapter (#8)

PR #21 loads a frozen copy of the init adapter as the KL reference. GPU check
(`scripts/pilots/check_kl_ref_adapter.py`): same log-probs as the policy before training, unchanged
after an update, no gradient, checkpoints hold only the trained adapter.

`rlfix_kl0.04`: lr 2e-5, k3 KL 0.04 to SFT, 1000 steps (1.4 h). Entropy leaves 1.5 at step ~300
(earlier than without KL), mean KL per 100 steps 0.04 → 0.18 → 0.57 → 0.86, val chrF++ 35.9 →
28.3. The val-best checkpoint is s99 (0.6933 COMET-22).

The KL at step 0 is 0.77 and falls to 0.003 by step 3. This is not a reference mismatch: the run
without KL moves as much in its first two steps (clip fraction 0.21 vs 0.02 from base, where LoRA
B starts at 0). A fresh Adam takes sign-sized steps on every parameter of an already trained
adapter; an lr warmup for RL from an adapter would avoid it.

## 6. GRPO from SFT at lr 5e-6

`rlfix_lr5e-6_v2`: as `exp1_grpo_from_sft`, lr 5e-6, 1000 steps (0.88 h + 0.10 h val,
29 PFLOPs). Entropy 1.7 → 1.3 and flat; val chrF++ 34.6 → 36.5 (step 799), MetricX-ref 11.95 →
10.70. Val-best s799 on dev:

| vs | COMET-22 | chrF++ |
|---|---|---|
| SFT s11576 | +3.14 [+2.21, +4.05] | +2.48 [+1.93, +3.03] |
| lr 2e-5 s399† | +1.15 [+0.29, +2.03] | +1.10 [+0.57, +1.64] |
| lr 2e-5 + KL s99 | +0.38 [−0.33, +1.10] | +0.40 [−0.06, +0.92] |

## 7. #12 v1 settings on lr 5e-6

`rlfix_v1_lr5e-6_b4`: B = 4 prompts per step, `zero_var_eps` 0.02, rollout temperature 1.0,
500 steps = 2000 prompts (1.33 h, 57 PFLOPs). Stable (entropy 2.1 → 1.2). Val-best s449 (1800
prompts) against lr 5e-6 s799 (800 prompts): COMET-22 −0.04 [−0.74, +0.62], chrF++ +0.14
[−0.27, +0.54]. Same quality at 2.25× the prompts and 2× the FLOPs, so B = 1 stays for now; the
lower variance may matter for longer runs.

## Next

1. Stabilized SFT / RL baselines (`configs/train/baselines/`): GRPO and DAPO at lr 5e-6 from SFT and from base, and
   seeds 1 and 2 for GRPO from SFT. ≈ 1 h per run.
2. A replacement for #6 / #7 (cheaper RL updates with thinking off), as a new issue.
3. #9: WMT26 test evaluation and the cESA audit, before the first report.

## Files

| What | Where |
|---|---|
| Configs and queue | server `runs/_ops/2026-12-03/` (overnight), `runs/_ops/2026-12-04/` (speed checks), `runs/_ops/2026-12-03_rlfix/` (sections 5–7) |
| Runs | `runs/{exp1_sft, exp1_sft_lr3e-4, exp1_sft_lr1e-3, exp1_grpo, exp1_dapo, exp1_grpo_from_sft, rlfix_kl0.04, rlfix_lr5e-6_v2, rlfix_v1_lr5e-6_b4}/` |
| Dev evaluations | `runs/{exp1_sft_s11576, exp1_grpo_s1890, exp1_grpo_from_sft_s{199,399,701}, rlfix_kl0.04_s99, rlfix_lr5e-6_v2_s799, rlfix_v1_lr5e-6_b4_s449}/eval/` |
| Figures | `docs/figures/overnight_2026-12-03.png`, `docs/figures/rlfix_2026-12-03.png` (`make_rlfix_2026-12-03.py`) |
