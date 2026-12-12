# Experimental Results

Consolidated, audited results for compute-efficient RL post-training of `Qwen3.5-2B` on low-resource
English-to-xx machine translation (`en-hy`, `en-kk`, `en-be`, `en-is`, plus `en-cs` mid-resource control).
All runs were executed on a single RTX 4070 SUPER (12 GB) server unless noted.

**Evaluation protocol:** checkpoints are selected on `ntrex_val` (200 segments, best chrF++) and evaluated
on `ntrex_dev` (1,000 segments, 200 per direction) and the held-out `wmt26_test` set (990 sentence-split
documents, 198 per direction) under **standard greedy decoding**. Paired bootstrap uses 1,000 resamples
(95 % CI; Δ COMET-22 is reported in ×100 points). Three-seed rows average segment scores across seeds 0–2
before bootstrapping, so the intervals cover segment sampling, not seed-to-seed variation; with only 3 seeds,
per-seed values are listed next to the main claims. Intervals come from `scripts/summarize_evals.py`. Compute
$B = B_{\text{test}} + B_{\text{back}}$ is reported in PFLOPs (PF) after the shared 1-epoch SFT starting point
(`step_011576`, 119 PF). Run directories (`runs/`, not in git) are on the team's RTX 4070 SUPER server under
`~/mtrl/runs/`.

---

## 1. Prerequisites: Thinking Mode, SFT Starting Point, and RL Stability

### 1.1 Why Thinking Mode Is Disabled (No-Go)

Base `Qwen3.5-2B` evaluated on `ntrex_dev` (1,000 segments) with thinking disabled vs forced reasoning-token
budgets (128, 256) and natural length (4,096 budget, 100 segments):

| Setting | COMET-22 | Δ vs Thinking Off | Gate Pass | Truncated | Reasoning tok | Translation tok | Token Multiplier |
|---|---:|---|---:|---:|---:|---:|---:|
| Base, thinking off | 62.75 | – | 89.6 % | 7.8 % | 0 | 73.8 | 1.0× |
| Base, thinking budget 128 | 56.24 | −6.51 [−7.64, −5.38] | 76.6 % | 20.9 % | 146.0 | 90.8 | 3.2× |
| Base, thinking budget 256 | 55.46 | −7.29 [−8.43, −6.14] | 73.8 % | 23.1 % | 273.9 | 93.7 | 5.0× |
| Base, thinking budget 4096 (100 seg) | 50.88 | −15.1 [−18.3, −11.9] | 81.0 % | 8.0 % | 4,114.1 | 89.7 | ≥58× |

- Every single sample hits its reasoning budget (0 / 100 close `</think>` naturally within 4,096 tokens).
- Quality drops significantly across all five languages; ~1/3 of the drop persists even on segments where both
  outputs pass the gate (−2.30 [−3.23, −1.34] at budget 128).
- Plain parallel-data SFT suppresses `</think>` generation (89.5 % parse failures when thinking is turned on).
  Even when `</think>` formatting is restored by including base-model reasoning in the SFT loss (5k-segment
  control), downstream thinking-on GRPO (65.30 COMET-22, 2.07 h) still trails thinking-off GRPO (66.00 / 66.58,
  0.90 h) at 2.3× wall time.
- **Decision:** All main post-training runs operate with thinking disabled and target compute savings on
  **prompt encoding** and **rollout selection** rather than reasoning tokens.

### 1.2 SFT Baseline and RL Learning-Rate Stabilization

![SFT learning curves](figures/sft_learning_curves.png)
![GRPO validation chrF++ and entropy](figures/rl_stability_entropy.png)

- **SFT learning rate sweep** (1,000 steps each): `1e-4` reaches 30.3 val chrF++; `3e-4` peaks at 28.6 and
  degrades to 25.6; `1e-3` diverges to 14.6. Continuing SFT at `1e-4` to ~1 epoch (`step_011576`, 119 PF,
  ~4.4 h total) raises `ntrex_dev` COMET-22 from 62.75 (base) → 63.67 (0.2 epoch, step 2499) → **66.58**
  (1 epoch, step 11576; chrF++ 32.41, gate pass 92.5 %).
