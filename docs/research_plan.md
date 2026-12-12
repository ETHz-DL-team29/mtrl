# Core Research Direction and Experiment Plan

This document locks the project's research scope, terminology (no arbitrary experiment aliases or letter codes),
verified results, and minimal remaining experiments before final reporting.

## 1. Core Research Question

**Can we push the compute-quality Pareto frontier of group-relative RL (GRPO / DAPO) for low-resource
English-to-xx machine translation on a small language model (`Qwen3.5-2B`, single 12 GB GPU) using a fixed,
reference-free quality-estimation reward (`rule_gate × (1 - MetricX-24-QE / 25)`)?**

We evaluate every method on two core metrics relative to Supervised Fine-Tuning (SFT):

- **Equal-compute quality gain ($\Delta P$):** Does RL outperform spending the exact same training FLOPs on
  continued SFT?
- **Compute efficiency ($\eta$):** Quality gain per PFLOP of additional training compute ($B = B_{\text{test}} + B_{\text{back}}$)
  after the shared 1-epoch SFT starting point (`step_011576`, 119 PF).

**What this project is NOT claiming:** We do not aim to match dedicated multi-billion-token continued-pretraining
MT models (e.g., NLLB-1.3B, Index-Translate-2B, or WMT26 14B/frontier systems) in absolute quality from a single
12 GB GPU. Our contribution is **relative post-training efficiency and mechanistic failure analysis** under a
fixed small-compute budget.

## 2. Canonical Method Names (No Aliases)

All configs, code, figures, and reports must use full, self-explanatory method names (standard method
abbreviations such as `SFT`, `GRPO`, `DAPO`, `PODS`, `PPO`, `KL`, `QE` are fine; arbitrary aliases such as
`Exp I/II`, `candidate A/B/C`, or `A + C` are forbidden):

| Method Name | Config | Key Mechanism |
|---|---|---|
| **SFT (1 epoch)** | `configs/train/baselines/sft.yaml` | LoRA SFT on 100k clean human pairs (5 directions × 20k), lr `1e-4`; shared RL anchor (`step_011576`) |
| **Continued SFT** | `configs/train/baselines/sft_continued.yaml` | Resumes SFT from `step_011576` to match RL compute (+10.5 PF and +29.1 PF) |
| **GRPO from base / DAPO from base** | `configs/train/baselines/{grpo,dapo}_from_base.yaml` | Direct RL without SFT warm-up (`lr 5e-6`, `G=8`, 2 PPO epochs) |
| **Standard GRPO / Standard DAPO** | `configs/train/baselines/{grpo,dapo}_from_sft.yaml` | Full-compute RL from 1-epoch SFT (`G=8`, 2 PPO epochs, `lr 5e-6`, ~29.0 PF) |
| **GRPO + Prompt-Once Stop-Gradient** | `configs/train/efficiency/grpo_prompt_stopgrad.yaml` | Encodes the shared prompt once per group under `no_grad` (`shared_prefix: true`), cutting ~40 % RL compute |
| **GRPO + PODS** | `configs/train/efficiency/grpo_pods4.yaml` | Generates and scores `group` rollouts per prompt, then updates only on the `update_rollouts` of them with the largest reward variance (half highest, half lowest reward); with 4 of 8 it cuts ~41 % RL compute |
| **GRPO + Single PPO Epoch** | `configs/train/efficiency/grpo_ppo1.yaml` | On-policy single epoch (`ppo_epochs: 1`, no old-logprob forward), cutting ~48 % RL compute |
| **GRPO + Single PPO Epoch + PODS** | `configs/train/efficiency/grpo_ppo1_pods4.yaml` | Combines `ppo_epochs: 1` and `update_rollouts: 4`, cutting ~65 % RL compute |
| **GRPO + Prompt-Once Stop-Gradient + PODS** | `configs/train/efficiency/grpo_prompt_stopgrad_pods4.yaml` | Combines `shared_prefix: true` and `update_rollouts: 4` while keeping 2 PPO epochs, cutting 60 % RL compute |
| **GRPO + Random Down-Sampling** (control) | `configs/train/ablations/grpo_random4.yaml` | Control for PODS: keeps the same number of rollouts, drawn uniformly at random (`update_selection: random`), at nearly the same compute (16.7 vs 17.0 PF) |
| **GRPO + Lossless Translation Prefix Reuse** | `configs/train/efficiency/grpo_translation_prefix.yaml` | Lossless tree-packed prompt + translation prefix sharing on Qwen3.5 full-attention + MLP layers (`translation_prefix: true`) |

