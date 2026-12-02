# Training and evaluation code

## Reproduce the four full-corpus scores on CPU

From the repository root:

```bash
python -m pip install sacrebleu==2.6.0 numpy
python experiments/dapo_2026-12-02/recompute_scores.py
```

The script reconstructs corpus BLEU and chrF++ from the released sufficient statistics for each of 198 original documents. It checks every score against the frozen analysis. No model, source text, reference translation or GPU is required for this check.

## Inspect the experiment

- `training/overall_worker.py` is the actual P88 continuation worker, including the prospective conditional extension. See `training/protocol.json` for the reward, sampling, domain quotas and development selection rules. The worker restores the P88 adapter, Adam state, RNG and frozen SFT reference.
- `training/p31_train.py`, `p31_kl.py`, `p31_scorer.py` and `mtgrpo/` implement rollouts, group advantages, KL, the reference-based scorer and parameter updates. `training/p31_metrics.py` implements the paired document bootstrap.
- `evaluation/segment.py` contains the English-only splitter. The two evaluation workers show the greedy decoding, exact output checks, independent web evaluation and WMT reconstruction. Training and evaluation snapshots retain the original Colab runtime paths.
- `historical/` contains the earlier G64 and G16 stage drivers and reward-calibration methods for inspection. Each historical driver expects its corresponding stage environment.
- The source manifests identify the complete original Colab inputs by digest. Exact training replay also needs the original training/dev splits, staged model assets, full optimizer/RNG archive and run layout. These are local research archives; the public Hub checkpoints are inference adapters. For collaborator inference see [model downloads](../../models/HUGGING_FACE.md).

[Results and earlier experiments](../../LATEST_RESULTS.md)
