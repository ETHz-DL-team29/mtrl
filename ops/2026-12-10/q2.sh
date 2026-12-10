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
until grep -q "ALL DONE" runs/_ops/2026-12-10/q1.log; do sleep 30; done
git pull -q; echo "=== $(date "+%F %T") q2 begins at $(git log --oneline -1)"

# 1. GRPO without gate (seed 0), val-best and last checkpoint on ntrex_dev
job $PY scripts/train.py $C/reward/no_gate.yaml
s=$(valbest reward_no_gate); echo "reward_no_gate val-best step $s"
ev reward/no_gate $(ck reward_no_gate $s) reward_no_gate_s$s
ev reward/no_gate $(ck reward_no_gate 999) reward_no_gate_s999

# 2. #25: SFT with the model's own reasoning kept (masked) vs plain SFT on the same segments
git pull -q; echo "=== $(date "+%F %T") at $(git log --oneline -1)"
if [ -f $C/issue25/sft_reasoning.yaml ]; then
  [ -f runs/issue25_reasoning/eval/wmt_train/rollouts.jsonl ] || \
    job $PY scripts/eval_adapter.py $C/issue25/reasoning_gen.yaml --base --split wmt_train --limit 1000 --name issue25_reasoning
  job $PY scripts/train.py $C/issue25/sft_reasoning.yaml
  job $PY scripts/train.py $C/issue25/sft_plain.yaml
  for arm in reasoning plain; do
    ev issue25/sft_reasoning $(ck issue25_sft_$arm 999) issue25_sft_${arm}_think
    ev issue25/sft_plain $(ck issue25_sft_$arm 999) issue25_sft_${arm}_nothink
  done
else
  echo "[skip] #25 configs not on main yet"
fi
echo "=== ALL DONE"
