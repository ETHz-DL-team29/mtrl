# Experiment log, 2026-12-09

Runs of 2026-12-08 22:20 to 2026-12-09, same server as on 2026-12-04 (RTX 4070 SUPER, 12 GB). Protocol
unchanged: checkpoints selected on `ntrex_val` (best val chrF++, 200 segments) and reported on `ntrex_dev`
(1000 segments, 200 per direction, greedy). Paired bootstrap, 1000 resamples, 95 % interval; Δ COMET-22
is ×100. 3-seed rows average each segment's score over the seeds before the bootstrap. Compute
$B_{test} + B_{back}$ in PFLOPs (PF), counted after SFT s11576 (not to be confused with candidate B). BLEU (#9) is sacrebleu corpus BLEU from
summed sufficient statistics (`scripts/summarize_evals.py`).

## Summary

| Question | Result (ntrex_dev unless stated) |
|---|---|
| #23 RL vs SFT at equal compute | GRPO +1.74 [+0.98, +2.57] over SFT continued to the same 29 PF; A + C +1.40 [+0.51, +2.36] over SFT at 10 PF |
| #22 candidate B (prompt encoded once, no gradient) | +0.48 [+0.08, +0.91] over GRPO, at 17.5 vs 29.0 PF |
| #22/#27 quality vs compute | C and B reach GRPO's quality with 40 % less compute; extra SFT stays far below all RL curves (figure) |
| WMT26 (990 documents, fixed list) | same order as ntrex_dev: C > GRPO > SFT + 29 PF > SFT > base; GRPO +3.49 [+3.04, +3.99] over SFT |
| WMT26 participants | our best (C) ranks 24th–30th among itself and the 27–30 participants per direction (last on en-cs), below Gemma 4 4B everywhere |
| #28 reward (seed 0) | reference MetricX reward = QE reward on COMET-22; adding chrF++ raises chrF++ (+0.48) but not COMET-22 (−0.62, n.s.) and destabilised late training |
| #26 ParIce | only arm R finished; no comparison between arms |

## #23 Continued SFT at equal compute

SFT continued from s11576 (`configs/train/exp1_v1/sft_cont.yaml`, same data and lr, micro-batch 1 × 8
accumulation, run `v1_sft_cont`) to s14499 (30.1 PF). Checkpoints evaluated every 500 steps, plus the ones
nearest +10.1 PF (A + C) and +29.0 PF (GRPO), plus val-best.

| System | Compute (PF) | COMET-22 | chrF++ | BLEU | Δ COMET-22 vs SFT s11576 |
|---|---|---|---|---|---|
| SFT s11576 | 0 | 0.6658 | 32.41 | 8.99 | – |
| SFT s12599 (≈ A + C compute) | 10.5 | 0.6777 | 32.71 | 10.20 | +1.19 [+0.14, +2.23] |
| SFT s14199 (val-best) | 27.0 | 0.6817 | 33.89 | 10.23 | +1.59 [+0.54, +2.55] |
| SFT s14399 (≈ GRPO compute) | 29.1 | 0.6809 | 34.07 | 10.21 | +1.51 [+0.48, +2.48] |
| GRPO, 3 seeds | 29.0 | 0.6983 | 34.94 | 11.01 | +3.26 [+2.46, +4.10] |

| Comparison at equal compute | Δ COMET-22 | Δ chrF++ | Δ BLEU |
|---|---|---|---|
| GRPO (3 seeds) − SFT s14399 | **+1.74 [+0.98, +2.57]** | +0.87 [+0.39, +1.37] | +0.80 [+0.26, +1.43] |
| C (3 seeds, 17 PF) − SFT s14399 | **+2.14 [+1.38, +2.94]** | +0.81 [+0.35, +1.31] | +0.87 [+0.27, +1.47] |
| A + C (3 seeds) − SFT s12599 | **+1.40 [+0.51, +2.36]** | +1.72 [+1.15, +2.30] | +0.36 [−0.31, +0.97] |

Extra SFT helps (+1.5) but gives under half of what RL gives with the same compute. The SFT val chrF++
fluctuated between 33.3 and 35.6 with no clear upward trend.

## #22 Candidate B: prompt prefix encoded once, without gradient

`algorithm.shared_prefix: true` (`src/mtrl/train/rl.py`): all 8 rollouts of a group share the prompt, so the
prompt is run once under `no_grad` and its cache (KV for the 6 attention layers, conv / recurrent state for
the 18 GatedDeltaNet layers) is reused for the 8 completions. The prompt gets no gradient. Check
(`scripts/pilots/check_shared_prefix.py`): log-prob gap to the full forward 0.0056 in fp32 (bf16 noise level),
gradient cosine 0.81–0.99 per layer, update pass 0.63 → 0.39 s.

| Run | val-best | COMET-22 | Δ vs GRPO (3 seeds) | Compute (PF) | Train h |
|---|---|---|---|---|---|
| B seed 0 (`exp2_shared_prefix`) | s999 | 0.7032 | +0.49 [−0.21, +1.16] | 17.5 | 0.74 |
| B seed 1 | s899 | 0.7049 | +0.66 [+0.10, +1.19] | 17.1 | 0.75 |
| B seed 2 | s699 | 0.7012 | +0.29 [−0.23, +0.83] | 17.9 | 0.77 |
| **B, 3 seeds** | | **0.7031** | **+0.48 [+0.08, +0.91]** | 17.5 | 0.75 |
| GRPO, 3 seeds | | 0.6983 | – | 29.0 | 0.87 |
| C, 3 seeds | | 0.7023 | +0.40 [−0.05, +0.78] | 17.0 | 0.69 |

B vs SFT: +3.73 [+2.95, +4.54]. chrF++ and BLEU do not differ from GRPO (−0.09 [−0.33, +0.17],
+0.13 [−0.17, +0.42]). Candidate B uses 40 % less compute (as C does) and 14 % less wall time, with no quality loss. B and C are
independent changes; B + C was not run.

Huaqing's prefix-reuse port: the code is not on `huaq`, so it was not compared.

![COMET-22 against cumulative compute](figures/compute_curve_2026-12-09.png)

`docs/figures/make_compute_curve_2026-12-09.py`. Curves: mean of 3 seeds at s199 … s999, band = min–max
over seeds; B: val-best checkpoint of each seed. All RL variants rise fastest in the first 5–10 PF; GRPO
needs about twice C's compute to reach the same COMET-22.

## WMT26 (#9)

Fixed list written in the ops log before testing (2026-12-08 22:30); each system tested once. All 198
documents × 5 directions; documents split into sentences with pysbd (every newline is a boundary, code and
URLs kept whole), translated per sentence (greedy, ≤ 8 × source tokens + 32 per sentence), joined back
losslessly, scored per document. en-hy / en-kk / en-be have no human reference: their reference is the
organisers' PseudoRef, built from the participants' outputs, so reference-based metrics there favour the
participants; use COMETKiwi22 / MetricX-QE for those directions.

| System | COMET-22 | COMETKiwi22 | MetricX-ref ↓ | chrF++ | BLEU | Δ COMET-22 vs SFT |
|---|---|---|---|---|---|---|
| base | 0.5380 | 0.5058 | 21.97 | 33.27 | 12.66 | −3.77 [−4.52, −3.04] |
| SFT s11576 | 0.5757 | 0.5512 | 20.61 | 36.10 | 13.63 | – |
| SFT s14399 (+29 PF) | 0.5845 | 0.5587 | 20.43 | 37.08 | 13.91 | +0.89 [+0.28, +1.50] |
| GRPO, 3 seeds | 0.6105 | 0.5827 | 19.73 | 38.51 | 16.94 | +3.49 [+3.04, +3.99] |
| C, 3 seeds | 0.6141 | 0.5854 | 19.61 | 38.64 | 17.34 | +3.85 [+3.41, +4.33] |

GRPO − SFT s14399: +2.60 [+2.03, +3.15]; C − GRPO: +0.36 [+0.12, +0.59].

### Against the WMT26 participants

The participants' outputs (`data/systems/` of `wmt-conference/wmt26-general-mt`, commit `63aa5d2`, 36
systems, each scored on the directions it covers completely) scored with the same pipeline
(`scripts/wmt26_systems.py`). Rank of our C (3 seeds) among itself and the participants of that direction,
by COMETKiwi22 (hy/kk/be) or COMET-22 (is/cs):

