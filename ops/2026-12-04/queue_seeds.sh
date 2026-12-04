#!/usr/bin/env bash
# 2026-12-04 day, ~3.3 h: seeds 1 and 2 for Exp II C (down-sampling 8 -> 4) and A + C,
# then the val-best checkpoint (val chrF++) of each on ntrex_dev.
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }

RUNS="exp2/downsample4_seed1:exp2_downsample4_seed1 exp2/downsample4_seed2:exp2_downsample4_seed2 exp2/ppo1_downsample4_seed1:exp2_ppo1_downsample4_seed1 exp2/ppo1_downsample4_seed2:exp2_ppo1_downsample4_seed2"
for pair in $RUNS; do job $PY scripts/train.py $C/${pair%%:*}.yaml; done

for pair in $RUNS; do
    c=${pair%%:*}; run=${pair#*:}
    step=$($PY - "$run" <<"PYEOF"
import json, sys
from pathlib import Path
run = sys.argv[1]
saved = {int(p.name[5:]) for p in Path(f"runs/{run}/ckpt").glob("step_*")}
val = [v for v in map(json.loads, open(f"runs/{run}/val_log.jsonl")) if v["step"] in saved]
print(max(val, key=lambda v: v["val_chrf"])["step"])
PYEOF
) || { echo "[select] $run: no checkpoint with validation, skipped"; continue; }
    name=${run}_s$step
    echo "[select] $run val-best (val chrF++) step $step"
    job $PY scripts/eval_adapter.py $C/$c.yaml --adapter runs/$run/ckpt/step_$(printf %06d $step)/adapter --split ntrex_dev --name $name
    job $PY_SCORE scripts/score.py --config runs/$name/eval/ntrex_dev/score.yaml
done
echo "=== $(date "+%F %T") ALL DONE"
