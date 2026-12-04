# Overnight 2026-12-04: run log

Window: 01:17 – ~09:15 (server free for 8 h). Branch `work/2026-12-04` (main + #8 + Exp I v1 configs);
nothing merged into main. Server checkout `~/mtrl` on `work/2026-12-04`; the uncommitted #8 patch it
had is in `git stash` (same content as `feat/kl-sft-ref`).

Queue: `ops/2026-12-04/queue.sh`, tmux `v1`, log `runs/_ops/2026-12-04_v1/queue.log` (server),
synced to `ops/2026-12-04/queue.log`.

| # | Config | Run | Start | End | Note |
|---|---|---|---|---|---|
| 1 | `exp1_v1/dapo_from_sft` | `v1_dapo_from_sft` | 01:19 | 02:17 | stable (entropy 1.3–1.5); val best chrF++ 36.8 (s599), MetricX-ref 10.26 at s999 |
| 2 | `exp1_v1/grpo_from_sft_seed1` | `v1_grpo_from_sft_seed1` | 02:17 | 03:15 | stable (entropy 1.2–1.7); val best chrF++ 36.3 (s599), MetricX-ref 10.85 (s799) |
| 3 | `exp1_v1/grpo_from_sft_seed2` | `v1_grpo_from_sft_seed2` | 03:15 | 04:14 | stable (entropy 1.2–1.5); val best chrF++ 36.6 (s899), MetricX-ref 10.91 (s999) |
| 4 | `exp1_v1/grpo` | `v1_grpo` | 04:14 | 05:23 | stable (entropy 1.6), but flat: val chrF++ 31.3–32.1, best MetricX-ref 12.43 (s699) |
| 5 | `exp1_v1/dapo` | `v1_dapo` | 05:23 | 06:19 | stable (entropy 1.5–1.8), noisy val chrF++ 29.4–32.1, best MetricX-ref 12.34 (s899) |
| 6 | `exp2/ppo1` | `exp2_ppo1` | 06:19 | 07:06 | stable (entropy 1.4); 2.5 s/step vs 3.2; val best chrF++ 36.4 (s799), MetricX-ref 10.93 (s999) |
| 7 | val-best checkpoints on ntrex_dev | | 07:06 | 07:37 | `summary_0740.md` |
| 8 | `exp2/downsample4` (queue2, tmux `v2`, after `v1`; checkout fast-forwards to `feat/rollout-downsample`) | `exp2_downsample4` | 07:38 | 08:27 | stable; val best chrF++ 37.2 (s899); dev COMET-22 +0.16 [−0.55, +0.90] vs GRPO s0 at B_back 12.4 vs 24.2 PF |
| 9 | `exp2/ppo1_downsample4` (queue3, tmux `v3`, after `v2`) | `exp2_ppo1_downsample4` | 08:33 | 09:15 | stable; val best chrF++ 36.4 (s699); B 10.1 PF |

## Check-ins
- 01:22 run 1 `v1_dapo_from_sft` step 51, entropy 1.76, GPU 47 %, no errors.
- 01:25 Exp II candidate C (PODS down-sampling, `algorithm.update_rollouts`) implemented on `feat/rollout-downsample`; 125 tests pass on the server CPU (torch tests included). Queued as part 2.
- 01:37 run 1 step 299, entropy 1.40, val chrF++ 33.7 -> 35.3 (step 199). ~3.3 s/step.
- 01:52 run 1 step 589, entropy 1.29, val chrF++ 36.7 / MetricX 10.95 (step 299), flat since.
- 02:07 run 1 step 837, entropy 1.27, val best 36.8 / 10.66 (step 599); MetricX still falling (10.55 at 799).
- 02:22 run 1 done rc=0 (58 min). Run 2 (GRPO seed 1) step 94, entropy 1.68.
- 02:37 run 2 step 345, entropy 1.42, val chrF++ 34.1 -> 35.2 (step 299).
- 02:52 run 2 step 599, entropy 1.35, val chrF++ 35.8 / 11.07 (step 499).
- 03:07 run 2 step 859, entropy 1.29, val chrF++ 36.3 (step 599), MetricX 10.85 (step 799).
- 03:22 run 2 done rc=0 (58 min). Run 3 (GRPO seed 2) step 107, entropy 1.48.
- 03:37 run 3 step 353, entropy 1.26, val chrF++ 33.7 -> 36.1 (step 299).
- 03:52 run 3 step 607, entropy 1.15, val chrF++ 36.2 / 11.08 (step 599).
- 03:55 queued part 3 (Exp II A + C, ~35 min) to fill the slot after part 2 (~08:25). Server ref `feat/rollout-downsample` now = local `work/2026-12-04`.
- 04:07 run 3 step 884, entropy 1.17, val chrF++ 36.4 (step 699).
- 04:22 run 3 done rc=0 (59 min). Run 4 (GRPO from base, KL 0.04 to base) step 111, entropy 1.63, val chrF++ 31.3 (step 99).
- 04:37 run 4 step 342, entropy 1.70, val chrF++ 31.3 -> 32.1, MetricX 14.07 -> 12.88 (step 299).
- 04:52 run 4 step 574, entropy 1.66, val chrF++ around 31.4-32.1, MetricX 13.25 (step 499); no collapse at the v0 point (~500).
- 05:07 run 4 step 799, entropy 1.56, val MetricX 12.43 (step 699), chrF++ 31.8.
- 05:22 run 4 at step 999 (final validation running), entropy 1.60, val chrF++ 31.3-32.1 throughout; stable but flat.
- 05:37 run 4 done rc=0 (69 min). Run 5 (DAPO from base) step 232, entropy 1.82, val chrF++ 30.7 -> 32.1.
- 05:52 run 5 step 504, entropy 1.66, val chrF++ 29.9-32.1 (noisy), MetricX 13.58 (step 499).
- 06:07 run 5 step 795, entropy 1.53, val MetricX 12.64 (step 599); stable (v0 DAPO collapsed at ~800).
- 06:22 run 5 done rc=0 (56 min). Run 6 (Exp II A, ppo_epochs 1) step 59, entropy 1.75.
- 06:37 run 6 step 360, entropy 1.48, val chrF++ 33.9 -> 35.4 (step 299).
- 06:52 run 6 step 702, entropy 1.40, val chrF++ 36.2 / 10.98 (step 499).
- 07:07 run 6 done rc=0 (47 min). Evaluations started (DAPO from SFT: val-best s599).
- 07:22 evaluations 3/6 done (DAPO from SFT s599, GRPO seeds 1 s599 and 2 s899); GRPO from base s299 running. ~4.5 min each.
- 07:40 queue 1 ALL DONE 07:37; part 2 (candidate C) started 07:38 on 81c79ad, 4 of 8 rollouts updated, 1.87 s/step. Dev (COMET-22 vs SFT): GRPO from SFT seeds 0/1/2 +3.14 / +3.04 / +3.59; DAPO from SFT +3.35; ppo_epochs 1 +2.74 (−0.40 vs GRPO s0, n.s.); GRPO / DAPO from base −1.13 / −1.16 (below SFT). Table: `summary_0740.md`.
- 07:52 candidate C step 293, entropy 1.48, val chrF++ 34.2 -> 35.1 (step 199). ETA training 08:26, part 3 ~08:31-09:15.
- 08:07 candidate C step 608, entropy 1.30, val chrF++ 36.6 / 10.66 (step 599), on par with full G = 8.
- 08:22 candidate C step 912, entropy 1.55, val chrF++ 37.2 / 10.62 (step 899): best val of the night.
- 08:37 part 2 ALL DONE 08:32. Candidate C (s899) on dev: COMET-22 0.6987 (+3.30 vs SFT, +0.16 n.s. vs GRPO s0) with B_back 12.4 PF vs 24.2 (total B 17.2 vs 29.0 PF, −41 %). Candidate A: B_back 10.4 PF, −0.40 n.s. Part 3 (A + C) at step ~100.
- 08:52 A + C step 457, entropy 1.61, val chrF++ 35.8 (step 399). ETA training ~09:10, eval ~09:15.
- 09:20 part 3 ALL DONE 09:19. GPU idle, all tmux sessions ended. Cron check-ins stopped.

## Final summary

Everything ran without a failure (11 jobs, all rc=0), no run collapsed (entropy stayed 1.2–1.8 in all nine).
Dev table with paired bootstrap: `summary_final.md`. Compute from the train logs (B = B_test + B_back):

| Run | Start | COMET-22 | vs SFT | vs GRPO s0 | B (PF) | Train h |
|---|---|---|---|---|---|---|
| GRPO seed 0 (`rlfix_lr5e-6_v2_s799`) | SFT | 0.6971 | +3.14 [+2.30, +4.01] | – | 29.1 | 0.88 |
| GRPO seed 1 (s599) | SFT | 0.6962 | +3.04 [+2.23, +3.90] | −0.09 n.s. | 28.8 | 0.87 |
| GRPO seed 2 (s899) | SFT | 0.7016 | +3.59 [+2.81, +4.46] | +0.45 n.s. | 29.1 | 0.87 |
| DAPO (s599) | SFT | 0.6992 | +3.35 [+2.46, +4.25] | +0.21 n.s. | 28.7 | 0.85 |
| GRPO (s299) | base | 0.6545 | −1.13 [−2.26, +0.02] | −4.26 | 34.0 | 1.01 |
| DAPO (s199) | base | 0.6542 | −1.16 [−2.27, +0.04] | −4.29 | 28.9 | 0.84 |
| Exp II A: `ppo_epochs: 1` (s799) | SFT | 0.6931 | +2.74 [+2.03, +3.54] | −0.40 [−1.13, +0.28] | 15.2 | 0.65 |
| Exp II C: down-sample 8 → 4 (s899) | SFT | 0.6987 | +3.30 [+2.50, +4.21] | +0.16 [−0.55, +0.90] | 17.2 | 0.71 |
| Exp II A + C (s699) | SFT | 0.6945 | +2.88 [+2.18, +3.65] | −0.26 [−0.93, +0.43] | 10.1 | 0.57 |

1. **Exp I v1 (lr 5e-6) is stable everywhere**, including GRPO and DAPO from base, which collapsed at lr 2e-5.
2. **RL from SFT gains +3.3 COMET-22 over SFT, reproducibly**: GRPO seeds 0 / 1 / 2 give +3.14 / +3.04 / +3.59 (mean
   0.6983, seed sd 0.003); DAPO is the same (+3.35).
3. **RL from base stays below SFT** (−1.1, intervals just touching 0) but above the base model (+2.7 over 0.6275).
   Not an equal-compute comparison yet: RL from base is ~30 PF, the 1-epoch SFT more.
4. **Exp II: the update can be made much cheaper without a measurable loss.** Down-sampling to 4 of 8 rollouts costs
   41 % less B (B_back −49 %) at +0.16 n.s.; one PPO epoch −48 % at −0.40 n.s.; both together −65 % (10.1 vs
   29.1 PF, 0.57 vs 0.88 h) at −0.26 n.s. All single seed; the seed spread of the full run is about ±0.3 COMET-22,
   so "no difference" means no difference larger than ~0.7 was detected.

Next: seeds 1–2 for A + C and C (the efficiency claim needs them), quality-vs-cumulative-B curves for the
report, and Exp II candidate B (prompt prefix without gradient). Code and configs: branch `work/2026-12-04`
(and `feat/rollout-downsample`), nothing merged into main, nothing pushed to GitHub.

## Day run 2026-12-04: Exp II seeds

- 10:42 started `ops/2026-12-04/queue_seeds.sh` (tmux `seeds`, log `runs/_ops/2026-12-04_seeds/queue.log`) on 1d46984: `exp2_downsample4_seed{1,2}`, `exp2_ppo1_downsample4_seed{1,2}`, then dev evaluation. ETA ~14:05.
- 13:58 seeds queue ALL DONE (4 runs + 4 dev evaluations, all rc=0; log synced to `queue_seeds.log`). Val-best: C seed 1 s899, seed 2 s599; A + C seed 1 s399, seed 2 s999.

| Run | COMET-22 seeds 0 / 1 / 2 | 3-seed mean | vs SFT | vs GRPO 3 seeds | B (PF) | Train h |
|---|---|---|---|---|---|---|
| GRPO | 0.6971 / 0.6962 / 0.7016 | 0.6983 | +3.26 [+2.53, +4.04] | – | 29.0 | 0.87 |
| C | 0.6987 / 0.7073 / 0.7009 | 0.7023 | +3.65 [+2.99, +4.48] | +0.40 [−0.02, +0.84] | 17.0 | 0.69 |
| A + C | 0.6945 / 0.6825 / 0.6979 | 0.6917 | +2.59 [+1.96, +3.30] | −0.67 [−1.09, −0.22] | 10.1 | 0.58 |

Means: segment scores averaged over seeds, paired bootstrap against the GRPO seed average. C is the
efficiency result (−41 % B, no loss); A + C loses 0.67 significantly. Report updated
(`reports/project_report/`), committed with `docs/experiments_2026-12-04.md` on `exp/exp1-v1-exp2` (bebc81e,
pushed); issue #22 comment; report page on the blog at /mtrl/.
