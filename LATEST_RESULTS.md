# December 4 efficiency results

On the full WMT26 evaluation, the selected online prefix-reuse checkpoint scored **19.867 BLEU / 40.074 chrF++**. Historical P96 remains the quality comparator at **22.319 / 41.727**. On 22 fixed candidate groups, prefix reuse reduced measured policy-update FLOPs by **60.15%**. In a separate offline replay, all 96 historical updates were reproduced with a **0.00916% relative L2 difference in the cumulative adapter update** and identical translations on 64/64 development items.

[Both rounds and evaluation details](results/efficiency_2026-12-04/README.md) · [Download the three adapters](models/HUGGING_FACE.md#december-4-efficiency-adapters)

## Historical quality baseline · December 2, 2026

**P96 is the recommended DAPO checkpoint for efficiency comparisons with the original 3B SFT R0.** English to Icelandic, WMT26, 198 original documents reconstructed from 2,551 independently decoded segments. All four models use the same references and corpus scoring.

| Checkpoint | BLEU | chrF++ |
|---|---:|---:|
| SFT R0 | 19.757 | 39.719 |
| P64 | 22.003 | 41.223 |
| P88 | 21.606 | 40.831 |
| **P96** | **22.319** | **41.727** |

| P96 compared with | BLEU difference [95% CI] | chrF++ difference [95% CI] |
|---|---|---|
| R0 | +2.562 [+0.411, +5.523] | +2.008 [+0.722, +3.458] |
| P64 | +0.317 [-0.439, +1.549] | +0.504 [-0.297, +1.394] |
| P88 | +0.713 [-0.022, +1.702] | +0.896 [+0.044, +1.863] |

Intervals use 2,000 paired document bootstrap resamples stratified by domain. The WMT benchmark was used in historical reporting. P96 was selected on development before its WMT evaluation. Speech BLEU remained 2.07 points below R0. P96's overall lead over P64 remains uncertain.

## Selection and independent evaluation

Development BLEU / chrF++ on the same 96 examples: P88 19.824 / 41.720; P96 19.870 / 41.969; P104 19.740 / 42.030; P112 19.631 / 41.707; P120 19.477 / 41.575. The predeclared extension gate closed at step 120. On 41 web examples from 24 groups, P88 scored 11.193 / 35.377 and P96 scored 11.268 / 35.264. Both paired web intervals included zero.

## Efficiency handoff

The whole overnight sweep from P88 through P120 generated 261,546 tokens and made 32 updates in 16 batches. Sampling/scoring took 101.9 minutes, updates took 123.7 minutes, and peak optimizer allocation was 17.01 GiB. Those are sweep costs. A comparison starting from P88 measures only the final eight updates to P96. A claim about the entire R0-to-P96 gap must account for the earlier G64 and G16 stages. Short general and technical groups showed about 49% repeated completion-prefix edges, a reuse opportunity requiring an actual timed implementation.

- [Download the adapters](models/HUGGING_FACE.md)
- [Reproduce the scores and inspect the code](experiments/dapo_2026-12-02/README.md)
- [Earlier experiments and external-system comparison](results/dapo_2026-12-02/historical/README.md)
- [Paired overall and domain scores](results/dapo_2026-12-02/p96_paired.json) · [Development points](results/dapo_2026-12-02/development_points.json) · [Timing and prefix observations](results/dapo_2026-12-02/efficiency_observations.json)
- [November 24 report](RESULTS_2026-11-24.md)
