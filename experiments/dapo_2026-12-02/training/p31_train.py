COLLECTION_PREFIX='unassigned'
COLLECTION_PREFIX='unassigned'
"""Remote-only paired update screening. This module is copied into the bundle."""
from pathlib import Path
import os,time,json,math,random,gc,hashlib,collections
import numpy as np
import torch
from peft import get_peft_model_state_dict,set_peft_model_state_dict
from safetensors.torch import load_file
from mtgrpo.common import ROOT,read_jsonl,write_json,append_jsonl,sha256
from mtgrpo.models import Policy,environment_info
from mtgrpo.dapo_core import log_probabilities,clipped_terms,group_advantages,soft_length_penalty
from mtgrpo.telemetry import ResourceSampler
from p31_helpers import sampled,preflight,rng,restore,parity,parity_gate
from p31_scorer import Scorer
from p31_kl import attach_reference,reference_logps,verify_reference,kl_terms,policy_parameters
from p31_guard import check
from p31_dev import evaluate as dev_evaluate,metrics
from p31_snapshot import make_snapshot

OUT=ROOT/'run';SEED=2026112731;PARAMS=None;STEP=0
STRATA=['general_short','general_medium','technical_short','technical_medium']
QUOTAS=[(8,3,2,3),(8,3,3,2),(8,4,2,2),(8,3,2,3),(8,3,3,2)]

def emit(phase,**v):
 z=dict(phase=phase,unix=time.time(),**v);write_json(OUT/'progress.json',z);append_jsonl(OUT/'events.jsonl',z);print('P31_'+phase+':'+json.dumps(v),flush=True)

def reset(policy,path):
 state=load_file(str(path/'adapter_model.safetensors'));set_peft_model_state_dict(policy.model,state)
 actual=get_peft_model_state_dict(policy.model)
 assert state.keys()==actual.keys() and all(torch.equal(t,actual[k].detach().cpu()) for k,t in state.items())
 del actual,state;policy.model.eval();random.seed(SEED);np.random.seed(SEED);torch.manual_seed(SEED);torch.cuda.manual_seed_all(SEED)

def score_group(scorer,row,outputs):
 scores=scorer.score(row['source'],[o['hypothesis'] for o in outputs],row['reference']);active=[];rr=[]
 for o,s in zip(outputs,scores):
  reasons=check(row,o['hypothesis']);valid=not o['truncated'] and not s['truncated'] and not any(x in reasons for x in ['empty','exact_source_copy','severe_repetition_heuristic'])
  base=1-min(25,max(0,s['error']))/25 if not s['truncated'] else 0.
  o.update(metricx=s,valid=valid,guard_reasons=reasons,metricx_quality=base,reward=base+soft_length_penalty(o['completion_tokens'],maximum=512,buffer=64));active.append(valid)
  if valid:rr.append(o['reward'])
 adv,std=group_advantages(rr) if rr else (torch.zeros(0),0)
 import re,unicodedata
 variants={tuple(re.findall(r'\w+|[^\w\s]',unicodedata.normalize('NFKC',o['hypothesis']))) for o,v in zip(outputs,active) if v}
 eligible=len(rr)>=2 and std>1e-6 and len(variants)>=2;ii=0;aa=[]
 for valid in active:aa.append(float(adv[ii]) if valid else 0.);ii+=valid
 return dict(advantages=aa,loss_active=active,kept=eligible,reward_std=std,valid_candidates=len(rr),format_distinct_variants=len(variants),eligibility_is_not_semantic_truth=True)

def assess(policy,tag,guard,historical):
 saved=rng();result={};started=time.time()
 try:
  for name,rr in [('guard',guard),('historical',historical)]:
   emit('development',tag=tag,split=name,total=len(rr))
   path=OUT/'development'/tag/(name+'.jsonl');path.parent.mkdir(parents=True,exist_ok=True)
   result[name]=dev_evaluate(policy,rr,path,STEP,tag)
 finally:restore(saved)
 write_json(OUT/'development'/tag/'timing.json',dict(seconds=time.time()-started));emit('development_complete',tag=tag,guard=result['guard']['subsets']['overall'],historical=result['historical']['subsets']['overall'])
 return result