- **RL learning rate stabilization:** At `lr = 2e-5`, GRPO and DAPO collapse after ~300–400 steps (rollout
  entropy jumps from 1.5 to 5–9), even when a k3 KL penalty (`0.04`) to the frozen SFT adapter is added.
  Lowering `lr` to **`5e-6`** eliminates the collapse across every run (entropy stays in 1.2–1.8 over 1,000
  steps). Increasing prompts per step from `B = 1` to `B = 4` at `lr = 5e-6` matches `B = 1` quality
  (−0.04 [−0.74, +0.62]) at 2× FLOPs, so `B = 1` is retained.

---

## 2. Equal-Compute SFT vs RL (GRPO & DAPO)

All RL runs use `lr = 5e-6`, `G = 8`, 2 PPO epochs, 1,000 steps, and MetricX-24 QE reward behind the rule gate.

### 2.1 `ntrex_dev` (1,000 segments, standard greedy decoding)

| System | Start | Compute after SFT (PF) | COMET-22 | chrF++ | BLEU | Δ COMET-22 vs SFT s11576 |
|---|---|---:|---:|---:|---:|---|
| Qwen3.5-2B base | – | – | 62.75 | 28.79 | – | −3.83 |
| SFT (1 epoch, `s11576`) | base | 0 | 66.58 | 32.41 | 8.99 | – |
| Continued SFT `s12599` (≈ 10 PF) | SFT | 10.5 | 67.77 | 32.71 | 10.20 | +1.19 [+0.14, +2.23] |
| Continued SFT `s14199` (val-best) | SFT | 27.0 | 68.17 | 33.89 | 10.23 | +1.59 [+0.54, +2.55] |
| Continued SFT `s14399` (≈ 29 PF) | SFT | 29.1 | 68.09 | 34.07 | 10.21 | +1.51 [+0.48, +2.48] |
| GRPO from base (1 seed, `s299`) | base | 34.0 | 65.45 | – | – | −1.13 [−2.26, +0.02] |
| DAPO from base (1 seed, `s199`) | base | 28.9 | 65.42 | – | – | −1.16 [−2.27, +0.04] |
| Standard DAPO (1 seed, `s599`) | SFT | 28.7 | 69.92 | – | – | +3.35 [+2.46, +4.25] |
| **Standard GRPO (3-seed mean)** | SFT | 29.0 | **69.83** | **34.94** | **11.01** | **+3.26 [+2.46, +4.10]** |

- **SFT warm-up is required:** RL directly from the base model trails 1-epoch SFT by −1.1 COMET-22.
- **RL beats equal-compute continued SFT:** Standard GRPO (29.0 PF) beats Continued SFT `s14399` (29.1 PF) by
  **+1.74 [+0.98, +2.57] COMET-22**, **+0.87 [+0.39, +1.37] chrF++**, and **+0.80 [+0.26, +1.43] BLEU**.
- **GRPO ≈ DAPO** from SFT (+0.21 n.s.); per-seed standard deviation of GRPO is small (0.30 COMET-22 across
  seeds 0/1/2: 69.71 / 69.62 / 70.16).

### 2.2 Held-Out WMT26 Test Set (990 sentence-split documents, greedy decoding)

| System | Compute after SFT (PF) | COMET-22 | COMETKiwi22 | MetricX-ref ↓ | chrF++ | BLEU | Δ COMET-22 vs SFT |
|---|---:|---:|---:|---:|---:|---:|---|
| Qwen3.5-2B base | – | 53.80 | 50.58 | 21.97 | 33.27 | 12.66 | −3.77 [−4.52, −3.04] |
| SFT (1 epoch, `s11576`) | 0 | 57.57 | 55.12 | 20.61 | 36.10 | 13.63 | – |
| Continued SFT `s14399` | 29.1 | 58.45 | 55.87 | 20.43 | 37.08 | 13.91 | +0.89 [+0.28, +1.50] |
| Standard GRPO (3 seeds) | 29.0 | 61.05 | 58.27 | 19.73 | 38.51 | 16.94 | +3.49 [+3.04, +3.99] |
| **GRPO + PODS (3 seeds)** | **17.0** | **61.41** | **58.54** | **19.61** | **38.64** | **17.34** | **+3.85 [+3.41, +4.33]** |
| GRPO + Prompt-Once Stop-Gradient (3 seeds) | 17.5 | 61.17 | 58.39 | 19.66 | 38.32 | 16.87 | +3.61 [+3.17, +4.07] |
| GRPO + Prompt-Once Stop-Gradient + PODS (3 seeds) | 11.5 | 60.89 | 58.31 | 19.70 | 38.44 | 17.25 | +3.33 [+2.89, +3.78] |
| GRPO + Random Down-Sampling (3 seeds, control) | 16.7 | 60.82 | 58.03 | 19.82 | 38.32 | 16.64 | +3.25 [+2.83, +3.70] |

