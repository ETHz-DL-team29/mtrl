# Post-training framework: port of results/ym into main

How the training code of `results/ym` became components of this framework, what was
verified, and the first (FLORES+) exploration. Usage: [training.md](training.md). Data and
language choice: [data.md](data.md), [language_selection.md](language_selection.md).

## 0. Starting point

| | main (before) | results/ym |
|---|---|---|
| Role | clean framework, zero-shot evaluation only | minimal scripts, ~80 post-training runs |
| Training code | placeholders in `src/mtrl/train/` | DAPO/GRPO, SFT, LoRA scopes, 8 token masks |
| Configs | YAML, experiment and hardware separated, validated | JSON turned into CLI arguments |
| Data | WMT26 test | `data/train.jsonl`, `val.jsonl` (source not committed; per Yiming, FLORES+ where WMT26 had no reference) |
| Gate | empty / copy / fastText language / length | empty / word ratio / script / `lang_gate` (file missing) |

Goal: keep main's framework and conventions and turn ym's training logic into components,
so that a new post-training method is one YAML or one registered function.

## 1. Modules

| Module | Content | From results/ym |
|---|---|---|
| `common/train_config.py` | training configs: `base:` inheritance (shared with env configs), per-method validation, no key clashes with env configs | JSON → CLI in `run_*.sh` |
| `configs/train/` | `_common`, `_base_rl`, `_base_sft`, `quick_*` smoke tests, `ym/` presets | `train/configs/*.json` |
| `generation/hf_generate.py` | group sampling (tokens, valid positions, translation boundary in thinking mode) and greedy decoding, standard `Rollout` records | `nightlib.rollout`, `generate_greedy` |
| `scoring/server.py`, `client.py` | MetricX HTTP service in the scoring env, using main's verified `metrics.py`; batch halved on OOM; one service per process on a free port; returns MetricX token counts | `metricx_server.py`, `score_items` |
| `scoring/reward.py`, `rule_gate.py` | batched gate + MetricX + reward; `wrong_script` rule; languages without a lid.176 label only reject English; `ym_gate` compatibility mode | `reward_and_gate`, `gate.py` |
| `train/policy.py` | text-only model; LoRA on all / attn / mlp modules and selected layers (`all` by default) | `build_targets`, `make_model` |
| `train/advantage.py`, `losses.py` | group-standardised advantages; clipped surrogate with asymmetric clip, token (DAPO) or sequence (GRPO) aggregation, optional k3 KL | loss part of `run_dapo.py` |
| `train/masks.py` | mask registry: full, randpos, semi, block, vocab, content, highent, lowent, translation, translation_q | mask branches of `run_dapo.py` |
| `train/rl.py`, `sft.py`, `common.py` | the two trainers; shared loading, resume, validation, loss scaling, FLOPs accounting | `run_dapo.py`, `sft.py` |
| `train/checkpoint.py` | PEFT adapter + optimizer / RNG / loss-scaler state, atomic, last N kept | `save_ckpt` |
| `train/evaluate.py`, `scripts/eval_adapter.py`, `compare_runs.py` | light evaluation (chrF++, reference MetricX, QE on all outputs, both gates, truncation) and comparison table; outputs also as `Rollout` records for `scripts/score.py` (COMET-22, COMETKiwi22) | `eval_suite.py` |
| `scripts/convert_ym_ckpt.py` | ym's `latest.pt` → PEFT adapter (key prefix rewritten) | – |
| `scripts/check_rollout_logprobs.py` | checks that sampling and the training forward agree on token log-probs | – |

## 2. Design decisions

1. **Honest algorithm names.** ym's "DAPO" updates once per rollout batch, so the importance
   ratio is exactly 1 and the clip never acts. `ppo_epochs: 1` (default) reproduces that (a
   unit test shows the gradient equals ym's loss element-wise); with `ppo_epochs > 1` the old
   log-probs come from an extra forward and the clip is active.
2. **GRPO and DAPO are both expressible.** `loss_agg: token` (DAPO) or `sequence` (GRPO), both
   normalised by one count per step so that micro-batching never changes the objective;
   `kl_coef > 0` adds GRPO's KL to the base model (k3 estimator, LoRA adapter disabled for the
   reference); `zero_var_retries` is DAPO's dynamic sampling, and zero-variance groups are
   dropped from the update (the batch is not refilled).
3. **The reward is MetricX-QE**, as in the proposal. `reward.mode: ref` exists only to
   reproduce `results/ym` and for ablations: the proposal never trains on reference MetricX.
4. **FLOPs follow the proposal's budgets.** $B_{\text{test}}$: forward FLOPs of every rollout
   attempt plus MetricX on its own input tokens. $B_{\text{back}}$: $6N$ per executed token
   (prompt + completion; with LoRA, $2N$ forward + $2N$ checkpointing recompute + $2N$
   activation backward), plus $2N$ per token of each extra no-grad forward. SFT counts the same
   way.
5. **One evaluation path everywhere.** Greedy HF decoding (the cluster has no vLLM); in-training
   validation stays light, full metrics run in the scoring env on the same outputs.
