#!/usr/bin/env bash
# 2026-12-10 q1: gate probe set (score only, no training). ~/mtrl main 2db8d51.
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
job $PY runs/_ops/2026-12-10/gate_probe.py
for t in ref copy otherlang trunc double mixed; do
  job $PY_SCORE scripts/score.py --config runs/gate_probe_$t/eval/ntrex_dev/score.yaml
done
echo "=== ALL DONE"
