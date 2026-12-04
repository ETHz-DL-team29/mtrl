#!/usr/bin/env bash
# Overnight 2026-12-04, part 3: after queue2.sh (tmux v2) ends, Exp II candidates A + C together,
# then its val-best checkpoint on ntrex_dev (the checkout is already on the down-sampling code).
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
while tmux has-session -t v2 2>/dev/null; do sleep 60; done
job $PY scripts/train.py configs/train/exp2/ppo1_downsample4.yaml
run=exp2_ppo1_downsample4
step=$($PY - "$run" <<"PYEOF"
import json, sys
from pathlib import Path
run = sys.argv[1]
saved = {int(p.name[5:]) for p in Path(f"runs/{run}/ckpt").glob("step_*")}
val = [v for v in map(json.loads, open(f"runs/{run}/val_log.jsonl")) if v["step"] in saved]
print(max(val, key=lambda v: v["val_chrf"])["step"])
PYEOF
) || { echo "[select] $run: no checkpoint with validation"; exit 1; }
name=${run}_s$step
echo "[select] $run val-best (val chrF++) step $step"
job $PY scripts/eval_adapter.py configs/train/exp2/ppo1_downsample4.yaml --adapter runs/$run/ckpt/step_$(printf %06d $step)/adapter --split ntrex_dev --name $name
job $PY_SCORE scripts/score.py --config runs/$name/eval/ntrex_dev/score.yaml
echo "=== $(date "+%F %T") ALL DONE"