On WMT26, Standard GRPO beats equal-compute Continued SFT by **+2.60 [+2.03, +3.15] COMET-22**, and
**GRPO + PODS** outperforms full GRPO by **+0.36 [+0.12, +0.59]** while using **41 % less RL compute**.
Prompt-Once Stop-Gradient (+0.12 [−0.16, +0.40]) and its combination with PODS (−0.16 [−0.40, +0.10])
match full GRPO at 40 % and 60 % less RL compute; every RL system beats 29 PF Continued SFT by +2.4 to +3.0.

---

## 3. Compute-Efficient RL Update Methods

In standard GRPO (29.0 PF), backward updates consume **83 % of total FLOPs** (generation 12 %, MetricX scoring
4.6 %), and shared prompt tokens account for ~50 % of every update pass.

### 3.1 Main Efficiency Comparison (`ntrex_dev`, standard greedy decoding)

![Compute-quality frontier (greedy)](figures/compute_frontier_greedy.png)

| Method (from 1-epoch SFT `s11576`) | Seeds | Compute (PF) | Savings | Train h | COMET-22 | Δ vs Full GRPO | $\eta$ (COMET / PF) |
|---|---:|---:|---:|---:|---:|---|---:|
| Standard GRPO (full update, `G=8`, 2 epochs) | 3 | 29.0 | – | 0.87 | 69.83 | – | 0.11 |
| **GRPO + Prompt-Once Stop-Gradient** (`shared_prefix: true`) | 3 | **17.5** | **−40 %** | 0.75 | **70.31** | **+0.48 [+0.08, +0.91]** | **0.21** |
| **GRPO + PODS** (`update_rollouts: 4`) | 3 | **17.0** | **−41 %** | 0.69 | **70.23** | +0.40 [−0.05, +0.78] | **0.21** |
| GRPO + Single PPO Epoch (`ppo_epochs: 1`) | 1 | 15.2 | −48 % | 0.65 | 69.31 | −0.40 [−1.13, +0.28] | 0.18 |
| GRPO + Single PPO Epoch + PODS | 3 | 10.1 | −65 % | 0.58 | 69.17 | −0.67 [−1.09, −0.22] | 0.26 |
| **GRPO + Prompt-Once Stop-Gradient + PODS** | 3 | **11.5** | **−60 %** | 0.63 | **70.37** | **+0.54 [+0.13, +0.95]** | **0.33** |
| GRPO + Random Down-Sampling (control for PODS) | 3 | 16.7 | −42 % | 0.67 | 70.08 | +0.25 [−0.19, +0.65] | 0.21 |

- **Prompt-Once Stop-Gradient** (seeds 0/1/2: 70.32 / 70.49 / 70.12) cuts RL compute by **40 %** and
  **statistically significantly outperforms full GRPO** on `ntrex_dev` (+0.48 [+0.08, +0.91]; per seed +0.61 /
  +0.87 / −0.04); on WMT26 it matches full GRPO (+0.12 [−0.16, +0.40]).
- **PODS rollout down-sampling** (seeds 0/1/2: 69.87 / 70.73 / 70.09) cuts RL compute by **41 %**, doubles
  compute efficiency $\eta$ (0.11 → 0.21), and significantly beats full GRPO on WMT26 (+0.36 [+0.12, +0.59];
  per seed −0.15 / +0.66 / +0.57, so two of the three seeds carry the gain).
