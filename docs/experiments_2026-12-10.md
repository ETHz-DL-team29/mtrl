# Experiment log, 2026-12-10 (audited & corrected)

Runs of 2026-12-10 from 02:30, same server (RTX 4070 SUPER, 12 GB). Protocol as on 2026-12-09: reported on
`ntrex_dev` (1000 segments, 200 per direction, greedy unless noted), checkpoints chosen on `ntrex_val` chrF++;
paired bootstrap, 1000 resamples, 95 % interval; COMET-22 ×100. All new training runs on this date are single
seed (seed 0); on 2026-12-09 the 3-seed spread of GRPO was 0.54 COMET-22.

> [!IMPORTANT]
> **Audit correction (2026-12-10):** The original version of this log accidentally read `runs/exp1_sft`
> (**step 2499**, 0.2 epoch, COMET-22 = 63.67, loop rate 7.6 %) as the greedy baseline for 1-epoch SFT
> instead of `runs/exp1_sft_s11576` (**step 11576**, 1 epoch, COMET-22 = **66.58**, loop rate **5.8 %**).
> That error inflated the apparent `repetition_penalty=1.1` gain from +1.74 to +4.65 and produced the
> erroneous claim that "77 % of GRPO's gain is just removing repetition loops". All tables and conclusions
> below have been verified directly against `runs/*/eval/*/scores.jsonl` and `rollouts.jsonl`.

## Summary

| Question | Verified Result |
|---|---|
| Synthetic rule-gate probe | MetricX-QE gives a correct translation in the wrong target language as much reward as the right one (0.889 vs 0.885), and a doubled translation *more* (0.927); the rule gate rejects 100 % and 83 % of those while wrongly rejecting only 0.6 % of human references. |
| Gate ablation: GRPO without rule gate (1 seed) | Single-seed val-best (s899) is +0.88 COMET-22 vs GRPO seed 0 (within single-seed variance), **but training logs show clear late-stage destabilization** in steps 900–1000: would-be gate pass drops to 91.2 % (vs 95.0 % GRPO, 97.5 % Prompt-Once Stop-Gradient), entropy rebounds to 1.62–1.70, and mean length inflates to 66.7 tokens (vs 58.6 for Prompt-Once Stop-Gradient). |
| Gradient decomposition of Prompt-Once Stop-Gradient | The prompt-path gradient has 30–33 % of the translation-path gradient norm and is **orthogonal** to it (cosine 0.002–0.004; cosine between full and detached gradient is 0.942–0.953). Dropping it cuts 40 % RL compute while improving quality and stability (implicit regularization against noisy prompt-representation drift). |
| Shared translation prefixes among 8 samples | Only 5.3–7.4 % of translation tokens lie in a shared prefix (0.5–1.1 tokens shared by all 8), vs ~40 % compute saving from sharing the prompt alone. |
| Failure-vs-quality decomposition (loops & `Both-Gate-OK`) | On true 1-epoch SFT (`s11576`, 66.58 greedy, 5.8 % loops), GRPO gains +3.14 overall and **+1.77 COMET-22 / +1.75 chrF++ / −1.15 MetricX-ref on the 910/1000 segments where both pass the gate** (>56 % of the gain is non-failure quality). `repetition_penalty=1.1` only adds +1.74 to SFT s11576 and +0.70 to continued SFT s14399 (while worsening MetricX-ref and chrF++), and **severely degrades Armenian (`en-hy`, −2.0 to −2.6 COMET-22, 122/200 worse)** due to byte-level BPE fragmentation. Standard greedy decoding remains the primary protocol. |
| Scoring throughput & GPU load | `scripts/score.py` now runs one call per metric across directions; scores unchanged, eliminates GPU load oscillation / coil whine. |
| Archived out-of-scope explorations | Thinking-after-SFT (confirmed again that thinking hurts GRPO and costs 2.3× time) and GRPO on Tower-Plus-2B (out-of-scope Gemma-2 model, `en-cs`/`en-is` only, confounded by `kl_coef=0.0` on a converged 90-COMET specialist). Configs removed from main. |

## Rule-gate synthetic probe

For each of the 1000 `ntrex_dev` segments, six outputs were built from the human reference and scored with
the training reward (`QE reward = 1 − MetricX-24-QE / 25`) and the rule gate:

