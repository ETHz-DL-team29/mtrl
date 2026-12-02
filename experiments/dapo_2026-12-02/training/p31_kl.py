"""Frozen SFT reference adapter and explicitly approximate sampled k3 loss."""
import torch,time
from peft import get_peft_model_state_dict
from safetensors.torch import load_file
from mtgrpo.common import ROOT
from mtgrpo.dapo_core import log_probabilities

def _switch(policy,name):
 policy.model.set_adapter(name)
 for n,p in policy.model.named_parameters():
  p.requires_grad_(name=='default' and '.default.' in n and 'lora_' in n)

def policy_parameters(policy):
 assert all(not p.requires_grad for n,p in policy.model.named_parameters() if '.R0_ref.' in n)
 pp=[p for n,p in policy.model.named_parameters() if p.requires_grad]
 assert pp and all(not p.requires_grad or ('.default.' in n and 'lora_' in n) for n,p in policy.model.named_parameters())
 return pp

def attach_reference(policy):
 policy.model.load_adapter(str(ROOT/'initial_adapter'),adapter_name='R0_ref',is_trainable=False)
 for module in policy.model.modules():
  if isinstance(module,torch.nn.Dropout):module.p=0.
 policy.model.float();policy._R0_state=load_file(str(ROOT/'initial_adapter/adapter_model.safetensors'))
 _switch(policy,'default');verify_reference(policy);policy_parameters(policy)

def verify_reference(policy):
 actual=get_peft_model_state_dict(policy.model,adapter_name='R0_ref')
 assert actual.keys()==policy._R0_state.keys()
 assert all(torch.equal(v.detach().cpu(),policy._R0_state[k]) for k,v in actual.items()),'Frozen SFT R0 changed'
 assert all(not p.requires_grad for n,p in policy.model.named_parameters() if '.R0_ref.' in n)

def reference_logps(policy,prompt,completion):
 _switch(policy,'R0_ref')
 try:
  with torch.no_grad():ref,_=log_probabilities(policy,prompt,completion,temperature=.7)
  assert torch.isfinite(ref).all()
  return ref.detach()
 finally:_switch(policy,'default')

def kl_terms(new,reference):
 assert new.shape==reference.shape and not reference.requires_grad
 d=reference-new
 return torch.expm1(d)-d
