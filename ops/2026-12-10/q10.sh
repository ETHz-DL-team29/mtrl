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
until grep -q "ALL DONE" runs/_ops/2026-12-10/q9.log; do sleep 30; done
echo "=== $(date "+%F %T") q10 begins at $(git log --oneline -1)"
# quality vs compute with repetition penalty 1.1 (ntrex_dev): GRPO, prompt once without gradient, SFT continued
for s in 199 399 599; do
  ev decoding/rep_penalty $(ck rlfix_lr5e-6_v2 $s) rlfix_s${s}_rep_penalty
  ev decoding/rep_penalty $(ck exp2_shared_prefix $s) exp2_shared_prefix_s${s}_rep_penalty
done
for s in 11999 12599 13199 13799; do ev decoding/rep_penalty $(ck v1_sft_cont $s) v1_sft_cont_s${s}_rep_penalty; done
echo "=== ALL DONE"