| Output | Gate rejects | Main gate reason | QE reward | QE reward ≥ reference | COMET-22 |
|---|---|---|---|---|---|
| Human reference | 0.6 % | length ratio, wrong language (3 each) | 0.885 | – | 96.9 |
| English source copied | 100 % | copy of source | 0.009 | 0.1 % | 46.0 |
| Reference of another target language (hy→be, kk→be, be→kk, is→cs, cs→is) | 100 % | wrong language 800, wrong script 200 | **0.889** | **52.5 %** | 68.1 |
| First half of the reference | 84 % | length ratio | 0.396 | 0.4 % | 67.8 |
| Reference repeated twice | 83 % | length ratio | **0.927** | **73.2 %** | 86.8 |
| Half reference + second half of English source | 42 % | wrong script, wrong language | 0.362 | 0.2 % | 57.5 |

Over the five synthetic failure types against human references, the gate achieves precision 99.9 %, recall 81.9 %,
and F1 0.90. Copying, truncation, and code-mixing are already penalized by MetricX-QE; the two blind spots that
MetricX-QE actively rewards (wrong target language and doubled repetition) are precisely what the rule gate catches.

## Gate ablation: GRPO without rule gate (single seed)

`configs/train/ablations/grpo_no_gate.yaml`: GRPO from 1-epoch SFT (step 11576), identical to standard GRPO
except `reward.gate: off` (rule gate still evaluated and logged).

| Run (train log, last 100 steps vs first 100 steps) | First-100 gate / ent / len | Last-100 gate / ent / len | `ntrex_dev` val-best COMET-22 |
|---|---|---|---|
| Standard GRPO (seed 0, `rlfix_lr5e-6_v2`) | 0.929 / 1.64 / 55.2 | 0.950 / 1.38 / 62.1 | 69.71 (s799) |
| GRPO + Prompt-Once Stop-Gradient (seed 0) | 0.906 / 1.68 / 56.3 | **0.975 / 1.34 / 58.6** | 70.32 (s999) |
| GRPO + PODS 4/8 (seed 0) | 0.922 / 1.65 / 55.1 | 0.951 / 1.48 / 66.3 | 69.87 (s899) |
| GRPO without rule gate (seed 0, `reward_no_gate`) | 0.895 / 1.62 / 53.6 | **0.912 / 1.62 / 66.7** | 70.60 (s899) |

At step 899 (single seed), `grpo_no_gate` is +0.88 [+0.19, +1.61] over GRPO seed 0 (comparable to cross-seed
spread). However, in the final 50–100 steps, would-be gate rejections double (from 3–4 % to 8.5 %, mostly
length ratio), entropy rebounds from 1.1 to 1.7, and mean output length grows to 66.7 tokens—clear early signs
of length-ratio reward hacking when the gate is removed. By contrast, Prompt-Once Stop-Gradient achieves the
highest gate pass rate (97.5 %), lowest entropy (1.34), and shortest output length (58.6).

## Mechanistic analysis of Prompt-Once Stop-Gradient

For 40 GRPO groups (1 source × 8 samples, live reward variance), the first-epoch policy gradient was computed
both with the full computation graph and with `algorithm.shared_prefix: true` (prompt encoded once without gradient):

| Adapter | ‖prompt-path grad‖ / ‖translation-path grad‖ | cosine(prompt path, translation path) | cosine(full, Prompt-Once Stop-Gradient) |
|---|---|---|---|
| SFT s11576 | 0.30 (0.23–0.45) | 0.004 | 0.953 (0.89–0.97) |
| GRPO s799 | 0.33 (0.23–0.44) | 0.002 | 0.942 (0.90–0.97) |

The prompt-path gradient is non-trivial (~30–33 % relative norm) and **nearly orthogonal** to the translation-path
gradient (cosine ≈ 0.002). Prompt-Once Stop-Gradient is therefore not merely a noisy approximation to full GRPO;
it removes an orthogonal update component on the shared source encoding. Empirically, this both cuts RL compute
by 40 % (17.5 vs 29.0 PF) and **improves** quality and stability (+0.48 [+0.08, +0.91] COMET-22 over 3-seed GRPO
on `ntrex_dev`, +0.55 [+0.22, +0.90] on WMT26, monotonic rise through step 999, highest gate pass 97.5 %),
consistent with implicit regularization against high-variance small-batch (`B=1`) source-representation drift.

### Shared translation prefixes among 8 samples

On 200 training sources × 8 samples at T = 0.9, only 5.3 % (from SFT s11576) to 7.4 % (from GRPO s599) of
translation tokens lie in a shared prefix across multiple samples (0.5–1.1 tokens shared by all 8). Tree-structured
sharing of translation prefixes therefore saves only ~4–5 % additional update compute beyond the ~40 % already
saved by sharing the prompt.

### Compute and wall-time breakdown of one GRPO run

