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
git pull -q; echo "=== $(date "+%F %T") q5 begins at $(git log --oneline -1)"
last() { ls -d runs/$1/ckpt/step_* | sort | tail -1; }
# #25 follow-up: GRPO thinking on vs off from the SFT with reasoning in the loss
for arm in think nothink; do
  job $PY scripts/train.py $C/issue25/grpo_$arm.yaml
  s=$(valbest issue25_grpo_$arm); echo "issue25_grpo_$arm val-best step $s"
  ev issue25/grpo_$arm $(ck issue25_grpo_$arm $s) issue25_grpo_${arm}_s$s
  l=$(last issue25_grpo_$arm); ev issue25/grpo_$arm $l issue25_grpo_${arm}_last
done
echo "=== ALL DONE"
