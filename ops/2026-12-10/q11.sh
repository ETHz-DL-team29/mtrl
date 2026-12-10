#!/usr/bin/env bash
# 2026-12-10 q2 (after q1): gate ablation GRPO (#41), then #25 reasoning-prefix SFT (#42).
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
ev() {  # config adapter_dir name
    [ -f runs/$3/eval/ntrex_dev/scores.jsonl ] && { echo "[skip] $3"; return; }
    job $PY scripts/eval_adapter.py $C/$1.yaml --adapter $2/adapter --split ntrex_dev --name $3 \
      && job $PY_SCORE scripts/score.py --config runs/$3/eval/ntrex_dev/score.yaml
}
valbest() {
    $PY - "$1" <<"PYEOF"
import json, sys
from pathlib import Path
run = sys.argv[1]
saved = {int(p.name[5:]) for p in Path(f"runs/{run}/ckpt").glob("step_*")}
val = [v for v in map(json.loads, open(f"runs/{run}/val_log.jsonl")) if v["step"] in saved]
print(max(val, key=lambda v: v["val_chrf"])["step"])
PYEOF
}
ck() { echo runs/$1/ckpt/step_$(printf %06d $2); }
git pull -q; echo "=== $(date "+%F %T") q11 begins at $(git log --oneline -1)"
# GRPO on Tower-Plus-2B (en-cs, en-is): released model with our eval pipeline, then GRPO, val-best and last
[ -f runs/tower_base/eval/ntrex_dev/scores.jsonl ] || { job $PY scripts/eval_adapter.py $C/tower/grpo.yaml --base --name tower_base \
  && job $PY_SCORE scripts/score.py --config runs/tower_base/eval/ntrex_dev/score.yaml; }
job $PY scripts/train.py $C/tower/grpo.yaml
s=$(valbest tower_grpo); echo "tower_grpo val-best step $s"
ev tower/grpo $(ck tower_grpo $s) tower_grpo_s$s
l=$(ls -d runs/tower_grpo/ckpt/step_* | sort | tail -1); [ "$l" = "$(ck tower_grpo $s)" ] || ev tower/grpo $l tower_grpo_last
echo "=== ALL DONE"