def accepted_gate(score,baseline):
 failures=[]
 for split in ['guard','historical']:
  a=score[split]['subsets'];b=baseline[split]['subsets']
  for cell,tol in [('overall',.3),('general_short',.5),('technical_short',.5),('technical_medium',.5)]:
   if a[cell]['chrfpp']<b[cell]['chrfpp']-tol:failures.append(split+':'+cell+':chrf')
  for metric in ['truncated','severe_repetition']:
   if a['overall'].get(metric,0)>b['overall'].get(metric,0):failures.append(split+':'+metric)
 return not failures,failures

def promising(score,baseline):
 a=score['guard']['subsets']['overall'];b=baseline['guard']['subsets']['overall']
 return a['bleu']>=b['bleu']+.3 and a['chrfpp']>=b['chrfpp']

def pick(points,baseline,require_promising=False):
 valid=[]
 for p in points:
  ok,fail=accepted_gate(p['metrics'],baseline);p['retention_passed']=ok;p['retention_failures']=fail;p['promising']=promising(p['metrics'],baseline)
  if ok and (not require_promising or p['promising']):valid.append(p)
 if not valid:return None
 best=max(p['metrics']['guard']['subsets']['overall']['bleu'] for p in valid)
 near=[p for p in valid if p['metrics']['guard']['subsets']['overall']['bleu']>=best-.1]
 return max(near,key=lambda p:(p['metrics']['guard']['subsets']['overall']['chrfpp'],-p['order']))

def full_snapshot(policy,optimizer,tag,arm,source_batch,lr,stage,position,bank_sha,extra=None):
 verify_reference(policy);dest=OUT/'checkpoints'/tag;dest.mkdir(parents=True,exist_ok=False)
 policy.model.save_pretrained(dest/'adapter',safe_serialization=True,selected_adapters=['default'])
 state=dict(optimizer=optimizer.state_dict(),rng=rng(),step=STEP,arm=arm,source_batch=source_batch,lr=lr,stage=stage,position=position,bank_sha256=bank_sha,seed=SEED,beta=.02,actor_ancestor_step=0,optimizer_origin='fresh_original_SFT_R0_then_own_state_resume',actor_start_SHA256=sha256(ROOT/'actor_start_adapter/adapter_model.safetensors'),reference_SHA256=sha256(ROOT/'initial_adapter/adapter_model.safetensors'),protocol_SHA256=sha256(ROOT/'protocol.json'),data_SHA256=sha256(ROOT/'data/train.jsonl'),policy_optimizer_parameter_names=[n for n,p in policy.model.named_parameters() if p.requires_grad],extra=extra)
 assert len(state['optimizer']['state'])==len(state['policy_optimizer_parameter_names'])==504
 assert all('.default.' in n and '.R0_ref.' not in n for n in state['policy_optimizer_parameter_names'])
 for value in state['optimizer']['state'].values():
  assert float(value['step'])==STEP and torch.isfinite(value['exp_avg']).all() and torch.isfinite(value['exp_avg_sq']).all() and (value['exp_avg_sq']>=0).all()
 torch.save(state,dest/'optimizer_rng.pt');write_json(dest/'checkpoint.json',dict(tag=tag,step=STEP,stage=stage,arm=arm,position=position,weights_sha256=sha256(dest/'adapter/adapter_model.safetensors'),unix=time.time()))
 emit('snapshot_packaging',tag=tag);make_snapshot(dest,tag,include_optimizer=True)
 tags=json.loads((ROOT/'snapshot_index.json').read_text());assert tag not in tags;tags.append(tag);write_json(ROOT/'snapshot_index.json',tags)
 emit('checkpoint_durable_in_cloud',tag=tag,optimizer_included=True)
 return dest

