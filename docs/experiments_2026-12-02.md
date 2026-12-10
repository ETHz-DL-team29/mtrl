# Experiment log, 2026-12-02

Everything run on 2026-12-02 (LinuxServer, RTX 4070 SUPER 12 GB, main at 3ad6895 unless noted),
with results and what they decide. All evaluations use the same segments unless noted:
`ntrex_dev`, the first 200 per direction of en-hy / en-kk / en-be / en-is / en-cs (1000 total),
greedy decoding, scored with `scripts/score.py` (gate, MetricX-24 QE / ref, COMET-22,
COMETKiwi22, sentence chrF++). Outputs: `runs/<name>/eval/` on the server and synced to the
local checkout (git-ignored).

![Pipeline and status](figures/pipeline_status.png)

## Summary

| # | Experiment | Result | Decision |
|---|---|---|---|
| 1 | Initial SFT / RL baseline review | GRPO s599 beats SFT on COMET (0.658 vs 0.637) but not on chrF++, checkpoint chosen on the report split | Initial run is not yet evidence; re-evaluate all checkpoints (val select, dev report) |
| 2 | Reasoning budget smoke test (PR #16) | truncation 0.31 → 0.06; every capped sample switches to the translation after the closing phrase | PR #16 works |
| 3 | #11: base model, thinking off vs 128 / 256 budget | thinking loses 6.5 / 7.3 COMET-22, 3.2× / 5.0× the tokens; all 5 languages, CIs exclude 0 | **No-Go** for thinking |
| 4 | #11 follow-up: natural reasoning length | 0 / 100 close `</think>` within 4096 tokens; ≥ 58× the tokens; −15.1 COMET-22 | full reasoning unaffordable and worse |
| 5 | SFT + thinking | 89 % of outputs skip reasoning and never close `</think>` (parse failure) | SFT on parallel data removes the thinking behaviour |
| 6 | Icelandic probe (vLLM chat) | reads Icelandic well, writes it badly (invented words, no inflection); thinking corrupts facts it knows | the base model's bottleneck is knowledge, not reasoning |
| 7 | NLLB-200 reference | 600M 0.835, 1.3B 0.859 COMET-22 vs Qwen base 0.627 | the languages and test set are not hard; Qwen3.5-2B is weak on them |
| 8 | Index-Translate-2B (Qwen3.5-based, bilibili) | 0.836 COMET-22, gate 0.994 | a 2B Qwen3.5 can translate these well after heavy mid-training |
| 9 | SFT curves (exp1_sft) | val still improving at 2500 steps (0.2 epoch); lr 1e-4 constant, every step clipped | SFT baseline is undertrained and untuned: sweep lr |

All systems on the same 1000 segments (means over scored segments; sentence chrF++):

| System | COMET-22 | COMETKiwi22 | MetricX-ref ↓ | chrF++ | Gate | Truncated | Reasoning tok | Translation tok |
|---|---|---|---|---|---|---|---|---|
| Qwen3.5-2B base, thinking off (`exp1_base`) | 0.6275 | 0.6183 | 14.31 | 28.79 | 0.896 | 0.078 | 0 | 73.8 |
| base, thinking 128 (`think_base_short128`) | 0.5624 | 0.5693 | 15.58 | 26.10 | 0.766 | 0.209 | 146.0 | 90.8 |
| base, thinking 256 (`think_base_long256`) | 0.5546 | 0.5662 | 15.65 | 25.75 | 0.738 | 0.231 | 273.9 | 93.7 |
| base, thinking 4096, sampled, 100 seg (`think_natural`) | 0.5088 | 0.5271 | 19.08 | 21.86 | 0.810 | 0.080 | 4114.1 | 89.7 |
| SFT step 2499, thinking off (`exp1_sft`) | 0.6367 | 0.6301 | 13.86 | 30.30 | 0.897 | 0.075 | 0 | 68.7 |
| SFT step 2499, thinking 128 (`sft_think_short128`) | 0.3820* | 0.4198* | 20.18* | 16.21* | 0.042 | 0.063 | 57.2 | 19.9 |
| GRPO step 599, thinking off (`exp1_grpo_s599`, Gemini's table) | 0.6575 | – | – | 29.69† | 0.969 | 0.017 | 0 | – |
| NLLB-200 distilled 600M, beam 4 (`nllb_600m`) | 0.8346 | 0.8119 | 5.73 | 44.69 | 0.977 | 0.001 | 0 | 39.9 |
| NLLB-200 distilled 1.3B, beam 4 (`nllb_1.3b`) | 0.8590 | 0.8273 | 4.69 | 47.20 | 0.987 | 0 | 0 | 40.1 |
| Index-Translate-2B, greedy (`index_translate_2b`) | 0.8359 | 0.8104 | 5.87 | 42.09 | 0.994 | 0.001 | 0 | 61.1 |

\* only the 107 / 1000 segments that parsed; the other 893 have no translation.
† corpus chrF++ from Gemini's summary, not recomputed here.

## 1. Initial SFT / RL baseline review

Gemini's v0 table (ntrex_dev, 1000 segments): base 0.6275 COMET-22; SFT (2500 steps, 25.96 PF)
0.6367; GRPO s199 (6.72 PF) 0.6315, s599 (20.15 PF) 0.6575 with chrF++ 29.69, gate 0.969,
truncation 0.017; GRPO s999 (34.42 PF) 0.6288; DAPO s999 (32.39 PF) 0.5848. Wall clock on the
4070S: GRPO 1.2 h, DAPO 1.2 h, SFT 0.8 h.

Problems found:

1. The GRPO checkpoint was selected on `ntrex_dev` and reported on `ntrex_dev`, and compared
   with SFT's last checkpoint rather than at equal FLOPs.
2. MetricX-QE is the training reward; chrF++ (not optimised) is lower for s599 (29.69) than
   for SFT (30.47) and GRPO s199 (30.83).
3. Gate pass 0.896 → 0.969 and truncation 0.078 → 0.017: much of the gain may be "fails less"
   rather than "translates better"; needs the both-pass comparison.
4. 200 segments per direction: per-language differences of 0.3–2 COMET need paired bootstrap.
5. The s999 drop and the DAPO collapse are attributed to B=1 noise without evidence.

Next: re-evaluate every checkpoint on `ntrex_val` (select) and `ntrex_dev` (report) with
cumulative FLOPs, then paired bootstrap and both-pass analysis. Not run yet (paused in favour
of #11).

## 2. Reasoning budget smoke test (PR #16)

`python scripts/train.py configs/train/quick_rl_think.yaml` plus `eval_adapter.py`, budget 64,
`max_new_tokens` 256, en-is / en-kk, 8 eval segments each. Truncation 0.3125 → 0.0625;
gate 0.9375; `reasoning_capped` 16 / 16; all 16 continue with a target-language translation
after `Considering the limited time, I have to give the translation now.\n</think>\n\n`. Per
step `n_gen_tokens − n_update_tokens = 136 = 8 × 17`: the 17 forced tokens are excluded from
the update.

## 3. #11: does thinking help the base model?

Base Qwen3.5-2B, no training, `eval_adapter.py --base`, thinking on with
`max_reasoning_tokens` 128 (`max_new_tokens` 384) and 256 (512), against `exp1_base`
(thinking off). Server configs `runs/think_short128.yaml`, `runs/think_long256.yaml`
(inherit `_base_rl.yaml`, `thinking: true`, eval budget as above).

Paired bootstrap 95 % CI, COMET-22 × 100, thinking minus off:

| | All segments | Both gate-pass and stopped |
|---|---|---|
| short128 | −6.51 [−7.64, −5.38] | −2.30 [−3.23, −1.34] (n = 688) |
| long256 | −7.29 [−8.43, −6.14] | −2.73 [−3.71, −1.74] (n = 671) |

Per direction (all segments), short128: be −4.70, cs −3.08, hy −7.29, is −5.84, kk −11.64;
long256: be −5.45, cs −3.04, hy −9.97, is −5.82, kk −12.17. Every interval excludes 0.

- About two thirds of the loss is more failures (truncation 0.08 → 0.21, gate 0.90 → 0.77,
  mostly translation-side repetition loops); one third is worse translations among outputs that
  both pass.
- Every sample hits the budget (2000 / 2000). The reasoning is mostly the template
  "Thinking Process → Analyze the Request → Analyze the Source Text …"; about 15 % of long256
  samples reach a draft.
- Cost: 3.2× (128) and 5.0× (256) the generated tokens of thinking off.

## 4. #11 follow-up: how long would it think?

PR #17 (`eval.sampling`, branch `feat/eval-sampling`), config
`configs/train/issue11/think_natural.yaml`: base model, thinking on, budget 4096
(`max_new_tokens` 4608), sampled with the model card's thinking settings (T = 1.0, top_p 0.95,
top_k 20; its presence_penalty 1.5 has no transformers equivalent), 20 per direction.

    python scripts/eval_adapter.py configs/train/issue11/think_natural.yaml --base --name think_natural

- 0 / 100 close `</think>` within 4096 tokens (median reasoning 4114 tokens, i.e. the budget);
  cost ≥ 58× thinking off (a lower bound).
- COMET-22 −15.1 against `exp1_base` on the same 100 segments, CI [−18.3, −11.9]; all five
  directions lower. (Sampled vs greedy, so the quality gap is indicative only.)
- 37 % of samples repeat one line ≥ 5 times in the second half of the reasoning. The rest
  is second-guessing vocabulary it does not know: Icelandic month names written as a wrong
  table several times, invented Kazakh words for "Sunday" and "North Macedonia", a dozen
  guesses for "AM" in Armenian.

## 5. SFT, then thinking

`exp1_sft` step_002499 adapter, thinking on, budget 128 (server config
`runs/_ops/2026-12-02/sft_think_short128.yaml`: `base: configs/train/exp1/sft.yaml`, `thinking: true`,
`eval: {max_new_tokens: 384, max_reasoning_tokens: 128}`).

    python scripts/eval_adapter.py runs/_ops/2026-12-02/sft_think_short128.yaml --adapter runs/exp1_sft/ckpt/step_002499/adapter --name sft_think_short128

- 893 / 1000 outputs write the translation straight after `<think>` and stop without
  `</think>`: parse failure. 107 hit the budget, mostly with target-language repetition as
  "reasoning". Gate pass 0.042.
- SFT on (source, reference) pairs is trained with thinking off, so the model learns to answer
  at once; with thinking on it still does, inside the think block. "SFT warm-up, then RL with
  thinking" needs SFT data with reasoning traces, which we do not have.

## 6. Icelandic probe

`scripts/pilots/probe_icelandic.py` (vLLM 0.32, greedy, 12 prompts, thinking off and on;
outputs in `runs/probe_is/probe_is_out.json`).

| Probe | Thinking off | Correct |
|---|---|---|
| is→en sentence | right except *sund* (swimming) → "beach" | – |
| 12 months, asked in Icelandic | first 7 right, then invented (Auðn, Gústav, Sokk, Túli, Júni) | ágúst … desember |
| "June", one word | Júní (right) | júní |
| weekdays | Mon / Tue / Thu right, others invented (Tíðardagur, Fjórðjudagur), then loops | miðvikudagur, föstudagur, … |
| decline *hestur* | "Hestur" for all four cases | hestur, hest, hesti, hests |
| en→is "My grandmother lives in a small house near the sea …" | grandmother → "my mother", near the sea → "in the lower part of the nation", drink → "pull" | Amma mín býr í litlu húsi við sjóinn … |
| Icelandic parliament / Welsh Parliament | Alþingi (right); Welsh Parliament invented as "Cynog" | velska þingið |

With thinking on, the months come out as "Jánur, Fekur, Maður" (it knew the first seven
without thinking), and no reasoning closes within 1500 tokens. Reading is fine; writing lacks
long-tail vocabulary and all inflection; reasoning corrupts what it does know.

## 7. NLLB-200 reference

`scripts/pilots/nllb_baseline.py` (PR #18, branch `feat/nllb-baseline`), beam 4, outputs in the
`eval_adapter.py` layout.

| COMET-22 | be | cs | hy | is | kk | all |
|---|---|---|---|---|---|---|
| Qwen3.5-2B base | 0.621 | 0.750 | 0.591 | 0.517 | 0.658 | 0.627 |
| Qwen3.5-2B SFT | 0.649 | 0.742 | 0.616 | 0.513 | 0.664 | 0.637 |
| NLLB 600M | 0.819 | 0.853 | 0.844 | 0.806 | 0.850 | 0.835 |
| NLLB 1.3B | 0.852 | 0.876 | 0.871 | 0.823 | 0.872 | 0.859 |

NLLB 1.3B minus Qwen base, paired: +23.15 [+22.07, +24.18]; per direction be +23.1, cs +12.6,
hy +28.0, is +30.7, kk +21.4. MetricX-ref and chrF++ agree.

## 8. Index-Translate-2B

`IndexTeam/Index-Translate-2B` (Apache-2.0; Qwen3.5-based; 167.77B-token multilingual
mid-training, specialist SFT + RL with XCOMET-XXL reward, parameter interpolation,
multi-teacher on-policy distillation; arXiv 2609.40181). `scripts/pilots/index_translate.py`:
the model card's prompt (`请将以下英语文本翻译为{冰岛语…}，直接输出翻译结果，不要进行任何解释。`), greedy,
thinking off, `max_tokens` 1024; vLLM needs `enforce_eager=True` and
`limit_mm_per_prompt={"image": 0, "video": 0}` on the 12 GB card.

| COMET-22 | be | cs | hy | is | kk | all | gate |
|---|---|---|---|---|---|---|---|
| Index-Translate-2B | 0.828 | 0.880 | 0.829 | 0.786 | 0.855 | 0.836 | 0.994 |

Paired: +20.84 [+19.81, +21.90] over Qwen base (be +20.8, cs +12.9, hy +23.8, is +26.9,
kk +19.7); −2.31 [−2.90, −1.72] against NLLB 1.3B (cs +0.4, n.s.).

From the technical report (part of these numbers came from a summary of the paper, not checked
against its tables): mid-training gives the large step (2B translation dev score 0.702 → 0.790;
61 non-core languages 0.517 → 0.657 with 100+-language coverage); SFT → RL adds +2.4 FLORES
COMET-22 on low-resource languages (9B); MOPD mainly halves off-target outputs (4.2 % → 2.2 %)
and trades off other skills. Mid-training compute ≈ $6 \times 2\cdot10^{9} \times 1.68\cdot10^{11}
\approx 2\cdot10^{21}$ FLOPs, about $10^{5}$ times our single-GPU RL budget. NTREX is not mentioned
in their decontamination; it may be in their training data.

Index-Translate shares Qwen3.5's tokenizer, so logit-level on-policy distillation from it into
our Qwen3.5-2B is technically possible (an option for the project, not decided).

## 9. SFT curves

![exp1_sft curves](figures/exp1_sft_curves.png)

`exp1_sft`: LoRA r16 all layers, lr 1e-4 constant (no warmup or decay), batch 1 × grad_accum 8,
2500 steps = 20k of 100k training pairs (0.2 epoch, seeded shuffle of the full set), 0.8 h.

- Training loss (EMA) 1.45 → 1.30 over 2500 steps.
- Validation (`ntrex_val`, 40 per direction, noisy): chrF++ 27.7 → 31.3, MetricX-ref
  15.3 → 13.9, gate 0.87 → 0.91; still improving at the last step, no overfitting.
- Mean grad norm over the last 200 steps 3.2 against `grad_clip` 1.0: every update is clipped.

The equal-FLOPs budget (22.5 PF, set as "1000 RL steps" in the proposal) limits SFT to 0.2
epoch; lr was never tuned (nor RL's 2e-5). Proposed: lr sweep for SFT (1e-4 / 3e-4 / 1e-3,
1000 steps each, ≈ 25 min each) and RL, then extend SFT to about one epoch (≈ 110 PF;
SFT ≈ 4 h, GRPO / DAPO ≈ 6 h each). With a constant lr and dense checkpoints, a long run's
early checkpoints are the short-budget results.

## Open decisions

1. **#6 and #7 lost their premise.** #6 cuts B_back by encoding the reasoning prefix without
   gradient; #7 shares reasoning prefixes across a group. Both need thinking. Candidate
   replacements with thinking off: rollout down-sampling before the update (e.g. keep the
   max-variance half of each group), LoRA on upper layers only (backward stops at the lowest
   adapted layer), `ppo_epochs` 1 vs 2; token masks from results/ym as a learning-signal
   ablation (they do not cut FLOPs).
2. **Thinking RL was never trained.** #11's No-Go is an inference-time result plus a cost
   argument. A direct test is one GRPO run with thinking on (budget 64–128) at v0's budget,
   ≈ 4–6 h.
3. **Second starting point.** Index-Translate-2B as an RL / distillation starting point or
   teacher, next to the base model.
4. **Budget.** Server time to the end of the project (~35 days) is ≈ 840 GPU hours; the first
   report is in 2–3 weeks. A ~110 PF SFT baseline + ~29 PF RL runs fit easily.

## Files

| What | Where |
|---|---|
| Eval outputs | `runs/{exp1_base, think_base_short128, think_base_long256, think_natural, exp1_sft, sft_think_short128, nllb_600m, nllb_1.3b, index_translate_2b}/eval/` (local and server) |
| Icelandic probe | `runs/probe_is/` |
| SFT logs | `runs/exp1_sft/{train_log, val_log}.jsonl`, `config.resolved.yaml` |
| Server-only configs | `~/mtrl/runs/{think_short128, think_long256}.yaml` (Gemini), `~/mtrl/runs/_ops/2026-12-02/sft_think_short128.yaml` |
| Code | PR #17 (`eval.sampling`, `configs/train/issue11/think_natural.yaml`), PR #18 (`scripts/pilots/nllb_baseline.py`, Colab notebook), `scripts/pilots/{index_translate, probe_icelandic}.py` |
| Figures | `docs/figures/pipeline_status.png`, `docs/figures/exp1_sft_curves.png` |