6. **Two processes share one GPU.** Training in the `mtrl` env, MetricX in `mtrl-score`, over
   HTTP. The trainer frees cached memory after each step; the service halves its batch on OOM.
   Each process starts its own service on a free port (a fixed port could reach another job's
   service on a shared node).
7. **fp16 gets loss scaling.** The 1080 Ti and T4 have no bf16; a `GradScaler` is active only for
   `dtype: fp16`.
8. **lid.176 does not know Ligurian or Ladin** (on FLORES+ dev: lij → it/fr/ro/pms, lld →
   es/pt/rm/it). For such languages (`fasttext: null`) the gate only rejects English output.

## 3. Verification

| Check | Result |
|---|---|
| Unit tests (CPU + torch) | pass on the server: config inheritance and validation, LoRA target counts (attn 114 / mlp 72 / all 186, as in ym's report), advantages, loss gradient equal to ym's, clipping, micro-batch invariance of both aggregations, k3 KL, masks (incl. translation boundary), data cleaning and decontamination, ym checkpoint key rewrite |
| RL / SFT smoke tests | rollout → reward → update → checkpoint → validation; resume from a checkpoint |
| ym checkpoint conversion | adapter → ym format → adapter is bit-identical |
| Log-prob consistency | sampling vs training forward: mean absolute difference 0.03 (bf16: recurrent vs parallel computation), 0.028 with left padding at B = 3 |
| Shared GPU | the first exploration batch hit an OOM in the scorer during validation, caused by memory cached by the trainer; fixed by releasing the cache after each step, `expandable_segments` and batch halving in the service |

## 4. First exploration (2026-11-22, historical)

**Setting, superseded:** FLORES+ dev for training (en-is / en-lij / en-lld, 997 sentences each),
FLORES+ devtest (first 200 per direction) for evaluation, Qwen3.5-0.8B, single seed. The data
and directions have since changed (data.md), and FLORES+ is excluded from results by the
proposal; the numbers below are kept as the record of what was learnt.

| System | Config | chrF++ ↑ | Reference MetricX ↓ | QE ↓ | Gate pass | Truncated |
|---|---|---|---|---|---|---|
| base | zero-shot | 16.3 | 17.4 | 16.6 | 53% | 33% |
| SFT | ym sft_full settings, LoRA all, 1000 steps | 31.4 | 14.9 | 13.4 | 93% | 7% |
| RL, reference reward | ym wide_all_ref settings, LoRA attn, 1000 steps | 26.1 | 11.0 | 8.5 | 93% | 1% |
| RL, QE reward | ym long_attn settings, LoRA attn, 1000 steps | 21.6 | 10.1 | 6.8 | 84% | 7% |
| SFT → RL, reference reward | 500 steps from the SFT adapter | 31.7 | 12.6 | 11.5 | 97% | 1% |

What it showed:

1. **MetricX cannot tell Ligurian or Ladin from Italian, and RL from the base model collapses
   into Italian.** Share of outputs closer (sentence chrF++) to the FLORES+ Italian reference
   than to the target reference (`scripts/pilots/check_language_drift.py`): base 71% / 65%
   (lij / lld), SFT 4% / 3%, RL with reference reward 94% / 98%, RL with QE reward 96% / 100%,
   SFT → RL 27% / 13%. For comparison, the human lij / lld references score only 28.5 / 25.1
   chrF++ against the Italian one. RL outputs plain Italian ("Siminoff ha dichiarato che le
   vendite sono aumentate…") and MetricX-QE scores it 1.5 (0 is best). This is why the RL
   systems lead on MetricX but trail SFT on chrF++, and probably much of why ym saw "QE keeps
   falling while chrF stalls".
2. **The QE reward also degenerates into Icelandic gibberish** ("viðjanjanjanjanjanju…", QE
   14.3, better than normal translations); 80 / 200 Icelandic outputs of that model fail the
   language check. Its validation chrF peaked at step 200 (27.5) and fell to 22.3.
3. **SFT → RL was the best combination, but it trained on the reference reward,** which the
   proposal rules out, so it does not carry over as a recommendation. With the QE reward the
   question is open. Even here Italian drift grew from 4% to 27% (lij) within 500 steps.
4. **The base model's main failure is not stopping:** 33% of greedy outputs are truncated, 77%
   of their words repeated ("að vera að vera að vera…"). SFT and RL both largely fix this
   (0–7%).

Consequences, already applied: directions whose output can drift into a related bigger
language that the gate cannot catch were dropped (lij, lld, sme, arz; language_selection.md).
A language-faithfulness term in the reward would be needed to bring such directions back.

## 5. Open

- [ ] Test the D-INFK cluster env (1080 Ti, fp16; no install recipe yet) and the Colab A100 / T4 envs.
- [ ] Convert ym's checkpoints (`/work/courses/dl/team-29/w_night-exp/ckpt/`) with `convert_ym_ckpt.py` and evaluate them next to new runs.
- [ ] Speed: `causal_conv1d`, `prompts_per_step > 1`, vLLM rollouts.
- [ ] Reasoning prefix encoded without gradient (real $B_{\text{back}}$ savings) and prefix reuse (`train/prefixes.py`): separate PR; Qwen3.5's linear-attention layers need their recurrent and conv states carried across the gradient boundary.
- [ ] Final WMT26 test evaluation (document-level inputs; length handling to decide).