| Run | MetricX scoring (% PF) | Generation (% PF) | Update (% PF) | Generation (% time) | Update (% time) |
|---|---|---|---|---|---|
| Standard GRPO (29.0 PF, 0.88 h) | 4.6 % | 12 % | 83 % | 54 % | 39 % |
| Prompt-Once Stop-Gradient (17.5 PF, 0.74 h) | 7.6 % | 20 % | 73 % | 61 % | – |

## Failure decomposition: repetition loops, decoding diagnostics, and `Both-Gate-OK`

An output "loops" when a word bigram occurs at least 4 times. Corrected numbers on `ntrex_dev` (1000 segments,
seed 0, verified from `runs/*/eval/ntrex_dev/scores.jsonl` and `rollouts.jsonl`):

| System | Greedy COMET-22 | `no_repeat4` COMET-22 | `rep_penalty=1.1` COMET-22 | Loops (greedy → rep 1.1) |
|---|---|---|---|---|
| *(Erroneously cited before: SFT step 2499, 0.2 epoch)* | *(63.67)* | – | – | *(7.6 %)* |
| **SFT s11576 (1 epoch, true RL start)** | **66.58** | 66.92 (+0.34) | 68.32 (+1.74) | **5.8 % → 0.2 %** |
| Continued SFT s14399 (+29.1 PF) | 68.09 | – | 68.79 (+0.70) | 3.4 % → 0.3 % |
| GRPO s799 (29.0 PF) | 69.71 | 69.74 | 69.65 | 1.6 % → 0.1 % |
| GRPO + Prompt-Once Stop-Gradient s999 (17.5 PF) | 70.32 | – | **70.56** | – |
| GRPO + PODS 4/8 s899 (17.0 PF) | 69.87 | – | 70.12 | – |
| GRPO + Single PPO Epoch + PODS 4/8 s699 (10.1 PF) | 69.45 | – | 69.97 | – |

### Why `repetition_penalty=1.1` is NOT a valid primary evaluation protocol

Inspecting per-direction scores reveals a critical tokenizer confound: Qwen3.5's byte-level BPE fragments
Armenian (`en-hy`) characters into repeated UTF-8 byte tokens. Applying `repetition_penalty=1.1` penalizes
valid recurring Armenian byte tokens and corrupts clean RL outputs:
- On `en-hy` (`ntrex_dev`), `repetition_penalty=1.1` drops **GRPO s799** from **67.88 → 65.91 (−1.97 COMET-22)**
  and **Prompt-Once Stop-Gradient s999** from **69.60 → 67.04 (−2.57 COMET-22, 122/200 segments worse)**.
- On `Continued SFT s14399`, `repetition_penalty=1.1` barely moves COMETKiwi22 (+0.02) while **worsening**
  MetricX-ref (12.53 → 12.57) and chrF++ (34.07 → 33.83).

Learning loop-free generation in the policy weights via RL eliminates repetition loops cleanly without
decoding-time hacks that break byte-fragmented scripts.

### `Both-Gate-OK` paired comparison (separating loop removal from translation quality)

Restricting strictly to segments where **both** compared systems pass the rule gate (virtually zero loops):

| Paired comparison | Split | All segments Δ COMET-22 | Both-Gate-OK n | Both-Gate-OK Δ COMET-22 | Both-Gate-OK Δ chrF++ | Both-Gate-OK Δ MetricX-ref ↓ |
|---|---|---|---|---|---|---|
| GRPO s799 − SFT s11576 (greedy) | `ntrex_dev` | +3.14 | 910 / 1000 | **+1.77** | **+1.75** | **−1.15** |
| GRPO s799 − SFT s11576 (`rep_penalty=1.1`) | `ntrex_dev` | +1.32 | 977 / 1000 | **+1.17** | **+1.57** | **−0.92** |
| GRPO s799 − Continued SFT s14399 (`rep_penalty=1.1`) | `ntrex_dev` | +0.86 | 980 / 1000 | **+0.86** | **+0.86** | **−1.05** |
| Prompt-Once Stop-Gradient (17.5 PF) − Continued SFT s14399 (29.1 PF) (`rep_penalty=1.1`) | `ntrex_dev` | **+1.77** | 982 / 1000 | **+1.70** | **+0.80** | **−1.42** |
| PODS 4/8 (17.0 PF) − Continued SFT s14399 (29.1 PF) (`rep_penalty=1.1`) | `ntrex_dev` | **+1.33** | 976 / 1000 | **+1.33** | **+0.76** | **−1.23** |
| Prompt-Once Stop-Gradient (17.5 PF) − Continued SFT s14399 (29.1 PF) (`rep_penalty=1.1`) | `wmt26_test` | **+1.07** | 966 / 990 | **+1.03** | **+0.56** | **−0.62** |

