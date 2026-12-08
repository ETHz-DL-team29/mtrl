#!/usr/bin/env bash
# 2026-12-09 q1: #23 equal-compute SFT (v1_sft_cont), commit 2f426f0 on exp/sft-equal-compute (9862e9c OOMed at step 11697 with micro-batch 2; resumes from s11599)
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
job $PY scripts/train.py configs/train/exp1_v1/sft_cont.yaml
echo "=== $(date "+%F %T") ALL DONE"