| Direction | Rank | C | Nearest participants |
|---|---|---|---|
| en-hy | 24 / 28 | 0.583 | GPT-OSS 20B 0.617 above; Qwen 3.5 9B 0.554 below |
| en-kk | 27 / 29 | 0.651 | Ministral 3 14B 0.672 above |
| en-be | 30 / 31 | 0.558 | Tiny Aya Global 0.573 above |
| en-is | 28 / 30 | 0.587 | Gemma 4 4B 0.611 above; Tiny Aya Global 0.571 below |
| en-cs | 30 / 30 | 0.574 | Gemma 4 4B 0.684 above (lowest participant) |

Top systems are at 0.76–0.78 COMETKiwi22 (hy/kk) and 0.83–0.87 COMET-22 (is/cs).

## #28 Reward ablation

GRPO from SFT s11576, only the reward changed (`configs/train/reward/`), seed 0, val-best checkpoint, compared
with GRPO seed 0 (QE reward: gate × (1 − MetricX-24-QE / 25)). `ref`: gate × (1 − MetricX-24-ref / 25). `ref_chrf`:
gate × (0.5 (1 − MetricX-24-ref / 25) + 0.5 chrF++ / 100).

| Reward | val-best | COMET-22 | chrF++ | BLEU | Δ COMET-22 | Δ chrF++ | Δ BLEU |
|---|---|---|---|---|---|---|---|
| QE (GRPO seed 0) | s799 | 0.6971 | 34.89 | 10.69 | – | – | – |
| ref | s999 | 0.6971 | 35.03 | 10.86 | −0.00 [−0.73, +0.69] | +0.14 [−0.27, +0.55] | +0.17 [−0.38, +0.70] |
| ref + chrF++ | s399 | 0.6909 | 35.37 | 10.74 | −0.62 [−1.35, +0.11] | +0.48 [+0.10, +0.91] | +0.05 [−0.50, +0.61] |

