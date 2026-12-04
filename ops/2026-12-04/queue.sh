#!/usr/bin/env bash
# Overnight 2026-12-04, ~7 h: Exp I v1 (configs/train/exp1_v1/, lr 5e-6): DAPO from SFT, GRPO from SFT
# seeds 1 and 2, GRPO and DAPO from base; Exp II candidate A (configs/train/exp2/ppo1.yaml);
# then the val-best checkpoint (val chrF++) of each on ntrex_dev.
# GRPO from SFT seed 0 is rlfix_lr5e-6_v2 (same config). Each job runs even if an earlier one failed.
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }

RUNS="exp1_v1/dapo_from_sft:v1_dapo_from_sft exp1_v1/grpo_from_sft_seed1:v1_grpo_from_sft_seed1 exp1_v1/grpo_from_sft_seed2:v1_grpo_from_sft_seed2 exp1_v1/grpo:v1_grpo exp1_v1/dapo:v1_dapo exp2/ppo1:exp2_ppo1"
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