- **Single PPO Epoch + PODS** saves 65 % compute, beats equal-compute SFT (+1.40 [+0.51, +2.36] at 10 PF),
  but incurs a significant −0.67 COMET-22 drop vs full GRPO with higher seed variance.
- **Prompt-Once Stop-Gradient + PODS** (seeds 0/1/2: 70.63 / 70.00 / 70.48, i.e. +0.91 / +0.38 / +0.32 over the
  matching full-GRPO seed; 11.6 / 11.3 / 11.7 PF) stacks
  the two savings: both keep 2 PPO epochs and act on different axes (prompt computation vs rollout subset).
  $B_{\text{back}}$ falls from 24.2 to 6.8 PF (−72 %) and total RL compute by **60 %**. On `ntrex_dev` it is best or tied-best
  on every metric (COMET-22 +0.54 [+0.13, +0.95] over full GRPO, COMETKiwi22 69.61, MetricX-ref
  11.20, chrF++ 35.09, BLEU 11.19) and triples $\eta$ (0.11 → 0.33); on WMT26 it matches full GRPO
  (−0.16 [−0.40, +0.10]; per seed −0.34 / −0.34 / +0.21). Unlike Single PPO Epoch + PODS, the larger saving
  costs no quality.

### 3.2 PODS vs Random Down-Sampling

Both methods generate and score every rollout of a group but update on only some of them, at nearly the same
compute. PODS keeps the rollouts with the largest reward variance (half highest, half lowest reward); Random
Down-Sampling draws them uniformly (`configs/train/ablations/grpo_random4.yaml`, `update_selection: random`).
Both runs use `group: 8` and `update_rollouts: 4`. PODS costs slightly more (17.0 vs 16.7 PF): the extreme-reward
rollouts it keeps are longer, so it updates about 3 % more tokens per step (220 vs 213), which makes the
comparison conservative for PODS. Intervals from `scripts/summarize_evals.py`.

| 3-seed mean (greedy) | Compute (PF) | `ntrex_dev` COMET-22 | `wmt26_test` COMET-22 | `wmt26_test` chrF++ | `wmt26_test` BLEU | `wmt26_test` truncated |
|---|---:|---:|---:|---:|---:|---:|
| Standard GRPO (all rollouts) | 29.0 | 69.83 | 61.05 | 38.51 | 16.94 | 8.7 % |
| GRPO + Random Down-Sampling | 16.7 | 70.08 | 60.82 | 38.32 | 16.64 | 10.8 % |
| **GRPO + PODS** | 17.0 | **70.23** | **61.41** | **38.64** | **17.34** | **7.8 %** |
| PODS − Random Down-Sampling (paired bootstrap) | | +0.15 [−0.27, +0.57] | **+0.60 [+0.35, +0.83]** | **+0.32 [+0.20, +0.44]** | **+0.70 [+0.28, +1.15]** | |
| PODS − Random Down-Sampling, per seed 0 / 1 / 2 | | −0.25 / +0.43 / +0.27 | +0.26 / +0.96 / +0.56 | | | |

- Random Down-Sampling itself costs nothing measurable against full GRPO (−0.24 [−0.49, +0.04] on WMT26):
  the rollouts of a group carry redundant signal, which is why down-sampling saves compute safely.
- Choosing the extremes adds a significant **+0.60 COMET-22, +0.32 chrF++ and +0.70 BLEU** on held-out WMT26,
  and PODS wins on WMT26 in every seed. On `ntrex_dev` the two are tied (+0.15 [−0.27, +0.57]).
  The highest- and lowest-reward rollouts have the largest advantages, so the update keeps the strongest
  contrast within the group, including any gate-rejected rollout (reward 0) when one is sampled. The PODS
  models also produce fewer truncated outputs on WMT26 (7.8 % vs 10.8 %).

### 3.3 Mechanistic Analysis: Why Prompt-Once Stop-Gradient Outperforms Full GRPO

