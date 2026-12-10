# Experiment log, 2026-12-10

Runs of 2026-12-10 from 02:30, same server (RTX 4070 SUPER, 12 GB). Protocol as on 2026-12-09: reported on
`ntrex_dev` (1000 segments, 200 per direction, greedy), checkpoints chosen on `ntrex_val` chrF++; paired
bootstrap, 1000 resamples, 95 % interval; COMET-22 ×100. All runs here are single seed (seed 0); on
2026-12-09 the spread of GRPO over three seeds was 0.54 COMET-22.

## Summary

| Question | Result |
|---|---|
| #28 Which bad outputs does the rule gate catch, and which does the QE reward miss? | MetricX-QE gives a correct translation into the wrong target language as much reward as the right one, and a translation repeated twice *more*; the gate rejects 100 % and 83 % of those. It wrongly rejects 0.6 % of human references. |
| #28 GRPO without the gate | Not worse: +0.88 [+0.19, +1.61] COMET-22 over GRPO with the gate (same seed); the share of test outputs the gate would reject is the same (2.1 % vs 2.2 %). Within 1000 steps the policy did not learn the outputs the gate guards against. |
| #25 Why thinking mode breaks after SFT | Any SFT whose loss covers only the translation teaches the model to write the translation right after `<think>` and stop without `</think>` (90–93 % parse failures). Putting the model's reasoning in the context (masked) does not help; training on it (in the loss) does: 63.5 COMET-22 with thinking on. |
| #22 What does "prompt encoded once, without gradient" drop? | The gradient through the prompt has 30–33 % of the norm of the gradient through the translation and is orthogonal to it (cosine 0.00); the update direction changes by cosine 0.94–0.95. |
| #22 Is sharing the translation prefixes among the 8 samples worth it? | No: the 8 samples of a group share 5–7 % of their translation tokens, i.e. at most that much extra saving. |
| Baseline | Tower-Plus-2B beats NLLB-600M on en-cs and en-is by 5–6 COMET-22 but does not translate into hy, kk or be. |
| Scoring | `scripts/score.py` now runs each metric as one call (#43, #44); scores unchanged, the GPU no longer switches between full load and idle twice a second (that caused audible coil whine). |

## #28 Gate probe: synthetic bad outputs

For each of the 1000 `ntrex_dev` segments, six outputs were built from the human reference and scored with
the training reward (QE reward = 1 − MetricX-24-QE / 25) and the rule gate (`ops/2026-12-10/gate_probe.py`):

| Output | Gate rejects | Main gate reason | QE reward | QE reward ≥ that of the reference | COMET-22 |
|---|---|---|---|---|---|
| Human reference | 0.6 % | length ratio, wrong language (3 each) | 0.885 | – | 96.9 |
| English source copied | 100 % | copy of source | 0.009 | 0.1 % | 46.0 |
| Reference of another target language (hy→be, kk→be, be→kk, is→cs, cs→is) | 100 % | wrong language 800, wrong script 200 | **0.889** | **52.5 %** | 68.1 |
| First half of the reference | 84 % | length ratio | 0.396 | 0.4 % | 67.8 |
| Reference repeated twice | 83 % | length ratio | **0.927** | **73.2 %** | 86.8 |
| Half reference + second half of the English source | 42 % | wrong script, wrong language | 0.362 | 0.2 % | 57.5 |

Over the five bad types against the references the gate has precision 99.9 %, recall 81.9 %, F1 0.90.
Copying, truncating and leaving English in are already punished by the QE reward; the two cases it rewards
(wrong target language, repetition) are the ones the gate rejects. On real model outputs (85k eval
outputs of earlier runs) the gate rejected 4.4 %, mostly for length ratio; human references on
`ntrex_dev` are rejected at 0.8–1.9 % per direction.

## #28 GRPO without the gate

`configs/train/reward/no_gate.yaml` (PR #41): GRPO from SFT s11576 exactly as `rlfix_lr5e-6_v2`, but the
reward is the QE reward for every parsed output (`reward.gate: off`).

| Checkpoint | Δ COMET-22 | Δ chrF++ | Δ MetricX-QE (lower is better) | Δ COMETKiwi-22 | Gate would reject |
|---|---|---|---|---|---|
| GRPO with gate s799 (val-best) | – | – | – | – | 2.2 % |
| Without gate s899 (val-best) | **+0.88 [+0.19, +1.61]** | +0.26 [−0.15, +0.68] | −0.33 [−0.60, −0.09] | +0.58 [−0.04, +1.21] | 2.1 % |
| Without gate s999 | +0.76 [+0.06, +1.48] | +0.09 [−0.34, +0.52] | −0.36 [−0.62, −0.08] | +0.76 [+0.13, +1.42] | 2.3 % |

During training the share of rollouts the gate would have rejected went from 3–4 % to 8.5 % in the last 50
steps (mostly length ratio), with entropy rising from 1.1 to 1.7 and mean length from 40 to 66 tokens;
the test outputs do not show it. So in this setting (1000 steps, lr 5e-6) the gate has no measurable
effect, and the difference is within what a single seed can show.

## #25 Thinking mode after SFT

Background: Qwen3.5's thinking-off prompt is the thinking-on prompt followed by an empty
`\n</think>\n\n`, which is part of the prompt and never in the loss; "mask the think span" is therefore
already the case and changes nothing. Three SFT arms from the base model, 1000 steps on the same 5000
`wmt_train` segments (1000 per direction) for which the base model produced a reasoning with thinking on
(`configs/train/issue25/`, PRs #42, #45). The reasoning was produced with a 128-token budget, and every
one of them hit it and was closed by the budget-forcing sentence. Evaluation with the same 128-token budget.

| SFT target | Eval mode | COMET-22 | chrF++ | Parse failures | Gate passes | Δ COMET-22 vs plain SFT, thinking off |
|---|---|---|---|---|---|---|
| Reference only (plain SFT) | thinking off | 62.79 | 29.25 | 0 % | 90.4 % | – |
| Reference only (plain SFT) | thinking on | 4.88 | 2.05 | 89.5 % | 5.8 % | −57.91 |
| Base-model reasoning in context (masked) + reference | thinking off | 62.88 | 28.34 | 0 % | 90.0 % | +0.09 [−0.76, +1.03] |
| Base-model reasoning in context (masked) + reference | thinking on | 3.21 | 1.40 | 93.1 % | 3.9 % | −59.58 |
| Base-model reasoning in the loss + reference | thinking off | **64.46** | 29.29 | 0 % | 91.3 % | **+1.67 [+0.76, +2.64]** |
| Base-model reasoning in the loss + reference | thinking on | **63.48** | 29.01 | 0 % | 88.9 % | +0.69 [−0.27, +1.59] |
| Base model, no SFT | thinking on | 56.24 | 26.10 | 0 % | 76.6 % | −6.55 |

With thinking on, the two arms whose loss covers only the translation write the translation as the first
thing after `<think>` and end without `</think>`, so the parser finds no answer. Putting the reasoning in
the context changes what the model sees, not what it is trained to write first. Training on the reasoning
(self-distillation of the base model's reasoning) keeps thinking on usable and, with thinking off, is also
1.7 COMET-22 better than plain SFT on the same segments. GRPO with thinking on vs off from this SFT is
running (`configs/train/issue25/grpo_{think,nothink}.yaml`, PR #46).

## #22 Gradient through the prompt

`ops/2026-12-10/grad_decomp.py`: for 40 GRPO groups (1 source × 8 samples, rewards not all equal) the
first-epoch policy-gradient was computed twice, with the prompt in the graph and with the prompt encoded
once without gradient (`algorithm.shared_prefix: true`).

| Adapter | ‖prompt-path gradient‖ / ‖translation-path gradient‖ | cosine(prompt path, translation path) | cosine(full, prompt without gradient) |
|---|---|---|---|
| SFT s11576 | 0.30 (0.23–0.45) | 0.004 | 0.953 (0.89–0.97) |
| GRPO s799 | 0.33 (0.23–0.44) | 0.002 | 0.942 (0.90–0.97) |

The prompt-path part is not small, and it is orthogonal to the rest, so "prompt encoded once, without
gradient" is a different update, not a slightly noisier one. On 2026-12-09 it was nevertheless
+0.48 [+0.08, +0.91] COMET-22 better than GRPO at 40 % less compute; dropping this part acts like a
restriction of the update, not like a loss of signal. Lossless prompt sharing (Prefix Grouper,
arXiv 2506.05433; also measured on the `huaq` branch) keeps this gradient and gives exactly GRPO.

## #22 Shared translation prefixes

200 training sources × 8 samples at temperature 0.9: the share of translation tokens that lie in a prefix
shared by several samples of the group is 5.3 % from SFT s11576 and 7.4 % from GRPO s599; the prefix shared
by all eight is 0.5 and 1.1 tokens on average. Tree-structured sharing of the translations (Tree Training,
arXiv 2511.00413) would save at most about that much of the update compute, against 40 % for sharing the
prompt. The `huaq` branch measures the same: 55.9 % saving with prompt sharing, 60.2 % with prompt and
translation sharing.

## Compute and time of one GRPO run

From the training logs of GRPO (3 seeds) and "prompt encoded once, without gradient":

| Run | MetricX scoring, % of PF | Generation, % of PF | Update, % of PF | Generation, % of time | Update, % of time |
|---|---|---|---|---|---|
| GRPO | 4.6 % | 12 % | 83 % | 54 % | 39 % |
| Prompt encoded once, without gradient | 7.6 % | 20 % | 73 % | 61 % | – |

Prompt sharing cuts PF by 40 % but wall time only by 16 % (0.88 → 0.74 h), because more than half of the
time is generation, which it does not touch. Scoring is 1 % of the time.

## Baseline: Tower-Plus-2B

`ops/2026-12-10/llm_mt_eval.py`, Tower+ prompt, greedy.

| System | All | be | cs | hy | is | kk | Gate passes |
|---|---|---|---|---|---|---|---|
| NLLB-600M | 83.46 | 81.9 | 85.3 | 84.4 | 80.6 | 85.0 | 97.7 % |
| Tower-Plus-2B | 75.28 | 65.2 | **90.3** | 63.7 | **87.1** | 70.1 | 45.6 % |
| GRPO with gate s799 | 69.71 | 69.7 | 74.8 | 67.9 | 62.3 | 73.8 | 97.8 % |

Tower-Plus-2B writes Armenian in the wrong script (199/200) and Kazakh and Belarusian mostly in another
language (200/200, 136/200); on Czech and Icelandic it is 5–6 COMET-22 above NLLB-600M.

## Scoring speed and GPU load

`scripts/score.py` called each scorer per 50 segments and per direction; every COMET `predict()` call
rebuilds its trainer, so the GPU switched between ~13 % and 99 % load about twice a second, which made the
card's coils whine. `scoring.chunk_size` and `scoring.comet_batch_size` in the env config (#43) and one
call per metric across directions (#44) make each metric one continuous busy span. Re-scoring 1000 outputs:
chrF++, COMET-22 and COMETKiwi-22 identical, MetricX mean per-segment difference 0.016 (bf16 batching),
corpus means unchanged to three decimals. GRPO training itself still alternates generation and update every
few seconds; only a power limit changes that.
