# 2026-12-09 run log

Window: 2026-12-08 22:16 – 2026-12-09 15:00 (no new jobs after 15:00). Server `linux` (RTX 4070 SUPER 12 GB).
Queues on the server: `runs/_ops/2026-12-09/q*.sh`, logs `q*.log` next to them; copies here.

## Queue

| # | Job | Code (commit) | Start | End | Result / note |
|---|---|---|---|---|---|
| 1 | #23 SFT continued from s11576, +2900 steps (`exp1_v1/sft_cont.yaml`, run `v1_sft_cont`, tmux `q1`) | `exp/sft-equal-compute` 9862e9c (PR #31) | 22:18 | 22:20 | **OOM at step 11697** (micro-batch 2 × 4, a long batch next to the 3 GB MetricX service) |
| 1b | same, micro-batch 1 × 8 (same 8 examples per step, same order), resumed from s11599 | 2f426f0 (PR #31) | 22:23 | | 1.1 s/step |
| 2 | q2: ntrex_dev evals of `v1_sft_cont` (10.1 / 29.0 PF, val-best, every 500 steps) and RL curves s199–s999 of GRPO / C / A + C × 3 seeds (tmux `q2`, waits for q1) | main + `sft_cont.yaml` | | | first launch started evaluating s11599 after the q1 crash; killed and restarted 22:23 with per-step dedup of B; 22:28 relaunched with a WMT26 sentence-level smoke test first (`feat/wmt26-doc-split` f4d6c17, worktree `~/mtrl-dev`, base model, 4 docs per direction, output `runs/smoke_wmt26_sent`, pipeline check only) |

## Check-ins
- 22:24 q1 OOM (fixed above, logs of the first attempt kept as `q1_try1.log`, `q2_try1.log`). PR #30 (BLEU), #31 (#23 config) open.

## WMT26 system list (fixed 2026-12-08 22:30, before any WMT26 test output was looked at)

Protocol: `wmt26_test`, all 198 documents × 5 directions, sentence-level (`eval_adapter.py --doc-split`, PR #32),
greedy, `--max-new-tokens 2048`, joined back to documents and scored per document with `score.py`
(COMET-22 primary; chrF++, BLEU, MetricX-ref, COMETKiwi22; corpus chrF++ / BLEU over documents).
Checkpoints are the ones already chosen on `ntrex_val` (val chrF++); nothing is re-selected on WMT26.
Each system is tested once; the WMT26 numbers change no choice afterwards.

Our systems, in this order:
1. Qwen3.5-2B base (`--base`)
2. SFT s11576 (the RL start)
3. SFT at equal compute (`v1_sft_cont`, the checkpoint nearest to +29.0 PF)
4. GRPO from SFT, seeds 0 / 1 / 2, val-best (`rlfix_lr5e-6_v2` s799, `v1_grpo_from_sft_seed1` s599, `v1_grpo_from_sft_seed2` s899)
5. C (update 4 of 8), seeds 0 / 1 / 2, val-best (`exp2_downsample4` s899, `_seed1` s899, `_seed2` s599)
6. If time: A + C seeds 0 / 1 / 2 val-best (s699 / s399 / s999); candidate B (#22), 3 seeds, val-best, if it is run today

External: every WMT26 participant in `data/systems/` (commit 63aa5d24) on the directions it covers completely
(36 systems, PR #33). en-hy / en-kk / en-be: QE metrics only (PseudoRef is built from these systems).

The 4-document smoke test of the base model (`runs/smoke_wmt26_sent`) checks the pipeline only and is not a result.
- 22:35 q1 step 12027 (1.1 s/step), val chrF++ 33.3–33.8, no errors. PR #32 (WMT26 sentence-level), #33 (external systems) open; candidate B on `feat/shared-prefix` (12f8bdb), GPU check pending.
- 22:40 q1 step 12250, val chrF++ 33–34 (flat, as expected for SFT past 1 epoch). q2 rewritten (still waiting for q1): smoke test → Gemma 4 4B scoring → candidate B GPU check + B seed 0 → SFT evals → B seeds 1–2 + evals → RL curves. Merged: #30 BLEU, #31 SFT config, #34 summary script, #35 reward ablation. Open: #32, #33 (wait for the GPU checks). ParIce downloaded on the server (sha256 matches), `prepare_parice.py` running on CPU (`feat/parice-data` 0d2d838, worktree `~/mtrl-parice`, log `parice_prep.log`).
- 22:41 ok: q1 step 12271, val chrF++ 33.9 (s12199), GPU 9.4 GB, no errors; q2 waiting; ParIce prep running.
- 22:50 ok: q1 step 12625 (≈ +10.4 PF), no errors. ParIce: parice_strict built (1.77M read, 1.07M clean, 20k kept: EEA 15.0k, EMA 4.6k, Norden 0.2k, ESO 0.2k, StatIce 30).
- 23:00 ok: q1 step 12999, GPU 87 %, no errors. ParIce parice_strict / parice_huaq built; wmt_parice rebuilt with every wmt_train pair kept (3e99cf8; the first build sampled R and P together, so R was only ~18 % of what exists).
- 23:10 ok: q1 step 13399, no errors. wmt_parice rebuilt: wmt_train 30.8k (all) + ParIce 169.2k. PR #36 (ParIce data + configs) opened.
- 23:20 ok: q1 step 13769, no errors. #36 merged.
- 23:30 ok: q1 step 14121, no errors.
- 23:40 q1 at its last step 14499 (final validation), no errors; q2 starts next.
- 23:50 q1 done 23:40 rc=0. q2: WMT26 smoke test running since 23:41 (slow: 4 docs × 5 directions; checking for runaway generation up to 2048 tokens).
- 00:00 q2: WMT26 smoke test done 23:41–23:52 but 50 % of documents had a sentence truncated at 2048 tokens (base model loops; en-hy 4/4) — fixed on `feat/wmt26-doc-split` 17cefb2 (per-batch cap 8 × source tokens + 32), to rerun. Gemma 4 4B scored in 3.4 min (OK). **Candidate B GPU check failed** (max |Δ logp| split vs full 0.245 > 0.1, entropy 0.166): B seed 0 not started; diagnosing in fp32 on CPU. SFT evals running (steps 11999 12499 12599 12999 13499 13999 14199 14399 14499; 12599 ≈ +10.1 PF, 14399 ≈ +29.0 PF, 14199 val-best).
- 00:04 B diagnosis on GPU: split vs full forward fp32 max |Δ logp| 0.0056 (noise 0.0013), bf16 0.21 (noise of the full forward itself 0.12) → numeric, not a bug; the 0.1 bf16 threshold was too strict. Check reworked (452677e): passes; grad cosine 0.81–0.99 per layer; update pass 0.63 → 0.39 s. q2 killed between jobs and relaunched as q2b (tmux `q2b`): B seed 0 (`exp2_shared_prefix`) started 00:04, then smoke test v2, SFT evals, B seeds 1–2, B evals, RL curves.
- 00:11 q2b: B seed0 (exp2_shared_prefix) step 134, ent50 1.53, val s99 chrF++ 34.9 / MX-ref 12.00 (GRPO s99: 34.6/11.95); 2.80 s/step vs 3.48 GRPO; GPU 81%, 9.6 GB; no errors. Added runs/_ops/2026-12-09/status.py.
- 00:20 q2b: B seed0 step 299, ent50 1.49, val s199 35.0/11.63 (GRPO s199 35.2/11.31); 2.81 s/step; GPU 91%, 7.9 GB; no errors. PRs #32/#33/#37 CI green, waiting on smoke v2 / B.
- 00:30 q2b: B seed0 step 499, ent50 1.43, val s399 35.5/11.27 (GRPO s399 36.4/11.23); 2.68 s/step; GPU 89%, 7.9 GB; no errors.
- 00:40 q2b: B seed0 step 699, ent50 1.40, val s599 36.0/11.12 (GRPO s599 36.4/10.92); 2.69 s/step; GPU 87%, 7.9 GB; no errors.
- 00:50 q2b: B seed0 step 899, ent50 1.32, val s799 36.0/10.71 (GRPO s799 36.5/11.04); 2.83 s/step; GPU 90%, 8.0 GB; no errors.
- 01:00 q2b: B seed0 done 00:55 (rc=0, 51 min; val s999 36.9/10.71, best MX-ref 10.60 @ s899). Smoke WMT26 v2 OK: 20 docs, output/source chars 0.9–1.8, no doc ends at the 2048 cap (docs flagged `length` = some unit hit its 8×src+32 cap; base loops on hy/kk). Now SFT cont evals.
- 01:03 merged PR #32 (doc split), #33 (external systems), #37 (candidate B) after green CI; server ~/mtrl → main 12af5e0. q2b's remaining B seeds still run from ~/mtrl-b 452677e (same training code as #37).
- 01:03 queued q3 (tmux q3, waits for q2b ALL DONE; script ops/2026-12-09/q3.sh): WMT26 fixed list 1–5 → 36 participants scored → #28 reward ref/ref_chrf + val-best evals → #26 ParIce R/P_strict/P_huaq/RP_large + s2499 evals → WMT26 list item 6 (A+C ×3, B ×3 val-best).
- 01:10 q2b: SFT cont evals s12499, s12599 done, s12999 running; q3 waiting; GPU 92%, 7.3 GB; no errors.
- 01:20 q2b: SFT cont eval s13999 running (s12999, s13499 done); q3 waiting; GPU 93%, 7.3 GB; no errors.
- 01:30 q2b: SFT cont scoring s14199 (s13999 done), then s14399, s14499, B seed1; q3 waiting; no errors.
- 01:40 q2b: last SFT cont eval (s14499) scoring; B seed1 next; q3 waiting; no errors.
- 01:50 q2b: all SFT cont evals done; B seed1 step 185 (val s99 34.5/11.90, 2.78 s/step); GPU 78%, 7.7 GB; no errors.
  #23 (ntrex_dev, paired bootstrap, Δ COMET-22 ×100): SFT+29PF (s14399) +1.51 [+0.48,+2.48] vs SFT s11576; GRPO 3 seeds vs SFT+29PF +1.74 [+0.98,+2.57]; C vs SFT+29PF +2.14 [+1.38,+2.94]; A+C (~10 PF) vs SFT+10PF (s12599) +1.40 [+0.51,+2.36]. RL beats equal-compute SFT; extra SFT gives about half of RL's gain.
- 02:00 q2b: B seed1 step 389, ent50 1.44, val s299 35.7/11.21; 2.43 s/step; GPU 79%, 7.7 GB; no errors.
- 02:10 q2b: B seed1 step 578, ent50 1.37, val s499 35.6/10.98; 2.68 s/step; GPU 69%, 9.2 GB; no errors.
- 02:20 q2b: B seed1 step 768, ent50 1.46, val s699 36.0/10.96; 2.58 s/step; GPU 80%, 7.8 GB; no errors.
- 02:30 q2b: B seed1 step 968, ent50 1.29, val s899 36.8/10.69; GPU 78%, 7.7 GB; no errors.
- 02:40 q2b: B seed1 done 02:32 (rc=0, 52 min; best val chrF++ 36.8 @ s899); B seed2 step 140 (val s99 34.1/11.74); GPU 78%, 7.7 GB; no errors.
- 02:50 q2b: B seed2 step 315, ent50 1.48, val s299 35.9/11.56; GPU 79%, 7.7 GB; no errors.
- 03:00 q2b: B seed2 step 499, ent50 1.35, val s399 35.8/11.29; GPU 90%, 8.0 GB; no errors.
- 03:10 q2b: B seed2 step 702, ent50 1.40, val s699 36.8/10.98; GPU 78%, 8.0 GB; no errors.
- 03:20 q2b: B seed2 step 899, ent50 1.30, val s799 35.9/11.23; GPU 90%, 8.0 GB; no errors.
- 03:30 q2b: B seed2 done 03:25 (rc=0); B val-best evals started (seed0 s999 scoring); no errors.
- 03:40 q2b: B val-best evals done (s999 / seed1 s899 / seed2 s699); now RL curve evals (s199… of GRPO/C/A+C). No errors.
  #22 candidate B (ntrex_dev, 3 seeds, vs GRPO): COMET-22 0.7031 vs 0.6983, Δ +0.48 [+0.08,+0.91]; chrF++ -0.09 [-0.33,+0.17]; BLEU +0.13 [-0.17,+0.42]. Compute seed0: 17.5 PF vs 29.1 PF (GRPO seed0), wall 44 vs 53 min of step time. Same quality as GRPO at 60% of B.
- 03:50 q2b: RL curve evals, at v1_grpo_from_sft_seed1_s199 (scoring); no errors.
- 04:00 q2b: RL curve evals at exp2_downsample4_s199; no errors.
- 04:10 q2b: RL curve evals at exp2_downsample4_seed2_s199; GPU 93%, 7.3 GB; no errors.
- 04:20 q2b: RL curve evals at exp2_ppo1_downsample4_seed1 s199; GPU 92%, 7.3 GB; no errors.
- 04:30 q2b: s199 round done (9 runs, ~50 min); now s399 round (rlfix_lr5e-6_v2); GPU 92%; no errors.
- 04:40 q2b: s399 round at v1_grpo_from_sft_seed2; GPU 91%; no errors.
- 04:50 q2b: s399 round at exp2_downsample4_seed1; GPU 92%; no errors.
- 05:00 q2b: s399 round at exp2_ppo1_downsample4; GPU 92%; no errors.
- 05:10 q2b: s399 round done; s599 round at rlfix_lr5e-6_v2; GPU 90%; no errors.
- 05:20 q2b: s599 round at exp2_downsample4; GPU 92%; no errors.
- 05:30 q2b: s599 round at exp2_ppo1_downsample4; GPU 93%; no errors.
- 05:40 q2b: s599 round at exp2_ppo1_downsample4_seed2 (last of round); GPU 93%; no errors.
- 05:50 q2b: s799 round at v1_grpo_from_sft_seed2; GPU 91%; no errors.
- 06:00 q2b: s799 round at exp2_downsample4_seed1; GPU 91%; no errors.
- 06:10 q2b: s799 round at exp2_ppo1_downsample4; GPU 90%; no errors.
- 06:20 q2b: s799 round at exp2_ppo1_downsample4_seed2 (last); GPU 88%; no errors.
- 06:30 q2b: s999 round at v1_grpo_from_sft_seed1 (scoring); no errors.
- 06:40 q2b: s999 round at exp2_downsample4 (scoring); no errors.
- 06:50 q2b: s999 round at exp2_ppo1_downsample4; GPU 92%; no errors.
- 07:00 q2b ALL DONE 06:58 (no failures). q3 began 06:59 at 12af5e0: WMT26 base (exp1_base) generating; GPU 99%, 10.2 GB.
- 07:20 q3: WMT26 base still generating (since 06:59); GPU 96%, 10.3 GB; no errors. Drew docs/figures/compute_curve_2026-12-09.png (branch docs/experiments-2026-12-09).
- 07:30 q3: WMT26 base generation done 07:17 (18 min for 990 docs); scoring since 07:17; GPU 100%, 4.3 GB; no errors.
- 07:40 q3: WMT26 base scored 07:20 (3.5 min); ~22 min per system → list 1–5 done ~10:20; now SFT s11576 WMT26 generating; GPU 100%, 11.1 GB; no errors.
- 07:50 q3: WMT26 exp1_sft_s11576 generating; GPU 100%, 11.7 GB; no errors.
- 08:00 q3: WMT26 SFT s11576 done; v1_sft_cont_s14399 generating; GPU 97%; no errors.
- 08:10 q3: WMT26 v1_sft_cont_s14399 generating; GPU 95%; no errors.
- 08:20 q3: WMT26 SFT+29PF done; GRPO seed0 s799 generating; GPU 98%; no errors.
- 08:30 q3: WMT26 GRPO seed0 s799 generating; GPU 94%; no errors.
- 08:40 q3: WMT26 GRPO seed1 s599 generating; GPU 98%; no errors.
- 08:50 q3: WMT26 GRPO seed1 s599 generating; GPU 95%; no errors.
- 09:00 q3: WMT26 GRPO seed2 s899 generating; GPU 98%; no errors.
- 09:10 q3: WMT26 GRPO seed2 s899 generating; GPU 95%; no errors.
- 09:20 q3: WMT26 list items 1–4 done; C seed0 s899 generating; GPU 98%; no errors. WMT26 (990 docs, doc-level, Δ COMET-22 ×100 vs SFT): base -3.77, SFT+29PF +0.89 [+0.28,+1.50], GRPO 3 seeds +3.49 [+3.04,+3.99] — same ordering as ntrex_dev.
- 09:30 q3: WMT26 C seed0 s899 generating; GPU 94%; no errors.
- 09:40 q3: WMT26 C seed1 s899 generating; GPU 98%; no errors.
- 09:50 q3: WMT26 C seed1 s899 generating; GPU 95%; no errors.
- 10:00 q3: WMT26 C seed2 s599 generating (last of list 1–5); GPU 95%; no errors.
- 10:10 q3: WMT26 C seed2 s599 generating; GPU 94%; no errors.
- 10:20 q3: WMT26 list 1–5 done 10:08; scoring participants (1/36 done, ~3 min each); GPU 100%; no errors. WMT26: GRPO vs SFT+29PF +2.60 [+2.03,+3.15]; C vs GRPO +0.36 [+0.12,+0.59] COMET-22 ×100.
- 10:30 q3: participants scored 5/36; GPU 100%; no errors.
- 10:40 q3: participants scored 7/36; no errors.
- 10:50 q3: participants scored 10/36 (~4 min each, all done ~12:40); no errors.
- 11:00 q3: participants scored 15/36; no errors.
- 11:10 q3: participants scored 18/36; no errors.
- 11:20 q3: participants scored 21/36; no errors.
- 11:30 q3: participants scored 25/36; no errors.
- 11:40 q3: participants scored 28/36; no errors.
- 11:50 q3: participants scored 33/36; no errors.
- 12:00 q3: all 36 participants scored (11:45); #28 reward_ref training (step 82, 3.25 s/step, GPU 80%); no errors.
  WMT26 leaderboard (ops/2026-12-09/board.py; hy/kk/be ranked by COMETKiwi22, is/cs by COMET-22): C 3 seeds ranks hy 24/32, kk 27/33, be 30/35, is 28/34, cs 30/34; above Qwen 3.5 9B on hy, above Tiny Aya Global on is; below Gemma 4 4B everywhere.
- 11:52 correction: the check-in times above from "11:30" on were estimated and ran up to ~20 min ahead ("12:00" was ~11:48). From here times come from `date`. q3: reward_ref step 101 (started 11:45, 2.95 s/step, val s99 33.8/11.93); no errors.
- 12:00 q3: reward_ref step 240, ent50 1.49, val s199 35.7/11.25; GPU 96%, 7.8 GB; no errors.
- 12:10 q3: reward_ref step 410, ent50 1.32, val s399 36.3/11.18; GPU 63%, 8.0 GB; no errors.
- 12:20 q3: reward_ref step 599, ent50 1.30, val s499 36.0/11.37; GPU 90%; no errors.
- 12:30 q3: reward_ref step 764, ent50 1.25, val s699 35.9/11.36; GPU 79%; no errors.
- 12:40 q3: reward_ref step 923, ent50 1.32, val s899 36.4/10.97; GPU 79%; no errors.
- 12:50 q3: reward_ref done (val-best s999); ntrex_dev eval scoring; then reward_ref_chrf; no errors.
- 13:00 q3: reward_ref s999 ntrex_dev COMET-22 0.6971 = GRPO seed0 (QE reward) 0.6971, Δ -0.00 [-0.73,+0.69]; chrF++ +0.14 n.s. reward_ref_chrf step 160 (val s99 35.3/11.63); GPU 79%; no errors.
- 13:10 q3: reward_ref_chrf step 316, ent50 1.37, val s299 35.7/11.53; GPU 79%; no errors.
- 13:20 q3: reward_ref_chrf step 496, ent50 1.32, val s399 36.4/11.53; GPU 87%; no errors.
- 13:30 q3: reward_ref_chrf step 669, ent50 1.25, val s599 35.7/11.53; GPU 79%; no errors.
- 13:40 q3: reward_ref_chrf step 817, ent50 1.26, val s799 35.9/11.36; GPU 99%; no errors.
- 13:50 q3: reward_ref_chrf step 945 — late instability: from ~s850 entropy 1.3→2.1 (spikes to 4.7), truncated 3%→15%, gate pass 0.96→0.84, s/step 3→4.9. Not stopped (55 steps left); val-best by protocol is s399 (36.43) unless s999 beats it, so the selected checkpoint precedes the instability. Recorded as a #28 finding, not rerun (a fix would change a second variable).
- 14:00 q3: reward_ref_chrf done (val-best s399); #28 (seed 0, vs QE-reward GRPO seed0): ref Δ COMET-22 -0.00 [-0.73,+0.69], chrF++ +0.14 n.s.; ref_chrf COMET-22 -0.62 [-1.35,+0.11], chrF++ +0.48 [+0.10,+0.91]. ParIce R SFT started 13:59. No errors.
- 14:10 q3: parice_R step 775/2500 (~35 min per arm; 4 arms done ~16:20, then 6 WMT26 evals ~2.2 h → q3 ends ~18:30); val gate 0.82→0.90; GPU 61%, 10.1 GB; no errors.
- 14:20 q3: parice_R step 1581, val s1499 chrF++ 35.0 (en-is); GPU 82%; no errors.
- 14:30 q3: parice_R step 2411/2500, val s2249 chrF++ 35.0; no errors.
- 14:40 q3: parice_R done + evaluated (14:33); parice_P_strict training; GPU 89%; no errors.
- 14:46 stopped q3 on the user's request (tmux q3 killed; GPU idle). Not run: parice_P_strict (stopped at step 887/2500, partial run kept), parice_P_huaq, parice_RP_large, WMT26 list item 6 (A+C ×3, B ×3).
- 14:50–15:10 synced runs (except ckpt) and data from the server; checksum dry run shows 0 differences. Built the Chinese visual report (ops/2026-12-09/report/: make_data.py → data/*.csv → index.html), published as a private artifact: https://claude.ai/artifact/GTVB7jGpSECrxMNxyVSpJT. Merged PR #39 (WMT26 ranks among participants only). 10-minute check-in loop stopped.