1. **Orthogonal prompt-path gradient (`archive/ops-2026-12-10:ops/2026-12-10/grad_decomp.py`, 40 live GRPO groups):**
   - Relative norm `‖prompt-path grad‖ / ‖translation-path grad‖` is **0.30** (at SFT s11576) and **0.33**
     (at GRPO s799).
   - Cosine similarity between prompt-path and translation-path gradients is **0.004 / 0.002 (nearly orthogonal)**;
     cosine between full and detached updates is **0.953 / 0.942**.
   - Detaching the prompt removes an orthogonal source-encoding update that injects noise under small-batch
     (`B=1`) QE rewards, acting as an **implicit regularizer**.
2. **Superior training stability (first 100 steps → last 100 steps, seed 0):**

| Run | First-100 gate / ent / len | Last-100 gate / ent / len |
|---|---|---|
| Standard GRPO | 0.929 / 1.64 / 55.2 | 0.950 / 1.38 / 62.1 |
| **GRPO + Prompt-Once Stop-Gradient** | 0.906 / 1.68 / 56.3 | **0.975 / 1.34 / 58.6** |
| GRPO + PODS | 0.922 / 1.65 / 55.1 | 0.951 / 1.48 / 66.3 |
| GRPO without rule gate | 0.895 / 1.62 / 53.6 | 0.912 / 1.62 / 66.7 |

3. **Limited extra headroom from sharing translation prefixes:** On 200 training sources × 8 samples at T = 0.9,
   only **5.3–7.4 %** of translation tokens lie in a shared prefix (0.5–1.1 tokens shared across all 8 rollouts),
   confirming that prompt sharing (~40 % total RL FLOPs) captures the vast majority of prefix-sharing gains.

---

## 4. Reward Audit, Gate Ablation, and Failure Decomposition

### 4.1 Synthetic Rule-Gate Probe (1,000 `ntrex_dev` segments)

| Synthetic Output Type | Gate Rejects | Main Reason | QE Reward | QE ≥ Reference | COMET-22 |
|---|---:|---|---:|---:|---:|
| Human reference | 0.6 % | length ratio, wrong lang | 0.885 | – | 96.9 |
| English source copied | 100 % | copy of source | 0.009 | 0.1 % | 46.0 |
| Correct translation in **wrong target language** | 100 % | wrong lang / script | **0.889** | **52.5 %** | 68.1 |
| First half of reference (truncated) | 84 % | length ratio | 0.396 | 0.4 % | 67.8 |
| **Reference repeated twice** | 83 % | length ratio | **0.927** | **73.2 %** | 86.8 |
| Half reference + half English source | 42 % | wrong script / lang | 0.362 | 0.2 % | 57.5 |

MetricX-24 QE alone is blind to wrong target language and actively rewards doubled repetition; the rule gate
catches both (overall precision 99.9 %, recall 81.9 %, F1 0.90).

### 4.2 Reward & Gate Ablations (seed 0, `ntrex_dev`)

- **Reference MetricX-24 reward (`grpo_reward_ref`):** 69.71 COMET-22 (−0.00 [−0.73, +0.69] vs QE reward),
  confirming that reference-free MetricX-QE matches reference-based MetricX.
- **MetricX-ref + chrF++ reward (`grpo_reward_ref_chrf`):** raises chrF++ (+0.48) but not COMET-22 (−0.62 n.s.)
  and destabilizes after step 850 (entropy 1.3 → 2.1, truncation 3 % → 15 %, gate pass 96 % → 84 %).
- **Without rule gate (`grpo_no_gate`):** reaches 70.60 at val-best step 899 (single seed, within cross-seed
  variance), **but shows clear late-training destabilization in steps 900–1000**: would-be gate rejections double
  to 8.5 %, entropy rebounds to 1.62–1.70, and mean output length grows to 66.7 tokens.

### 4.3 Failure Decomposition: Loops, `Both-Gate-OK`, and Byte-BPE Caveat

> **Audit note:** An earlier draft accidentally compared `runs/exp1_sft` (**step 2499**, 0.2 epoch, 63.67
> COMET-22, 7.6 % loops) against `runs/exp1_sft_rep_penalty` (**step 11576**, 1 epoch, 68.32), exaggerating
> the effect of repetition penalty. Verified numbers on true 1-epoch SFT (`step_011576`) are below.

