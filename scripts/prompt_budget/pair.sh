#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD/src" HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 MTRL_ENV=local_4070SAdaptive_12G
py="$HOME/miniforge3/envs/mtrl/bin/python"
mkdir -p runs/pb
exec 9>runs/pb/lock
flock -n 9 || exit 1
trap 'echo "$(date -Is) exit $?"' EXIT
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader)"
git diff --exit-code HEAD --
git rev-parse HEAD
"$py" scripts/prompt_budget/analyze.py pin
sha256sum runs/exp1_sft/ckpt/step_011576/adapter/adapter_model.safetensors
"$py" - <<'PY'
from dataclasses import asdict
from mtrl.common.train_config import load_train_config
def load(name):
    r=load_train_config(f'configs/train/prompt_budget/{name}.yaml','local_4070SAdaptive_12G')
    assert r.env.train['short_batch']==dict(micro_batch=4,max_tokens_per_row=112)
    c=asdict(r.train)
    assert c.pop('run_name')=='pb_'+name+'_0'
    c.pop('notes')
    assert c['algorithm'].pop('shared_prefix')==(name=='stop')
    return c
a=load('full')
assert a==load('stop') and a['seed']==0 and a['schedule']['steps']==1000
assert a['algorithm']['reuse_first_epoch_logprobs'] and a['algorithm']['group']==8
print(a)
PY
for arm in full stop; do
  "$py" scripts/prompt_budget/analyze.py guard
  echo "$(date -Is) start $arm $(git rev-parse HEAD)"
  if [[ ! -f runs/pb_${arm}_0/ckpt/step_000999/adapter/adapter_model.safetensors ]]; then
    "$py" -u scripts/train.py configs/train/prompt_budget/"$arm".yaml --env "$MTRL_ENV" >> "runs/pb/$arm.log" 2>&1
  fi
  test -f "runs/pb_${arm}_0/ckpt/step_000999/adapter/adapter_model.safetensors"
  "$py" scripts/prompt_budget/analyze.py guard
  echo "$(date -Is) finished $arm"
done
