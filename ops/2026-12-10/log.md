# Ops log 2026-12-10 (03:10 → 11:00, unattended)

Rules as on 12-09: branch → tests → self-review → PR → CI → squash merge; no pushes to main; do not touch
`huaq`, `xu`, `results/ym`; ask before deleting data/checkpoints/branches or force-pushing.
New from the 12-09/10 discussion: single seed per arm (no extra seeds); method names spelled out, no code names.

## Plan (priority order, GPU serial)

1. Gate validation.
   - Probe set (no training): for ntrex_dev sources, synthetic outputs of known type — reference (should pass),
     copy of the English source, reference of another target language of the same source (NTREX is
     multi-parallel: wrong language with correct meaning), first half of the reference (truncation),
     reference repeated twice (run-on), empty. Score with the gate and all metrics → per-rule recall,
     false rejection on references, and whether MetricX-QE alone would catch each type.
   - GRPO without gate (reward = 1 − MetricX-QE/25 for every parsed output; gate still logged), seed 0,
     same config as the QE-reward GRPO seed 0 → gate-failure rate over training and ntrex_dev quality.
2. Thinking after SFT. Checked: the thinking-off prompt is the thinking-on prompt plus an empty
   `\n</think>\n\n`, already excluded from the loss, so #25's "mask the think span" is what the existing SFT
   already does. Test the real hypothesis instead: SFT targets with the model's own reasoning before the
   translation (reasoning masked out of the loss) vs plain SFT on the same examples and steps; evaluate with
   thinking on (parse failures, COMET-22) and off.
3. Prompt sharing with gradient (lossless) vs prompt computed once without gradient: implement the lossless
   version, check gradient equality against the standard update, one GRPO run (seed 0).
4. Strong base check and reward-model cost share (from logs), if time remains.