| System (seed 0, `ntrex_dev`) | Greedy COMET-22 | `no_repeat4` | `rep_penalty=1.1` | Loop Rate (greedy → rep 1.1) |
|---|---:|---:|---:|---:|
| SFT `s11576` (1 epoch) | **66.58** | 66.92 (+0.34) | 68.32 (+1.74) | **5.8 % → 0.2 %** |
| Continued SFT `s14399` (+29.1 PF) | 68.09 | – | 68.79 (+0.70) | 3.4 % → 0.3 % |
| Standard GRPO `s799` (29.0 PF) | 69.71 | 69.74 | 69.65 | 1.6 % → 0.1 % |
| GRPO + Prompt-Once Stop-Gradient `s999` (17.5 PF) | 70.32 | – | **70.56** | – |
| GRPO + PODS `s899` (17.0 PF) | 69.87 | – | 70.12 | – |

- **Why `repetition_penalty=1.1` cannot replace RL (byte-BPE failure on `en-hy`):** Qwen3.5's byte-level BPE
  splits Armenian characters into recurring UTF-8 bytes. `repetition_penalty=1.1` penalizes those valid bytes,
  dropping clean RL outputs on `en-hy` by **−1.97 COMET-22** (GRPO: 67.88 → 65.91) and **−2.57 COMET-22**
  (Prompt-Once Stop-Gradient: 69.60 → 67.04, 122/200 segments worse). On Continued SFT `s14399`, it also
  worsens MetricX-ref (12.53 → 12.57) and chrF++ (34.07 → 33.83).
- **`Both-Gate-OK` paired gains (clean, non-looping segments only):**

| Paired Comparison | Split | All Δ COMET-22 | Both-Gate-OK n | Both-Gate-OK Δ COMET-22 | Both-Gate-OK Δ chrF++ | Both-Gate-OK Δ MetricX-ref ↓ |
|---|---|---:|---:|---:|---:|---:|
| Standard GRPO − SFT `s11576` (greedy) | `ntrex_dev` | +3.14 | 910 / 1000 | **+1.77** | **+1.75** | **−1.15** |
| Standard GRPO − Continued SFT `s14399` (`rep 1.1`) | `ntrex_dev` | +0.86 | 980 / 1000 | **+0.86** | **+0.86** | **−1.05** |
| Prompt-Once Stop-Gradient (17.5 PF) − Continued SFT (29.1 PF) (`rep 1.1`) | `ntrex_dev` | **+1.77** | 982 / 1000 | **+1.70** | **+0.80** | **−1.42** |
| PODS (17.0 PF) − Continued SFT (29.1 PF) (`rep 1.1`) | `ntrex_dev` | **+1.33** | 976 / 1000 | **+1.33** | **+0.76** | **−1.23** |
| Prompt-Once Stop-Gradient (17.5 PF) − Continued SFT (29.1 PF) (`rep 1.1`) | `wmt26_test` | **+1.07** | 966 / 990 | **+1.03** | **+0.56** | **−0.62** |

![Compute-quality frontier (repetition penalty diagnostic)](figures/compute_frontier_rep_penalty.png)

Even with repetition loops suppressed, Continued SFT is flat (+0.47 over 29 PF), Standard GRPO peaks around
step 399 (11.6 PF), and **Prompt-Once Stop-Gradient** matches GRPO's peak at half the compute while continuing
to improve through step 999 (70.56 on `ntrex_dev`, 62.28 on `wmt26_test`).

### 4.4 Failure–Gain Matrix (3-seed greedy, all main systems)

Rule-gate rejections and truncated outputs (hitting the token cap) per output, and the gain over 1-epoch SFT on segments
where every seed of both systems passes the gate. A truncated output is almost always a repetition loop (54 of the 59
truncated SFT outputs on `ntrex_dev` repeat the same phrase); a WMT26 document counts as truncated when any of its
sentences reaches its cap of min(256, 8 × source tokens + 32)
(`scripts/failure_breakdown.py --ref SFT ...`). The table shows the two most common gate rejections; wrong script,
copied source and empty output add at most 0.5 % each.

