# Optimized GRPO and prompt sharing on the RTX 4070 SUPER

**The stopped shared prefix saves 38.6% of estimated training operations and 10.7% of training-step time at 1,000 steps. Translation quality depends on the checkpoint comparison.** The validation-selected comparison favors the shared method. A post-hoc comparison of the last affordable checkpoints removes the apparent advantage. This single-seed pilot does not establish lower compute to a fixed quality.

## How much the checkpoint rule matters

The [pre-specified protocol](prompt_budget.md) takes the smaller of the two measured 1,000-step budgets as the common cap. This run yielded 15.731 PF. The validation winner is selected among all completed 100-step checkpoints up to the cap. Costs include the search through the cap. At that budget, GRPO completed 600 steps, leaving 0.707 PF (4.5%) unspent. The shared method completed 1,000 steps. At the adjacent 700-step GRPO checkpoint, cost rises to 17.578 PF and the winner stays the same. This reuses the primary pair and adds no independent evidence.

The shared model is always step 1,000. Differences are shared minus GRPO in COMET-22 ×100. Brackets show 95% percentile intervals from 5,000 paired bootstrap samples, resampling English sources with their five translations together (sentences on NTREX and documents on WMT26). These intervals quantify uncertainty across sources conditional on one training seed. They do not capture training or selection variability.

| Comparison | GRPO selected / cap steps | GRPO PF charged | NTREX dev difference | WMT26 difference |
|---|---:|---:|---:|---:|
| Primary, validation winner | 200 / 600 | 15.024 | +1.82 [1.01, 2.62] | +2.24 [1.74, 2.73] |
| Next checkpoint sensitivity | 200 / 700 | 17.578 | +1.82 [1.01, 2.62] | +2.24 [1.74, 2.73] |
| Equal steps | 1,000 / 1,000 | 25.613 | −0.31 [−1.08, 0.42] | −0.84 [−1.33, −0.38] |
| Exploratory, last within cap | 600 / 600 | 15.024 | −0.19 [−0.90, 0.50] | −0.26 [−0.76, 0.21] |

The validation winner at step 200 cost 5.116 PF to produce. It beat step 600 on validation chrF++ (36.382 vs 35.444), but scored 2.51 COMET points lower on WMT26. The last-in-budget comparison was added after seeing the primary development results. Its WMT26 evaluation followed the frozen test and is exploratory. It reuses the same shared checkpoint and does not change the original selection.

At the common cap, training took 25.29 minutes for GRPO and 38.81 for sharing. Sharing lets the policy process more groups per PF. The extra generation work makes it slower under that budget. At fixed steps it is faster. A larger independent development set for future selection and an endpoint comparison fixed in advance would separate the effects.

## Translation scores

All numbers below are project automatic scores. NTREX uses the first 40 of 200 validation sentences and the first 200 of 1,797 development sentences per direction. Each development run covers 1,000 translations of 200 English sentences. The slices share no exact source sentences, but sentences from the same article can cross the split. Sentence clustering may understate uncertainty for related sentences. WMT26 covers 990 documents from 198 sources. Truncation is the share of documents with any sentence that hit its length limit. WMT26 has human references for Icelandic and Czech and PseudoRef for Armenian, Kazakh and Belarusian. The final two columns are means of document COMET-22 ×100 over those directions.

| Model | Dev COMET | WMT COMET | WMT chrF++ | WMT generation truncation | Human refs | PseudoRef |
|---|---:|---:|---:|---:|---:|---:|
| SFT | 66.58 | 57.57 | 36.29 | 22.0% | 55.43 | 58.99 |
| GRPO 200 | 68.53 | 59.00 | 37.85 | 17.4% | 56.20 | 60.88 |
| GRPO 600, exploratory | 70.54 | 61.51 | 39.81 | 9.0% | 58.19 | 63.73 |
| GRPO 1,000 | 70.67 | 62.09 | 40.92 | 7.7% | 59.03 | 64.12 |
| Shared stopped 1,000 | 70.36 | 61.25 | 39.46 | 11.4% | 57.72 | 63.60 |