*Rollout counts are configuration, not part of a method name: `algorithm.group` rollouts are generated per prompt and `algorithm.update_rollouts` of them are updated. All down-sampling runs here use 8 and 4.*

*(Note: historical configs for completed runs preserve their original on-disk `run_name` such as `exp1_sft` or `exp2_shared_prefix` so `eval_adapter.py` and `init.from` resolve existing checkpoints cleanly; all new configs, file paths, figures, and prose use the canonical method names above.)*

## 3. Verified Findings So Far (Standard Greedy Protocol)

All headline evaluations use **standard greedy decoding** on `ntrex_dev` (1,000 segments, 200 per direction)
and held-out `wmt26_test` (990 sentence-split documents, 198 per direction), with checkpoints selected on
`ntrex_val` (200 segments, best chrF++).

| System | Compute after SFT (PF) | `ntrex_dev` COMET-22 (3-seed) | `wmt26_test` COMET-22 (3-seed) | Key Takeaway |
|---|---:|---:|---:|---|
| Qwen3.5-2B base | – | 62.75 | 53.80 | Weak low-resource baseline |
| SFT (1 epoch, `s11576`) | 0 | 66.58 | 57.57 | Injects language knowledge, but leaves 5.8 % loops and hurts `en-cs` (75.05 → 72.32) |
| Continued SFT (`s14399`) | 29.1 | 68.09 | 58.45 | Diminishing returns (+1.51 dev / +0.89 WMT26) |
| GRPO from base (1 seed) | 34.0 | 65.45 | – | SFT warm-up is mandatory before RL |
| **Standard GRPO** | 29.0 | **69.83** | **61.05** | Beats equal-compute SFT by **+1.74 dev / +2.60 WMT26** across all metrics |
| **GRPO + PODS** | **17.0 (−41 %)** | **70.23** | **61.41** | Doubles $\eta$ (0.11 → 0.21); beats full GRPO on WMT26 (+0.36 [+0.12, +0.59]) |
| **GRPO + Prompt-Once Stop-Gradient** | **17.5 (−40 %)** | **70.31** | **61.17** | Beats full GRPO on dev (+0.48 [+0.08, +0.91]), matches it on WMT26 (+0.12 n.s.); highest training gate pass (97.5 %), least length drift (58.6 tok), still rising at step 999 |
| **GRPO + Prompt-Once Stop-Gradient + PODS** | **11.5 (−60 %)** | **70.37** | **60.89** | Best or tied-best on every dev metric (+0.54 [+0.13, +0.95] over full GRPO), matches full GRPO on WMT26 (−0.16 n.s.), triples $\eta$ (0.11 → 0.33) |
| GRPO + Random Down-Sampling (control) | 16.7 (−42 %) | 70.08 | 60.82 | PODS beats it on WMT26 by +0.60 [+0.35, +0.83]: choosing the extreme rollouts, not just dropping half, gives the gain |
| GRPO + Single PPO Epoch + PODS | 10.1 (−65 %) | 69.17 | – | Significant −0.67 COMET-22 drop vs full GRPO; higher seed variance |

### Why our methods work (mechanistic evidence already established)