- The QE reward needs no reference and does not differ from the reference-based MetricX reward.
- Adding chrF++ to the reward raises chrF++ significantly but not COMET-22, which goes down (not
  significant).
- `ref_chrf` became unstable after step ~850: entropy 1.3 → 2.1, truncated rollouts 3 % → 15 %, gate pass
  0.96 → 0.84. The val-best checkpoint (s399) is from before that. The other two runs stayed stable.
- One seed per reward.

## #26 ParIce en-is SFT

Four SFT arms from the base model on en-is only (`configs/train/parice/`, 2500 steps each). The queue was
stopped at 14:46 on request: only arm R (`wmt_train` en-is, 20k) finished; P-strict stopped at step 887;
P-huaq and R + P large did not start. There is no arm comparison.

For reference, ntrex_dev en-is (200 segments): R s2499 COMET-22 0.5823, chrF++ 32.08; the 5-direction SFT
s11576 0.5805, 31.43; base 0.5169, 27.13. R is at the level of the multilingual SFT
on en-is (unpaired comparison, different training setup).

## Not done

- #26 arms P-strict, P-huaq, R + P large (queue stopped).
- WMT26 list item 6: A + C and candidate B on WMT26 (queue stopped); both are evaluated on ntrex_dev above.
- Huaqing's prefix-reuse port: code not available on `huaq`.
- Huaqing's P96 adapter on our ntrex_dev en-is.