## Check-ins
- 03:17 q1 (gate probe set: 6 synthetic output types × 1000 ntrex_dev segments, scoring) running. PR #41 (reward.gate off) and #42 (SFT with the model's own reasoning, #25) merged. q2 queued: GRPO without gate (seed 0) → #25 reasoning generation (5 × 1000 wmt_train, base model, 128-token budget), SFT with reasoning vs plain SFT (1000 steps each), evals thinking on/off. q3 queued: gradient decomposition at SFT start and GRPO s799 (40 groups each), Tower-Plus-2B on ntrex_dev (downloaded). Plan change: no lossless-sharing training run — it equals the standard GRPO update by construction, so the gradient question is answered by the decomposition, and its cost is computable.
- 03:18 PAUSED on the user's request (GPU making abnormal noise): killed q1/q2/q3 and all GPU jobs, stopped the check-in loop. GPU idle afterwards (0 %, 219 MiB, 45 °C, fan 37 %). Done before the stop: gate probe scores for ref, copy, otherlang, trunc, double; not done: mixed. q2 (GRPO without gate, #25) and q3 (gradient decomposition, Tower-Plus-2B) never started. Nothing deleted.
- 03:2x–03:45 cause of the noise (user's check): coil whine from scoring, GPU switching ~every 0.5 s between ~13 % and 99 % because score.py called each scorer per 50 segments and per direction (each COMET predict() rebuilds its trainer). Fixed in PR #43 (scoring.chunk_size, comet_batch_size 64) and #44 (one call per metric across directions; cost still per direction). Server check on the gate probe set: one continuous busy span per metric (2.4/5.0/5.6/8.0 s), gaps only for model loading; chrF++/COMET-22/COMETKiwi22 identical, MetricX mean per-segment difference 0.016 (bf16 batching), corpus means unchanged. Gate probe "mixed" scored. Note: RL training itself still alternates generation (low load) and update (high load) every ~3 s; only a power limit would change that.
- 03:47 resumed: q2 (GRPO without gate running, then #25) and q3 (gradient decomposition, Tower-Plus-2B) at e2d5443. Check-in loop restarted.
- Gate probe result (ntrex_dev, 1000 per type; QE reward = 1 − MetricX-QE/25; correct reference gets 0.885):
  reference: gate rejects 0.6 % (false rejections); copy of the source: gate 100 %, QE 0.009; right meaning in another target
  language: gate 100 %, QE 0.889 (≥ the correct reference for 52.5 % of segments); first half only: gate 84 %, QE 0.396;
  reference repeated twice: gate 83 %, QE 0.927 (higher than the correct reference, ≥ it for 73.2 %); half translation + half
  English: gate 42 %, QE 0.362. → MetricX-QE is blind to wrong language and rewards repetition; the gate covers both. Copy,
  truncation and mixed English are already penalised by QE. Pooled (5 bad types vs references): precision 99.9 %, recall 81.9 %, F1 0.90.
- 03:59 q2: GRPO without gate step 216, last-50 gate pass 0.963 (would-be rejections: length 8, wrong_lang 5, copy 1, script 1 of 400), entropy 1.56, val chrF++ s199 35.87; GPU 65 %, 58 °C; no errors.
- 04:09 q2: GRPO without gate step 395, last-50 gate pass 0.943 (length 17, wrong_lang 6 of 400), entropy 1.38, val chrF++ s299 36.13; GPU 84 %, 58 °C; no errors.
- 04:19 q2: GRPO without gate step 571, last-50 gate pass 0.968 (length 9, wrong_lang 4), entropy 1.14, val chrF++ s499 35.84 (best s299 36.13); GPU 78 %, 54 °C; no errors.
- 04:29 q2: GRPO without gate step 732, last-50 gate pass 0.925 (length 17, script 8, wrong_lang 3, copy 2), entropy 1.40, val chrF++ s699 35.57 (best s299 36.13); GPU 78 %, 56 °C; no errors.
- 04:39 q2: GRPO without gate step 899, last-50 gate pass 0.94 (length 10, script 7, wrong_lang 7), entropy 1.35, val chrF++ s799 36.04 (best s299 36.13); GPU 89 %, 56 °C; no errors.
- 04:49 q2: GRPO without gate done (04:46). Last-50 gate pass 0.915 (length 23, wrong_lang 8, script 3), entropy 1.74 (rising at the end), mean length 65.7 tokens; val chrF++ best s899 36.47, s999 35.71. Evaluating s899 and s999 on ntrex_dev; no errors.
- 05:0x GRPO without gate vs GRPO with gate (rlfix_lr5e-6_v2 s799, same seed), ntrex_dev 1000 segments, paired bootstrap 95 % CI:
  s899 (val-best): COMET-22 +0.88 [+0.19, +1.61], chrF++ +0.26 [−0.15, +0.68], MetricX-QE −0.33 (better), COMETKiwi22 +0.58 [−0.04, +1.21];
  s999: COMET-22 +0.76 [+0.06, +1.48], chrF++ +0.09, MetricX-QE −0.36, COMETKiwi22 +0.76 [+0.13, +1.42].
  Outputs the gate would reject on the test set: 2.1 % / 2.3 % without gate vs 2.2 % with gate (mostly length ratio).
  → In 1000 steps, removing the gate did not cause reward hacking and was not worse; the gate's effect here is not measurable.
  (Single seed; GRPO seed spread on COMET-22 was 0.54.)
- 05:09 q2: reasoning generation for the thinking fix (#25) running since 04:55: base model, thinking on, wmt_train 1000 per direction = 5000 segments, no progress output (writes at the end); GPU 96 %, 64 °C; no errors. If still running at 06:15, re-plan.
- 05:19 q2: reasoning generation done 05:14 (5000 segments, all with </think>; every one hit the 128-token reasoning budget and was closed by the budget-forcing sentence, mean 146 reasoning tokens incl. that sentence; this matches the eval-time budget of 128). SFT with model-reasoning prefix running (step 318, epoch 0.51, 0.7 s/step); GPU 98 %, 70 °C; no errors.
- 05:29 q2: SFT with model-reasoning prefix done 05:27 (1000 steps, final loss 0.94); SFT without reasoning (same segments, thinking off) at step 106; GPU 75 %, 64 °C; no errors.
- 05:39 q2: SFT without reasoning done 05:38; evaluating SFT-with-reasoning, thinking on (1/4 evals); GPU 90 %, 58 °C; no errors.
- 05:49 q2: #25 evals 2/4 (SFT with reasoning: thinking on scored, thinking off scoring); GPU 100 %, 73 °C; no errors.
- 06:0x #25 first results (ntrex_dev, thinking on, 128-token reasoning budget): SFT with the model's reasoning masked in the target, thinking on: COMET-22 3.2, 931/1000 parse failures; plain SFT, thinking on: COMET-22 4.9; SFT with masked reasoning, thinking off: COMET-22 62.9, gate pass 90 %. The collapse is the same with or without the masked reasoning: the model writes the translation right after `<think>` and ends without `</think>`. Masked reasoning changes only the context, not what the model learns to write first. Third arm added: reasoning in the loss (PR #45, merged af3c3fb), queued as q4 after q3.
- 06:01 q4 started (waits for q3). q2 scoring its last eval.
- 06:1x q2 and q3 done, no errors.
  * #25, all four (ntrex_dev COMET-22 ×100 / parse failures): SFT with masked reasoning + thinking on 3.2 / 93.1 %; plain SFT + thinking on 4.9 / 89.5 %; SFT with masked reasoning + thinking off 62.9 / 0 %; plain SFT + thinking off 62.8 / 0 % (reference: base model thinking on, 128 budget 56.2; exp1 SFT thinking off 63.7). Masked reasoning neither fixes thinking-on nor changes thinking-off.
  * Gradient through the prompt in GRPO (40 groups each): the prompt-path gradient has 30 % (SFT start) / 33 % (GRPO s799) of the norm of the translation-path gradient and is almost orthogonal to it (cosine 0.004 / 0.002); cosine between the full gradient and the gradient with the prompt computed once without gradient: 0.953 / 0.942. So "prompt once, no gradient" drops a sizeable, orthogonal part of each update rather than a small one.
  * Tower-Plus-2B (Tower+ prompt, greedy): COMET-22 cs 90.3, is 87.1 (NLLB-600M: 85.3, 80.6); hy 63.7 (199/200 wrong script), kk 70.1 (200/200 wrong language), be 65.2 (136/200 wrong language). Tower+ does not cover hy/kk/be; on cs/is it beats NLLB-600M by 5–6 COMET.
- 06:09 q4 started: SFT with reasoning in the loss.
- 06:19 q4: SFT with reasoning in the loss step 743 (loss 0.35, mostly reasoning tokens now trained), ~0.8 s/step; GPU 99 %, 70 °C; no errors.
- 06:29 q4: SFT with reasoning in the loss done 06:22; thinking-on eval running; GPU 91 %, 59 °C; no errors.
- 06:39 q4 done. SFT with the base model's reasoning in the loss (PR #45): ntrex_dev COMET-22 thinking on 63.48 (0 parse failures; gate pass 88.9 %, mostly length ratio 94), thinking off 64.46 (gate pass 91.3 %). This fixes the thinking-on collapse (3.2 / 4.9 for the masked-reasoning and plain arms). Reasoning at eval hits the 128-token budget in 997/1000.
- 06:41 q5 started (PR #46): GRPO thinking on (128-token budget, max 2.2 h), then GRPO thinking off (max 1.2 h), both from the SFT with reasoning in the loss; val-best and last checkpoint evaluated.
- 06:49 q5: GRPO thinking on step 59, ~8.5 s/step (completions ~200 tokens incl. reasoning; will stop at max_hours 2.2 h, around step 900), last-50 gate pass 0.855 (length 43, wrong_lang 13 of 400), entropy 0.60; GPU 79 %, 55 °C; no errors.
- 06:49 user: no 11:00 limit any more; run until told to stop. Check-in loop re-created without the end time and without the 10:00 cut-off for new training.
- 06:56 q5: GRPO thinking on step 117, gate pass 0.845, entropy 0.52; no errors.
- 07:06 q5: GRPO thinking on step 199, gate pass 0.948 (up from 0.85), entropy 0.50; GPU 90 %, 57 °C; no errors.
- 07:16 q5: GRPO thinking on step 278, gate pass 0.92, entropy 0.50, val chrF++ s199 31.29; GPU 76 %, 56 °C; no errors.
- 07:26 q5: GRPO thinking on step 362, gate pass 0.917, entropy 0.45; GPU 81 %, 58 °C; no errors.
- 07:36 q5: GRPO thinking on step 438, gate pass 0.927, entropy 0.50, val chrF++ s399 31.13 (s199 31.29); GPU 78 %, 56 °C; no errors.
- 07:46 q5: GRPO thinking on step 527, gate pass 0.93, entropy 0.46; GPU 78 %, 56 °C; no errors.
- 07:56 q5: GRPO thinking on step 605, gate pass 0.955, entropy 0.43, val chrF++ s599 31.43; GPU 78 %, 56 °C; no errors.
- 08:06 q5: GRPO thinking on step 692, gate pass 0.912, entropy 0.42; GPU 78 %, 56 °C; no errors.
- 08:16 q5: GRPO thinking on step 777, gate pass 0.95, entropy 0.42; GPU 78 %, 56 °C; no errors.
- 08:26 q5: GRPO thinking on step 851, gate pass 0.938, entropy 0.43, val chrF++ s799 31.66 (best so far); GPU 78 %, 56 °C; no errors. Stops at max_hours 2.2 (~08:53).
- 08:36 q5: GRPO thinking on step 936 (will reach 1000 before max_hours), gate pass 0.955; GPU 78 %, 57 °C; no errors.
- 08:46 q5: GRPO thinking on done 08:45 (1000 steps, 2.07 h; val chrF++ rising slowly 31.29 → 31.96, best = last s999); evaluating. Note: val-best = last, so the '_last' eval repeats the same checkpoint (~10 min). GPU 92 %; no errors.
- 08:56 GRPO thinking on s999 (ntrex_dev): COMET-22 65.30, chrF++ 31.0, gate pass 95.5 %. vs its start (SFT with reasoning in the loss, thinking on 63.48): +1.82 [+0.94, +2.65]; vs that SFT thinking off: +0.85 [−0.07, +1.80]. For scale: GRPO from SFT s11576 (thinking off) gained +6.0 over its start (63.67 → 69.71) in the same 1000 steps; GRPO thinking on cost 2.07 h vs ~0.9 h. Control (GRPO thinking off from the same SFT) starting now.
- 09:06 q5: GRPO thinking off (control) step 80, gate pass 0.825 (length 52, parse_fail 2 of 400), entropy 1.72, length 61 tokens; GPU 100 %, 59 °C; no errors.
- 09:16 q5: GRPO thinking off step 241, gate pass 0.90, entropy 1.66, val chrF++ s199 32.57 (thinking on s199: 31.29); GPU 100 %, 68 °C; no errors.
- 09:26 q5: GRPO thinking off step 410, gate pass 0.89, entropy 1.49, val chrF++ s399 31.88 (s199 32.57); GPU 62 %, 59 °C; no errors.
- 09:36 q5: GRPO thinking off step 599, gate pass 0.953, entropy 1.45; GPU 91 %, 57 °C; no errors.
- 09:46 q5: GRPO thinking off step 778, gate pass 0.958, val chrF++ s599 32.58; no errors.
- CPU analysis, where GRPO's gain over SFT comes from (exp1 SFT s11576 → GRPO with gate s799, ntrex_dev, +6.04 COMET-22): 883 segments where both outputs pass the gate gain +4.00 each (58 % of the total gain); 95 segments where the SFT output fails the gate and the GRPO output passes gain +30.7 each (48 %); 22 others −18.3 (−7 %). About half of the RL gain is repairing the ~10 % of SFT outputs that are broken (mostly wrong length or wrong language).
- 09:56 q5: GRPO thinking off step 946, val chrF++ s799 32.32; no errors. q6 queued after q5 (PR #48): GRPO thinking off from the plain SFT on the same 5000 segments, to see whether the SFT-with-reasoning head start survives RL.
- 10:06 GRPO thinking off from the SFT with reasoning in the loss, val-best s599 (ntrex_dev): COMET-22 66.00, chrF++ 31.09, gate pass 96.4 %. vs its start (same SFT, thinking off, 64.46): +1.55 [+0.63, +2.49]; vs GRPO thinking on from the same SFT (s999, 65.30): +0.70 [−0.11, +1.56], not significant, at 2.3× the time for thinking on. So from this start, thinking on does not help GRPO.
  Open question: GRPO from exp1 SFT s11576 gained +6.0 in the same 1000 steps, from these 1000-step SFTs only +1.5–1.8, and ends 3.7 below (66.0 vs 69.7). q6 (GRPO from the plain 1000-step SFT) will show whether that is the start (short SFT on 5000 segments) or the reasoning targets.
- 10:16 q5 done (GRPO thinking off s999 COMET-22 65.98, same as val-best s599). q6: GRPO thinking off from the plain SFT step 125, gate pass 0.85; GPU 78 %; no errors.
- 10:26 q6 step 300, gate pass 0.96, val chrF++ s199 32.24; no errors. Checked: the resolved configs of rlfix_lr5e-6_v2 and issue25_grpo_nothink differ only in the start adapter (and val_every/max_hours), so the +6.0 vs +1.5 gap is the start, not the GRPO settings.
- 10:36 q6 step 486, gate pass 0.94, val chrF++ s399 32.03; no errors.
- 10:46 q6 step 684, gate pass 0.95, val chrF++ s599 32.65; GPU 79 %; no errors.
- 10:56 q6 step 874, val chrF++ s799 33.13; no errors.
- 11:0x Repetition loops (a word pair repeated ≥ 4 times) on ntrex_dev: SFT s11576 7.6 % (COMET-22 ≈ 30 on those), GRPO with gate s799 1.6 %, GRPO without gate 1.3 %, short plain SFT 4.8 %, short SFT with reasoning in the loss 4.1 %, NLLB-600M 0.2 %. The Icelandic jump of GRPO from SFT s11576 (51.3 → 62.3) is mostly loops. q7 queued after q6 (PR #49): eval-only greedy decoding with no_repeat_ngram_size 4 and with repetition_penalty 1.1, on SFT s11576 and GRPO s799 — how much of GRPO's gain a decoding constraint gives without RL.
- 11:06 q6: GRPO from plain SFT done (val-best s799, val chrF++ 33.13), evaluating s799 then s999; q7 waiting; no errors.
- 11:16 q6 done: GRPO thinking off from the plain short SFT, val-best s799 COMET-22 66.58 (s999 66.94), gate pass 98.5 %; +3.79 [+2.97, +4.62] over its start (62.79). GRPO from the SFT with reasoning in the loss (66.00) vs from the plain SFT: −0.57 [−1.44, +0.20]. → The +1.67 head start of training on the reasoning does not survive RL; both GRPO runs end at the same level.
- q7 first result: SFT s11576 with greedy no_repeat_ngram_size 4: COMET-22 66.92 vs 63.67 greedy, +3.25 [+2.25, +4.22], gate pass 97.2 % (vs 89.7 %). A decoding constraint alone gives more than half of GRPO's +6.04; GRPO s799 (plain greedy) is still +2.79 [+1.97, +3.60] above the constrained SFT. GRPO with the constraint, and repetition penalty 1.1, still running.
- 11:26 q7 done. ntrex_dev, greedy vs decoding constraints:
  | System | COMET-22 | chrF++ | MetricX-QE | gate pass | loops |
  | SFT s11576 greedy | 63.67 | 30.30 | 11.71 | 89.7 % | 7.6 % |
  | SFT s11576 no_repeat_ngram 4 | 66.92 | 32.41 | 10.79 | 97.2 % | 0.2 % |
  | SFT s11576 repetition penalty 1.1 | 68.32 | 32.96 | 10.02 | 98.3 % | 0.2 % |
  | GRPO s799 greedy | 69.71 | 34.89 | 9.04 | 97.8 % | 1.6 % |
  | GRPO s799 no_repeat_ngram 4 | 69.74 | 34.53 | 9.17 | 99.2 % | 0.1 % |
  | GRPO s799 repetition penalty 1.1 | 69.65 | 34.68 | 9.05 | 99.0 % | 0.1 % |
  Repetition penalty on SFT: +4.65 [+3.65, +5.63] COMET-22, i.e. 77 % of GRPO's +6.04. GRPO greedy vs SFT with repetition penalty: +1.39 [+0.59, +2.22]. The constraints do nothing for GRPO (±0.1). → Most of the RL gain measured so far is removing repetition loops, which a decoding setting also does; the RL-specific part is ~1.4 COMET-22.
- 11:26 q8 started: repetition penalty 1.1 on the 2026-12-09 systems (SFT continued s14399, prompt once without gradient, PODS, PODS + one epoch, GRPO without gate), to recheck those comparisons with loops removed.
- 11:36 q8: 3/5 (PODS s899 with repetition penalty); no errors; GPU 89 %, 59 °C.
- 11:46 q8 done. ntrex_dev COMET-22, greedy → repetition penalty 1.1 (seed 0): SFT s11576 63.67 → 68.32; SFT continued to GRPO's compute s14399 68.09 → 68.79; GRPO s799 69.71 → 69.65; prompt once without gradient s999 70.32 → 70.56; PODS s899 69.87 → 70.12; PODS + one epoch s699 69.45 → 69.97; GRPO without gate s899 70.60 → 70.50.
  With repetition penalty: GRPO − SFT at equal compute +0.86 [+0.02, +1.70] (greedy, 3 seeds, 12-09: +1.74); prompt once without gradient − SFT at equal compute +1.77 [+0.93, +2.64], − GRPO +0.92 [+0.29, +1.52]; PODS − GRPO +0.48 [−0.15, +1.07]; PODS + one epoch − GRPO +0.33 [−0.33, +0.94]; without gate − GRPO +0.85 [+0.19, +1.51].
  → Orderings of the 12-09 comparisons hold; the RL-over-SFT margin roughly halves once loops are removed by decoding. Continued SFT already removes most loops itself (68.09 greedy).
- 11:46 q9 started: WMT26 (990 documents) with repetition penalty for SFT s11576, SFT continued s14399, GRPO s799, prompt once without gradient s999, GRPO without gate s899 (~22 min each).
- 11:56 q9 1/5 running (SFT s11576 on WMT26); no errors; GPU 94 %, 63 °C.
- 12:06 q9 2/5. WMT26 SFT s11576: greedy 57.57 → repetition penalty 60.00 COMET-22 (GRPO s799 greedy 61.19); no errors; GPU 98 %, 65 °C.
- 12:16 q9 2/5 (SFT continued on WMT26); no errors; GPU 100 %, 64 °C.
- 12:26 q9 3/5. WMT26 SFT continued s14399: greedy 58.45 → repetition penalty 61.21, the same as GRPO s799 greedy (61.19); no errors; GPU 94 %.
- 12:36 q9 4/5. WMT26 (990 documents, COMET-22, seed 0): GRPO s799 greedy 61.19 → repetition penalty 61.73. GRPO − SFT at equal compute: greedy +2.74 [+2.15, +3.29] → both with repetition penalty +0.52 [+0.10, +0.96]. GRPO − SFT s11576: greedy +3.63 [+3.13, +4.13] → +1.73 [+1.31, +2.14]. On WMT26 the RL-over-SFT margin at equal compute shrinks by 80 % once both decode with a repetition penalty; it stays significant but small.
- 12:46 q9 4/5 running; no errors. WMT26, both with repetition penalty, GRPO s799 − SFT continued s14399 per metric: COMET-22 +0.52 [+0.10, +0.96], COMETKiwi-22 +1.61 [+1.20, +2.07], MetricX-ref −0.45 [−0.62, −0.27] (better), MetricX-QE −0.69 [−0.89, −0.48], chrF++ +0.84 [+0.51, +1.14], BLEU +0.88 [+0.50, +1.23]. All metrics agree; the reference-free metrics (closest to the QE reward) gain most.
- 12:56 q9 5/5 running; no errors. q10 queued: quality vs compute with repetition penalty on ntrex_dev — GRPO s199/399/599, prompt once without gradient s199/399/599, SFT continued s11999/12599/13199/13799 — to redraw the 12-09 quality-vs-compute comparison with loops removed and see how early RL's own gain appears.
- 13:06 q9 5/5 scoring. WMT26 with repetition penalty: prompt once without gradient s999 62.28; − GRPO +0.55 [+0.22, +0.90]; − SFT at equal compute (vs SFT s14399 at 29 PF; prompt once used 17.5 PF) +1.07 [+0.67, +1.51]. No errors.
- 13:16 q9 done. WMT26 with repetition penalty: GRPO without gate s899 62.49, − GRPO with gate +0.76 [+0.45, +1.10]; outputs the gate would reject 1.5 % vs 1.0 %. q10 running (1/10); no errors.
- 13:26 q10 5/10, no errors. WMT26 section in the results doc (PR #51), comments on #23, #28.
- 13:36 q10 8/10, no errors. Prepared configs/train/tower/{grpo,quick}.yaml on branch feat/tower-grpo (GRPO on Tower-Plus-2B, en-cs/en-is, from the released model); smoke test after q10.
- 13:46 q10 done: quality vs compute with repetition penalty (ntrex_dev, seed 0). Continued SFT 68.32 → 68.79 over 29 PF (flat); GRPO s199/399/599/799 69.23/69.97/69.90/69.65 (peak at 11.6 PF); prompt once without gradient s199/399/599/999 69.60/69.65/69.88/70.56. Doc + figure PR #53, comment on #22.
- 13:48 Tower smoke test passed (4 steps, reward 0.81, val chrF++ 60.5); PR #52 merged. q11 started: Tower-Plus-2B with our eval pipeline (en-cs, en-is), then GRPO (max 1.5 h), val-best and last evaluated.
- 13:56 q11: Tower-Plus-2B with our eval pipeline: en-cs 90.19, en-is 86.93 COMET-22, gate pass 99 % (matches llm_mt_eval 90.3 / 87.1). GRPO on it at step 184 (~2 s/step), gate pass 0.98, entropy 0.33, length 34; no errors; GPU 98 %, 64 °C.
- 14:06 q11: GRPO on Tower-Plus-2B step 453. Validation diverges: MetricX-QE (the reward) improves 2.54 → 2.13 from s199 to s399 while MetricX with reference worsens 2.94 → 3.43 and chrF++ drops 53.5 → 48.5; train gate pass 0.86 (length ratio 31 of 400). On a strong model the QE reward is being exploited. No errors; letting it finish (val-best s199 and last get evaluated).
- 14:16 q11: Tower GRPO step 711; val s599 chrF++ 49.72, MetricX-ref 3.24, MetricX-QE 2.68 (still below s199 on reference metrics); no errors.
- 14:26 q11: Tower GRPO step 972; val chrF++ s799 46.23 (falling: 53.5 → 48.5 → 49.7 → 46.2); no errors. Evals of s199 (val-best) and last follow.
- 14:36 q11 done. GRPO on Tower-Plus-2B (en-cs, en-is, ntrex_dev 400 segments) vs the released model, paired:
  val-best s199: COMET-22 −0.04 [−0.59, +0.51], COMETKiwi −0.20, MetricX-QE −0.54 [−0.76, −0.30] (better, the reward), MetricX-ref −0.29 [−0.54, −0.04] (better), chrF++ −1.97 [−2.81, −1.04].
  last s999: COMET-22 −1.67 [−2.32, −1.03], COMETKiwi −2.08, MetricX-QE −0.79 (better), MetricX-ref −0.06 (n.s.), chrF++ −11.67 [−13.09, −10.34]; outputs 14 % longer; 9/400 in the wrong language (e.g. Polish for Czech).
  Outputs become free paraphrases ("Teď máme skvělý vztah" → "Nyní máme vztah, který je opravdu výjimečný"). → On a strong MT model this GRPO with the QE reward does not improve anything but the reward itself; longer training exploits MetricX-QE and moves away from the references.
- 14:4x q12 started (PR #55): GRPO on Tower-Plus-2B with the reference MetricX reward.
- 14:46 q12: Tower GRPO with reference reward step 185, gate pass 0.96, entropy 0.26, length 33; no errors; GPU 95 %, 67 °C.
- 14:50 stopped by the user: Tower GRPO with reference reward killed at step 298 (not evaluated; run dir kept). User's point: small-data RL with a QE reward cannot add translation capability; the gap to NLLB-600M is knowledge, which needs large-scale continued pre-training. No new experiments until the user decides the direction. Check-in loop deleted; GPU idle, no tmux sessions.