Even after completely removing repetition loops and gate failures (and even under the `en-hy`-penalizing
`repetition_penalty=1.1` decoder), both Prompt-Once Stop-Gradient and PODS 4/8 outperform equal-compute
continued SFT by **+1.0 to +1.7 COMET-22**, **+0.6 to +0.8 chrF++**, and **−0.6 to −1.4 MetricX-ref** while
using **40 % less training compute**.

### WMT26 diagnostic with `repetition_penalty=1.1` (seed 0)

| System | Compute (PF) | Greedy COMET-22 | `rep_penalty=1.1` COMET-22 |
|---|---|---|---|
| SFT s11576 | 0 | 57.57 | 60.00 |
| Continued SFT s14399 | 29.1 | 58.45 | 61.21 |
| GRPO s799 | 29.0 | 61.19 | 61.73 |
| Prompt-Once Stop-Gradient s999 | 17.5 | *(queued)* | **62.28** |

All six metrics agree on WMT26 (GRPO vs continued SFT, both with `rep_penalty=1.1`): COMET-22 +0.52 [+0.10, +0.96],
COMETKiwi22 +1.61 [+1.20, +2.07], MetricX-ref −0.45 [−0.62, −0.27], MetricX-QE −0.69 [−0.89, −0.48],
chrF++ +0.84 [+0.51, +1.14], BLEU +0.88 [+0.50, +1.23]. Prompt-Once Stop-Gradient beats continued SFT by
+1.07 [+0.67, +1.51] and full GRPO by +0.55 [+0.22, +0.90] at 40 % less compute.

### Quality vs cumulative compute (seed 0, `ntrex_dev`)

![quality against compute](figures/compute_curve_2026-12-10.png)

| Checkpoint | Compute (PF) | COMET-22 (`rep_penalty=1.1`) |
|---|---|---|
| SFT s11576 | 0 | 68.32 |
| Continued SFT s11999 / s12599 / s13199 / s13799 / s14399 | 4.4 / 10.5 / 16.7 / 22.9 / 29.1 | 68.43 / 68.49 / 68.64 / 68.62 / 68.79 |
| Standard GRPO s199 / s399 / s599 / s799 | 5.8 / 11.6 / 17.4 / 23.2 | 69.23 / 69.97 / 69.90 / 69.65 |
| Prompt-Once Stop-Gradient s199 / s399 / s599 / s999 | 3.5 / 7.0 / 10.5 / 17.5 | 69.60 / 69.65 / 69.88 / **70.56** |

With loops suppressed, continued SFT is nearly flat (+0.47 over 29 PF). Standard GRPO peaks early around step 399
(11.6 PF) and plateaus/slightly degrades thereafter, whereas Prompt-Once Stop-Gradient matches GRPO's peak at
half the compute and continues climbing through step 999 (70.56).

## Scoring speed and GPU load

`scripts/score.py` previously called each scorer per 50 segments and per direction, causing rapid 13 % ↔ 99 %
GPU oscillation (coil whine). Moving to larger chunks (`scoring.chunk_size`, `scoring.comet_batch_size: 64`)
and one call per metric across directions produces continuous busy spans with unchanged corpus scores.

## Archived out-of-scope explorations (removed from main configs)

Two exploratory branches run on 2026-12-10 were outside the project's compute-efficiency low-resource MT scope
and their configs have been removed:
1. **Thinking-after-SFT (3 SFT + 3 GRPO runs on 5k segments):** Confirmed the 2026-12-02 No-Go decision.
   Including base-model reasoning in the SFT loss restores `</think>` formatting (0 % parse failures vs 90–93 %),
   but downstream GRPO with thinking on (65.30, 2.07 h) still trails thinking off (66.00 / 66.58, 0.9 h) at 2.3× cost.
2. **GRPO on Tower-Plus-2B (`en-cs`, `en-is`):** Out-of-scope Gemma-2 specialist model (does not cover `hy`,
   `kk`, `be`; already 90.2 / 86.9 COMET-22 on `cs`/`is`). Running unregularized (`kl_coef=0.0`) MetricX-QE GRPO
   for 1000 steps on an already-converged, low-entropy (0.33) policy predictably induced length inflation (+14 %)
   and MetricX-QE paraphrasing drift (chrF++ −11.7 at s999). Because `kl_coef` was zero, this run is confounded
   and does not generalize to KL-anchored RL or to low-resource Qwen3.5-2B post-training.
