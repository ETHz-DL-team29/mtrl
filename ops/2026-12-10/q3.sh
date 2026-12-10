#!/usr/bin/env bash
# 2026-12-10 q3 (after q2): gradient through the prompt (decomposition), Tower-Plus-2B reference point.
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
O=runs/_ops/2026-12-10
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
until grep -q "ALL DONE" $O/q2.log; do sleep 30; done
echo "=== $(date "+%F %T") q3 begins at $(git log --oneline -1)"
export PYTHONPATH=src
job $PY $O/grad_decomp.py runs/exp1_sft/ckpt/step_011576/adapter sft_start 40
job $PY $O/grad_decomp.py runs/rlfix_lr5e-6_v2/ckpt/step_000799/adapter grpo_s799 40
job $PY $O/llm_mt_eval.py Unbabel/Tower-Plus-2B tower_plus_2b \
  && job $PY_SCORE scripts/score.py --config runs/tower_plus_2b/eval/ntrex_dev/score.yaml
echo "=== ALL DONE"
