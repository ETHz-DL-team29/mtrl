#!/usr/bin/env bash
# Optional helper for the isolated review worktree, sharing the run directory.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD/src" HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
py="$HOME/miniforge3/envs/mtrl/bin/python"
trap 'echo "$(date -Is) after-pair exit $?"' EXIT
while tmux has-session -t '=pb_seed0' 2>/dev/null; do sleep 20; done
"$py" scripts/prompt_budget/analyze.py freeze
echo "$(date -Is) replay"
if ! "$py" -u scripts/prompt_budget/replay.py >runs/pb/replay.log 2>&1; then
  echo 'Probe failed; keep dev evaluation independent'
  tail -12 runs/pb/replay.log
fi
echo "$(date -Is) dev"
"$py" -u scripts/prompt_budget/evaluate.py ntrex_dev >runs/pb/dev.log 2>&1
echo "$(date -Is) dev complete"
