# Paired budget study on 4070 SUPER

Frozen before training. Seed 0 only. Start with the optimized pair based on 12458b7. Both arms use the same 2B SFT adapter, 8 rollouts and 2 PPO epochs. Validate every 100 steps on NTREX validation. Stop for failure or collapse. Do not expand to more seeds on an ambiguous result.

Primary pilot contrast at the smaller 1000-step budget: compare best validation macro chrF++ up to that budget with full GRPO up to the largest 100-step checkpoint within that same PF cap. Count all training through each eligible cap, record unspent budget and actual costs; show the adjacent checkpoint sensitivity and both 1000-step caps. No interpolation or test-driven checkpoint selection. Break ties by earlier step. Report full validation curves, time to fixed validation thresholds 31, 32, 33, 34 and 35 (unreached explicitly), and NTREX dev quality before any WMT26 evaluation. Descriptive pilot only. No quality-equivalence claim; paired bootstrap clusters the five directions by English source. Report actual elapsed time separately from logical FLOPs. Keep input ordering, greedy decoding, evaluation batch 16 and limits fixed.

## Protocol clarification before the first validation

The saved SFT WMT26 run in the server archive (`runs/_ops/2026-12-09/q3.log`, search for `--name exp1_sft_s11576`) used sentence splitting, an outer cap of 2048, per-batch length caps and batch **32**. Use these identical WMT settings throughout this study. NTREX stays 16/256. Evaluate the starting SFT on the exact validation slice and include it at zero cost in threshold tables. Frozen comparisons still select only RL checkpoints. Dev and WMT differences use COMET-22 ×100. For dev readiness check for non-finite values, missing scores, degenerate outputs or collapse before spending on WMT. If stable, evaluate all distinct selected checkpoints, never select a model by test scores. No new seeds.

Optimizer steps are two per group. Keep the term “step” in the logs for one sampled prompt group. A complete group is charged even when the selected adapter is earlier. Training PF is incremental from SFT.

## Reproducing this pilot

Use the repository training and scoring environments, the five-direction processed data, and an idle 4070 SUPER. Start with fresh `runs/pb*` directories. The SFT adapter belongs at `runs/exp1_sft/ckpt/step_011576/adapter`. For the historical reference rows also provide `runs/exp1_sft_s11576/eval/{ntrex_dev,wmt26_test_sent}/scores.jsonl` and the matching split summary JSONs. Keep raw data and checkpoints out of Git.

```bash
export PYTHONPATH="$PWD/src" OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
bash scripts/prompt_budget/pair.sh
python scripts/prompt_budget/analyze.py freeze
python scripts/prompt_budget/replay.py
python scripts/prompt_budget/evaluate.py ntrex_dev
# Inspect dev stability and coverage before the independent test.
python scripts/prompt_budget/evaluate.py wmt26_test
```

The optional `after_pair.sh` waits for a tmux session named `pb_seed0` to exit and runs freeze, replay and dev only. The analysis checks complete step and validation grids. If interrupted during validation, restore the missing validation for the saved adapter before continuing. The final checkpoint alone is insufficient. The reported PF proxy excludes padding, activation recomputation and validation. The training-step clock excludes startup, checkpointing, logging and post-step cache release.

The experimental `grad.yaml` path is isolated from the pair. It targets the Transformers 5.19 hybrid cache layout with the all-layer 2B LoRA adapter. Each suffix micro-batch writes gradients to boundary leaves. One prefix backward consumes their sum before clipping, once per group per PPO epoch. Full and stopped variants use the same execution settings as the short performance study. The differentiable variant forks the cache by shallow copying its containers before index selection, while the stopped path deep-copies. Replay examines the first gradient before clipping and checks for finite norms after both backward passes. It resets optimizer and adapter for each variant. Diagnostic transfers affect timing, so do not use replay for speed claims. CPU tests cover the two updates on a tiny hybrid model. Real BF16 comparisons remain empirical.

## Launch provenance

Run from a dedicated clean worktree. Under the pair lock the launcher creates `runs/pb/training.json` only for a fresh pair, recording HEAD, both fully resolved configs, environment and digests of the adapter, its config and the training and validation files. Always start and resume via `pair.sh`. The general training CLI does not enforce this study protocol. It validates these before and after each arm, including resume, and checks existing resolved files **before** training can overwrite them. Freeze requires the same pin and both resolved files, but allows analysis in a separate checkout. Do not edit an active checkout; these boundary checks cannot detect a temporary change reverted between checks. No automatic adoption of earlier unpinned runs. For the pre-pin pilot, analysis accepts one commit in `runs/pb/pair.log` matching both resolved commits, one startup per arm in `full.log` and `stop.log`, and no resume. This preserves the old selection format and never creates a retrospective training pin. The logs cannot prove that the worktree stayed clean during training.

The evaluation launcher separately pins the clean evaluation revision and input files in `runs/pb/evaluation.json` before the first evaluation. It checks those inputs again for subsequent candidates and splits, and binds cached outputs to the adapter config as well as its weights. The historical SFT scores are a fixed external reference. These checks cover normal launches with these scripts, and assume a dedicated worktree and run directory. Do not use older scripts or Python APIs to write into a pinned run.