1. **What fails without RL (and what RL fixes):**
   - Without RL, 1-epoch SFT suffers from 5.8 % repetition loops and degrades mid-resource `en-cs` by −2.7 COMET-22.
   - RL fixes both in the model weights: loops drop to 1.6 % and `en-cs` recovers to 75.8–76.1.
   - Restricting strictly to `Both-Gate-OK` clean segments (`n=910/1000` greedy), GRPO still gains **+1.77 COMET-22,
     +1.75 chrF++, and −1.15 MetricX-ref** over SFT (>56 % of the total gain is non-failure translation quality).
   - Decoding-time `repetition_penalty=1.1` is **not** a drop-in substitute: on Qwen3.5's byte-level BPE it
     actively corrupts Armenian (`en-hy`, −2.0 to −2.6 COMET-22, 122/200 segments worse). Even with
     `repetition_penalty=1.1` applied to both systems, Prompt-Once Stop-Gradient (17.5 PF) still beats
     equal-compute Continued SFT (29.1 PF) on clean `Both-Gate-OK` segments by **+1.70 dev / +1.03 WMT26**.
2. **Why Prompt-Once Stop-Gradient outperforms full GRPO while saving 40 % compute:**
   - Gradient decomposition (`archive/ops-2026-12-10:ops/2026-12-10/grad_decomp.py`) shows the prompt-path gradient has 30–33 % of the translation-path
     gradient norm and is **nearly orthogonal** to it (`cos ≈ 0.002–0.004`).
   - In noisy small-batch (`B=1`) QE-RL with LoRA, dropping this orthogonal prompt gradient eliminates source-encoding
     variance, preventing the post-step-400 plateau seen in full GRPO and achieving the highest training gate pass
     (97.5 %) and lowest output-length drift (58.6 vs 62.1 tokens).
3. **Why thinking mode was dropped (confirmed across two independent codebases):**
   - On `main`, thinking mode drops base quality by −6.5 to −15.1 COMET-22 at 3×–58× tokens, and even after
     restoring `</think>` formatting via SFT with reasoning in the loss, thinking-on GRPO still trails thinking-off
     GRPO at 2.3× cost.
   - Independently on the `xu` branch (A40, 0.8B), thinking-on GRPO ($\kappa=64$) underperformed thinking-off GRPO
     ($\kappa=0$) and failed to beat equal-budget SFT.

## 4. Accurate Cross-Validation from Teammate Branches

- **`origin/xu` (A40, Qwen3.5-0.8B & 2B, `en->{is,hy,be,kk,et}`):** Independently confirms that **non-thinking
  QE-GRPO beats equal-compute continued SFT once SFT reaches its plateau** (held-out WMT26 COMET-22 +3.5 at 0.8B,
  +5.0 at 2B, 3 seeds each), and that standard GRPO achieves most of its gain within ~200–400 prompts. Also
  independently confirms that thinking-mode ($\kappa=64$) selective updates do not pay off at 0.8B.
- **`origin/huaq` (Qwen2.5-3B, `en-is`):** Confirms on offline fixed-trajectory replay that lossless prompt sharing
  accounts for ~55.9 % of update FLOPs reduction while translation-prefix sharing adds only ~4.3 % (consistent with
  our 5.3–7.4 % shared translation-token measurement on Qwen3.5-2B). Its lossless Qwen3.5 prefix-reuse implementation
  is integrated in `src/mtrl/train/translation_prefix.py` as a lossless reference comparison against our
  Prompt-Once Stop-Gradient method.

## 5. Experiment Status

All four planned experiments are complete (results in `docs/results.md`):

1. **Combined efficiency run** (Prompt-Once Stop-Gradient + PODS, 3 seeds): 60 % less RL compute, best
   `ntrex_dev` system, matches full GRPO on WMT26 (`docs/results.md` §3.1).
2. **WMT26 held-out greedy evaluation** for every main system, 3 seeds each (§2.2).
3. **PODS vs Random Down-Sampling control**, 3 seeds: PODS +0.60 [+0.35, +0.83] COMET-22 on WMT26 at the same
   compute (§3.2).
4. **Failure–gain matrix** across all main systems (`scripts/failure_breakdown.py`, §4.4).

Do **not** launch new external-model benchmarks, alternative data-mixing arms, or thinking-mode experiments.
What remains is writing the final report from these results.