def interleaved_cells(n):
 assert n%80==0;out=[]
 for block in range(n//16):
  remaining=list(QUOTAS[block%5])
  while sum(remaining):
   for i,s in enumerate(STRATA):
    if remaining[i]:out.append(s);remaining[i]-=1
 assert len(out)==n
 return out

def collect(policy,scorer,queues,positions,n,phase,deadline):
 bank=[];attempts=[];started=time.time();cells=interleaved_cells(n)
 while len(bank)<n:
  assert time.time()<deadline,'Collection hit the fixed training cutoff'
  cell=cells[len(bank)];assert positions[cell]<len(queues[cell]),'Stratum pool exhausted'
  row=queues[cell][positions[cell]];positions[cell]+=1
  seed=int.from_bytes(hashlib.sha256(('p31-sample/'+row['id']).encode()).digest()[:4],'big');torch.manual_seed(seed);torch.cuda.manual_seed_all(seed)
  prompt=policy.prompt_ids(row,max_prompt_tokens=1024);outputs=sampled(policy,prompt);quality=score_group(scorer,row,outputs)
  record=dict(row=row,prompt_ids=prompt[0].cpu().tolist(),outputs=outputs,seed=seed,phase=phase,attempt_index=sum(positions.values()),**quality)
  if quality['kept']:
   details=[]
   for o,valid in zip(outputs,quality['loss_active']):
    if not valid:continue
    ids=torch.tensor(o['completion_ids'],device='cuda')
    with torch.no_grad():old,_=log_probabilities(policy,prompt,ids)
    ref=reference_logps(policy,prompt,ids);details.extend((old.cpu()-torch.tensor(o['sampler_logps'])).tolist())
    o['teacher_old_logps']=old.tolist();o['reference_logps']=ref.tolist()
   record['probability_parity']=parity(details);parity_gate(record['probability_parity']);bank.append(record)
  attempts.append(record);append_jsonl(OUT/'rollouts'/f'{phase}.jsonl',record)
  emit('collecting',collection=phase,accepted=len(bank),target=n,attempted=len(attempts),generated_tokens=sum(o['completion_tokens'] for x in attempts for o in x['outputs']))
  gc.collect();torch.cuda.empty_cache()
 write_json(OUT/'rollouts'/f'{phase}_timing.json',dict(seconds=time.time()-started,accepted=len(bank),attempted=len(attempts),generated_tokens=sum(o['completion_tokens'] for x in attempts for o in x['outputs'])))
 return bank,attempts

def samples(groups,limit=None):
 result=[]
 for group in groups:
  for j,(o,adv,valid) in enumerate(zip(group['outputs'],group['advantages'],group['loss_active'])):
   if valid:
    ids=o['completion_ids'][:limit] if limit else o['completion_ids'];n=len(ids)
    result.append(dict(prompt=group['prompt_ids'],ids=ids,old=o['teacher_old_logps'][:n],ref=o['reference_logps'][:n],adv=adv,id=group['row']['id'],candidate=j))
 return result

def term(policy,x,total):
 prompt=torch.tensor([x['prompt']],device='cuda');ids=torch.tensor(x['ids'],device='cuda');old=torch.tensor(x['old'],device='cuda');ref=torch.tensor(x['ref'],device='cuda')
 lp,_=log_probabilities(policy,prompt,ids);pg,stats=clipped_terms(lp,old,x['adv'],low=.2,high=.28);kt=kl_terms(lp,ref);assert torch.isfinite(pg).all() and torch.isfinite(kt).all()
 return (pg.sum()+.02*kt.sum())/total,pg,kt,stats,lp

def accumulation_preflight(policy,bank):
 # Compare full parameter gradients: sum two short losses then backward,
 # versus backward each sum/one shared token denominator. No optimizer step.
 xs=samples(bank[:1],limit=24)[:2];assert len(xs)==2;total=sum(len(x['ids']) for x in xs);params=policy_parameters(policy)
 policy.model.zero_grad(set_to_none=True);losses=[term(policy,x,total)[0] for x in xs];sum(losses).backward()
 saved=[p.grad.detach().cpu().clone() if p.grad is not None else None for p in params];loss_joint=sum(float(x.detach()) for x in losses);del losses
 policy.model.zero_grad(set_to_none=True);loss_acc=0.
 for x in xs:
  loss=term(policy,x,total)[0];loss_acc+=float(loss.detach());loss.backward()
 diff=denom=0.;maxabs=0.
 for p,q in zip(params,saved):
  assert (p.grad is None)==(q is None)
  if q is not None:
   g=p.grad.detach().cpu();diff+=float((g-q).double().square().sum());denom+=float(q.double().square().sum());maxabs=max(maxabs,float((g-q).abs().max()))
 relative=math.sqrt(diff/max(denom,1e-30));assert relative<=1e-4 and abs(loss_joint-loss_acc)<1e-6
 policy.model.zero_grad(set_to_none=True);del saved;gc.collect();torch.cuda.empty_cache();verify_reference(policy)
 result=dict(passed=True,full_parameter_gradient_relative_l2=relative,max_abs_gradient_delta=maxabs,shared_denominator=total,loss_joint=loss_joint,loss_accumulated=loss_acc,no_optimizer_update=True)
 write_json(OUT/'preflight/accumulation.json',result);emit('accumulation_preflight_passed',**result)

def update(policy,optimizer,groups,arm,epoch,lr,expect_initial=False):
 global STEP
 st=time.time();xs=samples(groups);total=sum(len(x['ids']) for x in xs);assert total>0
 for g in optimizer.param_groups:g['lr']=lr
 optimizer.zero_grad(set_to_none=True);lossvalue=pgvalue=klvalue=ratios=clips=ratio_delta=0.
 params=policy_parameters(policy);before=[p.detach().clone() for p in params] if expect_initial else None
 for x in xs:
  loss,pg,kt,stats,lp=term(policy,x,total);loss.backward();lossvalue+=float(loss.detach());pgvalue+=float(pg.detach().sum())/total;klvalue+=float(kt.detach().sum())/total;ratios+=float(stats['ratio'].sum());clips+=float(stats['clip_active'].sum());ratio_delta=max(ratio_delta,float((stats['ratio']-1).abs().max()))
  append_jsonl(OUT/'new_logps'/f'{arm}.jsonl',dict(update=STEP+1,id=x['id'],candidate=x['candidate'],advantage=x['adv'],old_logps=x['old'],reference_logps=x['ref'],new_logps=lp.detach().tolist(),total_optimizer_batch_active_tokens=total))
 if expect_initial:assert ratio_delta<=.0005,'Initial behavior-policy ratio mismatch'
 norm=float(torch.nn.utils.clip_grad_norm_(params,1.));assert math.isfinite(norm) and norm>0
 optimizer.step();torch.cuda.synchronize();STEP+=1;delta=None
 if before is not None:
  delta=math.sqrt(sum(float((p.detach()-q).square().sum()) for p,q in zip(params,before)));assert delta>0;del before
 entry=dict(arm=arm,step=STEP,epoch=epoch,source_ids=[x['row']['id'] for x in groups],distinct_sources=len(groups),active_candidates=len(xs),active_tokens=total,learning_rate=lr,loss=lossvalue,policy_loss=pgvalue,mean_sampled_k3=klvalue,grad_norm=norm,clip_fraction=clips/total,ratio_mean=ratios/total,max_ratio_delta=ratio_delta,parameter_l2_delta=delta,seconds=time.time()-st,peak_allocated=torch.cuda.max_memory_allocated())
 append_jsonl(OUT/'updates'/f'{arm}.jsonl',entry);emit('optimizer_update',**entry);optimizer.zero_grad(set_to_none=True)

def collect_online_block(policy,scorer,queues,positions,roll,deadline):
 # Use exactly one quota tuple, with no source revisits. This helper shares the
 # same collection implementation by temporarily constructing a short cell list.
 original=globals()['interleaved_cells'];quota=QUOTAS[roll%5]
 def cells(n):
  assert n==16;left=list(quota);out=[]
  while sum(left):
   for i,s in enumerate(STRATA):
    if left[i]:out.append(s);left[i]-=1
  return out
 globals()['interleaved_cells']=cells
 try:return collect(policy,scorer,queues,positions,16,f'{COLLECTION_PREFIX}_roll_{roll:03}',deadline)
 finally:globals()['interleaved_cells']=original
