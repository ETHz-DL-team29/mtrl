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
echo "=== $(date "+%F %T") q9 begins at $(git log --oneline -1)"
wmt() {  # config adapter_dir name
    [ -f runs/$3/eval/wmt26_test_sent/scores.jsonl ] && { echo "[skip] wmt $3"; return; }
    job $PY scripts/eval_adapter.py $C/$1.yaml --adapter $2/adapter --split wmt26_test --doc-split --max-new-tokens 2048 --batch-size 32 --name $3 \
      && job $PY_SCORE scripts/score.py --config runs/$3/eval/wmt26_test_sent/score.yaml
}
# WMT26 (990 documents) with repetition penalty 1.1, seed-0 systems of 2026-12-09/10
wmt decoding/rep_penalty $(ck exp1_sft 11576) exp1_sft_s11576_rep_penalty
wmt decoding/rep_penalty $(ck v1_sft_cont 14399) v1_sft_cont_s14399_rep_penalty
wmt decoding/rep_penalty $(ck rlfix_lr5e-6_v2 799) rlfix_s799_rep_penalty
wmt decoding/rep_penalty $(ck exp2_shared_prefix 999) exp2_shared_prefix_s999_rep_penalty
wmt decoding/rep_penalty $(ck reward_no_gate 899) reward_no_gate_s899_rep_penalty
echo "=== ALL DONE"