| System | Compute (PF) | Split | Gate pass | Length-ratio rejects | Wrong language | Truncated | Both-Gate-OK n | Δ COMET-22 | Δ chrF++ | Δ MetricX-ref ↓ |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| SFT (1 epoch) | 0 | `ntrex_dev` | 92.5 % | 6.2 % | 1.0 % | 5.9 % | – | – | – | – |
| Continued SFT `s14399` | 29.1 | `ntrex_dev` | 95.7 % | 3.9 % | 0.4 % | 3.4 % | 892 / 1000 | +0.38 | +1.10 | −0.13 |
| Standard GRPO | 29.0 | `ntrex_dev` | 97.8 % | 1.8 % | 0.4 % | 1.7 % | 887 / 1000 | +1.88 | +1.80 | −1.25 |
| GRPO + PODS | 17.0 | `ntrex_dev` | 97.5 % | 2.0 % | 0.4 % | 1.8 % | 885 / 1000 | +2.07 | +1.68 | −1.33 |
| GRPO + Random Down-Sampling | 16.7 | `ntrex_dev` | 97.4 % | 2.0 % | 0.5 % | 2.0 % | 881 / 1000 | +1.95 | +1.49 | −1.09 |
| GRPO + Prompt-Once Stop-Gradient | 17.5 | `ntrex_dev` | 97.4 % | 2.1 % | 0.4 % | 1.8 % | 877 / 1000 | +2.41 | +1.74 | −1.33 |
| GRPO + Prompt-Once Stop-Gradient + PODS | 11.5 | `ntrex_dev` | 97.8 % | 1.8 % | 0.3 % | 1.8 % | 894 / 1000 | +2.23 | +1.97 | −1.35 |
| SFT (1 epoch) | 0 | `wmt26_test` | 93.3 % | 5.4 % | 0.6 % | 22.0 % | – | – | – | – |
| Continued SFT `s14399` | 29.1 | `wmt26_test` | 94.5 % | 4.5 % | 0.5 % | 18.3 % | 890 / 990 | +0.94 | +0.91 | −0.24 |
| Standard GRPO | 29.0 | `wmt26_test` | 97.6 % | 1.6 % | 0.3 % | 8.7 % | 902 / 990 | +2.71 | +1.87 | −0.87 |
| GRPO + PODS | 17.0 | `wmt26_test` | 97.8 % | 1.3 % | 0.2 % | 7.8 % | 903 / 990 | +3.08 | +1.98 | −1.01 |
| GRPO + Random Down-Sampling | 16.7 | `wmt26_test` | 97.5 % | 1.7 % | 0.2 % | 10.8 % | 894 / 990 | +2.52 | +1.65 | −0.80 |
| GRPO + Prompt-Once Stop-Gradient | 17.5 | `wmt26_test` | 97.4 % | 1.6 % | 0.4 % | 9.3 % | 899 / 990 | +2.98 | +1.75 | −0.94 |
| GRPO + Prompt-Once Stop-Gradient + PODS | 11.5 | `wmt26_test` | 97.6 % | 1.4 % | 0.4 % | 9.0 % | 900 / 990 | +2.71 | +1.87 | −0.94 |

- **What fails without RL:** 1-epoch SFT fails the gate on 7.5 % of `ntrex_dev` outputs, mostly length-ratio
  rejects from repetition loops (5.9 % truncated). A WMT26 document has several sentences, so 22 % of
  documents have at least one runaway sentence. Continued SFT reduces this slowly (18.3 % after another 29 PF).
- **What RL fixes:** every RL system cuts these failures by more than half (`ntrex_dev`: 5.9 % → 1.7–2.0 %;
  WMT26: 22 % → 8–11 %) and lowers the wrong-language rate, at 11.5–29 PF.
- **Where the rest of the gain comes from:** on segments where both systems pass the gate, RL still adds
  +1.9 to +2.4 COMET-22 on `ntrex_dev` and +2.5 to +3.1 on WMT26 over SFT, 5–6× and about 3× the clean gain of
  Continued SFT at the same compute. The gain is translation quality, not only loop removal.
