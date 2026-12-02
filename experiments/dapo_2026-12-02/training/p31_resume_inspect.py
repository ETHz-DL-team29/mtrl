"""Inspect only checksum-bound states created by this experiment, on Colab CPU."""
from pathlib import Path
import json,hashlib,gc,time
ROOT=Path('/content/p88_night')
def inspect():
 import torch
 from mtgrpo.common import sha256,write_json
 tags=json.loads((ROOT/'snapshot_index.json').read_text());proof=[]
 for tag in tags:
  folder=ROOT/'run/checkpoints'/tag;meta=json.loads((folder/'checkpoint.json').read_text());info=json.loads((ROOT/'snapshots'/tag/'info.json').read_text())
  assert info['optimizer_included'] and all(sha256(folder/n)==h for n,h in info['files'].items())
  saved=torch.load(folder/'optimizer_rng.pt',map_location='cpu',weights_only=False);opt=saved['optimizer'];names=saved['policy_optimizer_parameter_names']
  assert saved['step']==meta['step'] and saved['beta']==.02 and saved['reference_SHA256']==sha256(ROOT/'initial_adapter/adapter_model.safetensors')
  assert saved['actor_start_SHA256']==sha256(ROOT/'actor_start_adapter/adapter_model.safetensors') and saved['data_SHA256']==sha256(ROOT/'data/train.jsonl')
  assert len(opt['state'])==len(names)==504 and set(saved['rng'])=={'torch','cuda','python','numpy'}
  elements=0
  for value in opt['state'].values():
   assert float(value['step'])==saved['step'] and torch.isfinite(value['exp_avg']).all() and torch.isfinite(value['exp_avg_sq']).all() and (value['exp_avg_sq']>=0).all();elements+=value['exp_avg'].numel()
  assert elements==119734272 and all('.default.' in n and '.R0_ref.' not in n for n in names)
  proof.append(dict(tag=tag,step=saved['step'],Adam_moments_finite=True,optimizer_RNG_and_reference_verified=True,trainable_elements=elements,archive_sha256=info['sha256']))
  del saved,opt;gc.collect()
 result=dict(passed=True,checkpoints=proof,own_states_only=True,CPU_inspection_in_Colab=True,unix=time.time());write_json(ROOT/'run/resume_state_inspection.json',result);return result
if __name__=='__main__':print(json.dumps(inspect()),flush=True)
