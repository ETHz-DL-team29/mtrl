# Prefix-reuse DAPO experiments, December 3–4, 2026

## Round 1: efficiency pilot

The two online branches started from the 3B English-to-Icelandic SFT R0. On the 240-item historical holdout, R0 scored 17.83 BLEU / 41.15 chrF++, prefix reuse at batch 18 scored 17.81 / 41.30, and approximately 75% random subsampling at batch 15 scored 17.99 / 41.42. At the matched-budget endpoints the subsampling-minus-prefix paired intervals crossed zero on both metrics. The first twelve newly trained batches took 21.4% less wall time with prefix reuse than with subsampling. This timing comparison is specific to the pilot hardware and workload.

## Round 2: online continuation and WMT26

Online prefix reuse continued from batch 18 through batch 40. Development scores at batches 18, 24, 30 and 36 selected batch 18 before WMT decoding. BLEU and chrF++ below are corpus scores after reconstructing 198 documents from 2,551 translated segments.

| Model | BLEU | chrF++ |
|---|---:|---:|
| 3B SFT R0 | 19.757 | 39.719 |
| Online prefix reuse, batch 18 | 19.867 | 40.074 |
| Historical ordinary DAPO P96 | 22.319 | 41.727 |

Both paired 95% intervals against R0 included zero. Both differences against P96 were negative, and the prespecified 80% gain-retention goal was missed. Batches 19–40 consumed another 32.951 PFLOPs in the five covered training phases.

## Compute and fixed-trajectory replay

Across 22 prespecified groups of identical candidates, full prefix reuse reduced measured policy forward/backward FLOPs by 60.15% against ordinary updates. Prompt-only sharing reduced them by 55.88%. Median peak allocated memory was 13.22 GiB with full sharing and 12.96 GiB with ordinary updates.

Replaying all 96 updates from the same R0 on the original P96 candidates produced a relative L2 difference of 0.00916% in the cumulative adapter update across 119,734,272 parameters. Both step-96 models generated identical translations for all 64 development sources (20.275 BLEU / 43.452 chrF++). Charging identical historical generation, scoring and teacher costs yields an estimated 124.198 vs 75.688 PFLOPs over five phases, a projected 39.06% reduction. This is a fixed-trajectory compute comparison. The offline adapter has no independently decoded WMT score.

## Public checkpoints

- [qwen25-3b-dapo-prefix-b18](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-b18/tree/1f54f489335eb7926fbba4645a3f48138d109a81)
- [qwen25-3b-dapo-random75-b15](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-random75-b15/tree/a6810b8297756fbe28f74f8a4e2407735b3f119f)
- [qwen25-3b-dapo-prefix-replay96](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-replay96/tree/63dfb7910ec1f3a55faeeb69e8a7e69d297352be)

[Download commands](../../models/HUGGING_FACE.md#december-4-efficiency-adapters) · [Numerical evidence](metrics.json) · [Development trajectory](development_compute_frontier.csv)