The WMT26 difference is positive in all five directions for the primary comparison and negative in all five at equal steps. Truncation also changes across checkpoints. This association alone cannot identify a cause. The [official WMT26 results](https://aclanthology.org/2026.wmt-main.48/) use human judgments. [PseudoRef](https://github.com/wmt-conference/wmt26-general-mt#building-synthetic-references) is constructed from participant outputs, limiting comparisons against those systems.

### Length sensitivity

COMET scores a reassembled document using at most 510 XLM-R tokens per input field including special tokens in the installed scoring environment. This differs from generation truncation. The source, translation or reference exceeded the scorer limit on 190, 181, 166, 164 and 175 of the 990 WMT26 records respectively, in the order shown above. No NTREX development record exceeded it.

A post-hoc check retained the 141 English sources for which every field fit in all five directions across the five models above. The shared differences were +1.81 against GRPO 200, −0.12 against GRPO 600 and −0.34 against GRPO 1,000. This check selects for shorter outputs and changes the source mix. It preserves the signs while reducing the size of the full-run gap. The corpus chrF++ scores use the entire generated documents.

## Training costs on one RTX 4070 SUPER

Both runs use Qwen3.5-2B with the same SFT adapter at step 11576. Both use seed 0, eight sampled translations per prompt, two PPO epochs, first-epoch probability reuse and adaptive micro-batches of two or four. The experimental change is sharing the first P−1 prompt tokens and stopping their gradients. Each step below is a sampled group, including skipped groups. Step counts are one-based and saved checkpoint indices are zero-based.

| Cost over 1,000 steps | Optimized GRPO | Shared, stopped | Reduction |
|---|---:|---:|---:|
| Generation and scoring, PF | 4.819 | 4.806 | 0.3% |
| Policy passes, PF | 20.794 | 10.925 | 47.5% |
| Total incremental training, PF | 25.613 | 15.731 | 38.6% |
| Generation, s | 1,665.67 | 1,668.89 | −0.2% |
| Reward scoring, s | 28.97 | 28.81 | 0.6% |
| Policy work, s | 907.53 | 624.88 | 31.1% |
| Training steps, s | 2,608.39 | 2,328.66 | 10.7% |
| Validation, s | 371.3 | 421.5 | −13.5% |
| Elapsed including validation and I/O | 50m 11s | 46m 35s | 7.2% |

GRPO uses activation checkpointing. The shared implementations temporarily disable it during the prefix and suffix passes to keep the cache usable. Measured wall time and memory therefore reflect both prompt reuse and the different recomputation policies. The PF estimate excludes recomputation.

The policy saved about 283 s, and generation took virtually the same time on both runs. The shared run spent 72% of its training-step time generating text. Validation consumed another 50 s relative to GRPO. The busiest policy allocations reported by PyTorch rose from 5.51 to 7.35 GiB. These exclude the separate reward service. Groups with an update logged 430,331 and 429,373 generated tokens respectively. The cost totals include six and four skipped groups respectively. Those groups have no generation-token count in the logs. Training-step totals include residual overhead beyond the timed components.

PF denotes an estimate of 10¹⁵ floating-point operations. It excludes SFT, padding, recomputation and validation. The timer includes old-policy work when present. In historical seed-zero logs, mean step time was 3.151 s for GRPO and 2.658 s for the shared method. Here it was 2.608 s and 2.329 s, respectively. Those 17.2% and 12.4% decreases are descriptive across online trajectories. Fixed-input replay is the cleaner engineering comparison.

## Validation and checkpoint selection

The SFT starting point scored 33.326 on NTREX validation. The table gives cumulative incremental PF, cumulative training minutes and macro chrF++ on 40 examples in each of five directions. The [protocol](prompt_budget.md) charges all steps through the eligible cap even when an earlier checkpoint wins.

| Steps | GRPO PF | min | chrF++ | Shared PF | min | chrF++ |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 2.511 | 4.47 | 35.182 | 1.546 | 4.00 | 34.660 |
| 200 | 5.116 | 8.89 | 36.382 | 3.146 | 7.97 | 34.404 |
| 300 | 7.869 | 13.51 | 35.860 | 4.868 | 12.15 | 35.094 |
| 400 | 10.321 | 17.58 | 36.056 | 6.346 | 15.76 | 35.022 |
| 500 | 12.723 | 21.51 | 35.050 | 7.802 | 19.46 | 34.738 |
| 600 | 15.024 | 25.29 | 35.444 | 9.171 | 22.81 | 35.210 |
| 700 | 17.578 | 29.52 | 35.682 | 10.739 | 26.53 | 36.112 |
| 800 | 20.299 | 34.14 | 36.698 | 12.411 | 30.72 | 35.562 |
| 900 | 22.812 | 38.57 | 36.616 | 13.961 | 34.54 | 35.926 |
| 1000 | 25.613 | 43.47 | 37.354 | 15.731 | 38.81 | 36.448 |

| First observed chrF++ | GRPO step / PF / training s | Shared step / PF / training s |
|---|---:|---:|
| 31, 32, 33 | SFT / 0 / 0 | SFT / 0 / 0 |
| 34 | 100 / 2.511 / 268 | 100 / 1.546 / 240 |
| 35 | 100 / 2.511 / 268 | 300 / 4.868 / 729 |

Validation every 100 groups gives only an upper bound on the first crossing. The cost ordering changes with the threshold. Three targets were already met at initialization.

## Where the compute savings come from

A separate BF16 replay fixed the sampled translations, rewards and initial weights within each of four real groups. We measured the first-epoch LoRA parameter gradient before norm clipping and ran both optimizer updates from fresh optimizer state. All gradient norms were finite. The table reports means over groups, with the first full pass as reference.

| Variant | Gradient cosine | Relative L2 error | Mean absolute token log-probability difference | Total PF, four groups |
|---|---:|---:|---:|---:|
| Full GRPO | 1 | 0 | 0 | 0.141388 |
| Full repeated | 0.99998 | 0.0037 | 0 | 0.141388 |
| Shared, differentiable | 0.99880 | 0.0482 | 0.01835 | 0.099724 |
| Shared, stopped | 0.95499 | 0.2936 | 0.01835 | 0.095756 |

Both shared variants produced the same first-epoch log probabilities in all four groups. Restoring the gradient through the shared prefix reduced average relative gradient error from 29.4% to 4.8%. Repeated full GRPO differed by 0.37% on average. The largest absolute token log-probability difference between full and differentiable sharing was 0.285. The differentiable path still has measurable BF16 differences.

With eight rollouts, two epochs, no extra old-policy pass and a model of N parameters, each shared prefix position costs 96N operations with full repetition, 12N with differentiable sharing and 4N with stopped sharing under this accounting. Sharing alone retains (96−12)/(96−4) = **91.3% of the savings** for the same tokens. The four replay totals reproduce this identity. This fraction describes the cost model. It cannot predict the wall time or translation quality of a differentiable training run.

## Audit trail

Training used commit `37da754` in a dedicated checkout. Both resolved configs matched that commit and the same initial adapter. The pair log recorded one launch. Each arm initialized once and never resumed. There were 1,000 consecutive records and 10 validation checkpoints per arm. This pilot predates automated launch pinning. The audit uses saved logs and sampled worktree checks, which cannot exclude a temporary change reverted between checks.

Selection, replay, NTREX and WMT26 used the separate `225b060` checkout. The original frozen selection is preserved. The new launcher and its provenance checks were tested separately. The archived SFT evaluations provide starting reference scores. Inference is greedy, with NTREX batch 16 and a 256-token cap. WMT26 uses batch 32, sentence splitting with length-dependent caps up to 2,048 tokens, and document-level scoring after reassembly.

## Exploratory online follow-up with differentiable sharing

The replay motivated one additional seed-zero trajectory. This was decided after seeing the pair results. The endpoint was fixed to step 1,000 before launch. We kept all training settings except the differentiable prefix switch and the run identifier. This follow-up used `225b060`, which includes the differentiable path added after the original training revision. The comparison is exploratory. It has no role in the original selection.

| Final checkpoint | Retained PF | NTREX dev COMET | WMT26 COMET | WMT26 chrF++ | WMT26 generation truncation |
|---|---:|---:|---:|---:|---:|
| GRPO | 25.613 | 70.67 | 62.09 | 40.92 | 7.7% |
| Shared, stopped | 15.731 | 70.36 | 61.25 | 39.46 | 11.4% |
| Shared, differentiable | 16.687 | 69.94 | 61.28 | 40.86 | 7.3% |

Differentiable sharing raised chrF++ by 1.40 points relative to stopped sharing, and reduced generation truncation by 4.15 percentage points. The WMT26 COMET difference was +0.04 [−0.43, +0.52] versus stopped sharing and −0.80 [−1.19, −0.42] versus GRPO at the same step. Relative to GRPO at 600 steps, it was −0.23 [−0.71, +0.27]. Its mean COMET was 58.20 for human-reference directions and 63.34 for PseudoRef directions. A total of 165/990 records exceeded the scorer input limit. On the same 141-source shorter subset, it scored 62.03. The smaller gradient error in replay did not translate into a clear COMET gain.

### Memory failure and cost accounting

The first attempt failed on backward after 610 logged steps. Training resumed from the step-600 checkpoint with the same code, optimizer state, seed, model, data and batch sizes. We disabled the CUDA allocator cache only in the separate MetricX service using `PYTORCH_NO_CUDA_MEMORY_CACHING=1` and connected it through `MTRL_SCORER_PORT`. Service GPU usage dropped from about 3.2 GiB at failure to about 2.6 GiB after restart. Mean scoring time rose from 0.029 to 0.223 s per step. The 10 re-executed steps yielded some different samples. We retained the resumed branch for trajectory analysis and kept the original log for cost accounting.

The 1,000 retained groups used 16.687 PF and 2,559.96 training seconds. The 10 discarded groups added 0.140 PF and 23.54 s. The total of **16.827 logged PF** and **2,583.50 logged training seconds** excludes the incomplete step that failed before logging. The two launch windows totaled about 50m 44s including validation and restart overhead, excluding the 21m 40s gap between attempts. Wall time from the first launch to completed training was 72m 24s. The recorded training-process peak allocation was 8.01 GiB. This interrupted run cannot support a clean timing comparison.

## What to claim

The evidence supports a reduction in per-group logical compute and end-to-end training time for the optimized stopped method at fixed step count on this card. The primary budget comparison is sensitive to validation selection. GRPO at 600 steps used slightly fewer PF, took fewer training seconds and had a slightly higher COMET point estimate than either shared endpoint. There is no demonstrated reduction in PF to match a given translation quality. A future study should fix cost endpoints and the selection rule on independent development data, track document length effects and reserve a fresh evaluation set before adding seeds.
