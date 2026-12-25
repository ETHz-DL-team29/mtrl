# Translation policy updates on a single 12 GiB GPU

The paper's compute comparison uses estimated FLOPs at measured translation quality.
This short benchmark asks how much of a reduction in update work translates into
elapsed time on one GeForce RTX 4070 SUPER. It does not measure final quality.

## Two independent switches

- `algorithm.reuse_first_epoch_logprobs: true` saves the detached log probability
  of each sampled token during the first PPO epoch. All groups finish backward
  before the optimizer steps. Later epochs read the frozen values. This removes
  one forward per update from both execution and the FLOP estimate. It also skips
  entropy calculation in earlier epochs when the entropy bonus is zero. Use a
  deterministic policy with dropout disabled. Entropy masks, packed translation
  prefixes and single-epoch updates are rejected. KL reference passes are separate.
- `--env local_4070SAdaptive_12G` uses four rows per micro-batch when the longest
  padded input (prompt plus completion) has at most 112 tokens and two otherwise.
  This conservative cutoff leaves room for the resident MetricX process on the
  tested batches. It is a hardware preset, with no guarantee for other lengths,
  model sizes or workloads. Changing micro-batch width alone earns no FLOP credit.

Existing runs keep the old execution path. Both switches preserve the sampled
group size, number of optimizer steps and per-sequence weighting. GPU rounding
and nondeterministic kernels can change subsequent samples even with the same seed.

## Reproduce

Use the training environment and processed data from [training.md](training.md)
and the seed-zero Qwen3.5-2B SFT adapter at step 11576. Use an idle GPU and fresh
benchmark run directories. The normal runner resumes existing checkpoints.
Run from the repository root in Bash.

```bash
export PYTHONPATH="$PWD/src" OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1
cfg=configs/train/performance
python scripts/run_experiments.py --env local_4070S_12G --skip-data --no-eval \
  "$cfg"/{standard,standard_reuse,shared_prompt_reuse,shared_prompt}.yaml
python scripts/run_experiments.py --env local_4070SAdaptive_12G --skip-data --no-eval \
  "$cfg"/{shared_prompt_adaptive,standard_adaptive}.yaml
MTRL_POLICY_REPLAY=1 python -m pytest -q -s tests/test_policy_replay_gpu.py > runs/replay.log
python scripts/summarize_policy_benchmark.py
```

For optional whole-card memory measurements, start the following in another
terminal before the first runner and stop it after the second. Summarize on
the same host before copying logs or resuming. The script matches local GPU
timestamps to the modification times of the resolved configuration and final
training log. A 250 ms sample can miss brief peaks.

```bash
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu,power.draw \
  --format=csv,noheader,nounits -lms 250 > runs/card.csv
```

Each online run uses seed 0, BF16, one prompt, eight translations, sequence
averaging, two PPO epochs, learning rate 5e-6 and no KL. The shared-prompt
method encodes the common prompt once without gradients per pass. Both methods
update on all eight translations. Timing excludes the first two of 14 steps.
`sec_policy` spans mask construction, separate old/reference forwards when needed,
both backward passes and optimizer steps. The legacy `sec_update` starts later.
`sec` adds generation, scoring and rollout handling. It excludes model loading,
log writes, post-step cache release, checkpoints and evaluation. PF is the sum
of the generation, scoring and update estimates divided by 10^15. It omits
padding, recomputation and kernel overhead.

The opt-in replay generates and scores each group once from the SFT adapter.
Each variant receives the same tokens and rewards, a fresh optimizer state and
the original adapter. Order reverses on alternating groups. Group zero warms
all paths. Only the next six groups contribute to timing. This controls for
length differences in online runs. No replay checkpoint is written.
