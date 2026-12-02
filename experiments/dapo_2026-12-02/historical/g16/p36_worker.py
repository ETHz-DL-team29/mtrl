"""Remote-only G16/B32 continuation of the complete G64 step32 state."""
from pathlib import Path
import os,json,time,hashlib,gc,traceback,zipfile,shutil
ROOT=Path('/content/p31_project/g16_continuation');os.chdir(ROOT)
os.environ.update(HF_HOME=str(ROOT/'.cache/huggingface'),TOKENIZERS_PARALLELISM='false',USE_TF='0',USE_FLAX='0')
from mtgrpo.common import read_jsonl,write_json,append_jsonl,sha256
OUT=ROOT/'run';OUT.mkdir(exist_ok=True)
def emit(phase,**kw):
 value=dict(phase=phase,unix=time.time(),**kw);write_json(OUT/'progress.json',value);append_jsonl(OUT/'events.jsonl',value);print(json.dumps(value),flush=True)
def science_files():
 answer={}
 for folder in ['run','data','mtgrpo']:
  for p in (ROOT/folder).rglob('*'):
   if p.is_file() and not any(s in p.parts for s in ['checkpoints','rolling_states','__pycache__']) and p.suffix not in ['.pt','.safetensors','.bin','.tmp']:answer[p.relative_to(ROOT).as_posix()]=p
 for p in ROOT.iterdir():
  if p.is_file() and p.suffix in ['.py','.json'] and p.name!='final_export.json':answer[p.name]=p
 return answer
def scientific_archive(path,scope=None):
 manifest={}
 with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
  for name,p in science_files().items():
   data=p.read_bytes();z.writestr(name,data);manifest[name]=dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
  if scope:z.writestr('checkpoint_evidence_scope.json',json.dumps(scope))
  z.writestr('evidence_manifest.json',json.dumps(manifest))
def split_archive(path,destination):
 parts=[]
 with path.open('rb') as f:
  for i in range(1000):
   b=f.read(6*1024**2)
   if not b:break
   name=f'part_{i:03}.bin';(destination/name).write_bytes(b);parts.append(dict(name=name,bytes=len(b),sha256=hashlib.sha256(b).hexdigest()))
 return dict(bytes=path.stat().st_size,sha256=sha256(path),parts=parts)
def export(evaluation_complete=False):
 path=ROOT/'final_export.zip';scientific_archive(path);dest=ROOT/'export_parts';dest.mkdir(exist_ok=True);info=split_archive(path,dest)
 write_json(ROOT/'final_export.json',dict(info,all_GPU_work_finished=evaluation_complete,evaluation_complete=evaluation_complete,failed=(OUT/'error.json').exists() or (OUT/'final_evaluation_error.json').exists(),unix=time.time()))
def prefix(tag,meta):
 dest=ROOT/'evidence_snapshots'/tag;dest.mkdir(parents=True,exist_ok=False);scope=dict(tag=tag,step=meta['step'],checkpoint_weights_SHA256=meta['weights_sha256'],scope='completed cumulative update prefix, separate complete Adam archive',not_whole_experiment=True)
 path=dest/'prefix.zip';scientific_archive(path,scope);write_json(dest/'info.json',dict(split_archive(path,dest),**scope));tags=json.loads((ROOT/'evidence_snapshot_index.json').read_text());tags.append(tag);write_json(ROOT/'evidence_snapshot_index.json',tags)
def check_outputs(policy,label):
 import torch
 import p31_train as tp,p31_eval as ev
 from transformers import GenerationConfig
 expected=read_jsonl(ROOT/'data'/('cached_'+label+'_dev.jsonl'))[:12];checks=[]
 for start in range(0,12,4):
  rr=expected[start:start+4];enc=ev.encode(policy,rr);eos=policy.model.generation_config.eos_token_id or policy.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
  settings=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=512,repetition_penalty=1.,eos_token_id=eos,pad_token_id=policy.tokenizer.pad_token_id,use_cache=True)
  with torch.inference_mode():generated=policy.model.generate(**enc,generation_config=settings)
  for row,seq in zip(rr,generated):
   ids=seq[enc.input_ids.shape[1]:].tolist();hits=[i for i,t in enumerate(ids) if t in eos];ids=ids[:hits[0]+1] if hits else ids;raw=policy.tokenizer.decode(ids,skip_special_tokens=True);checks.append(dict(id=row['id'],exact=raw==row['raw_output']))
  del generated,enc;gc.collect();torch.cuda.empty_cache()
 assert all(r['exact'] for r in checks),'Restored output compatibility failed before SGD'
 return dict(all_exact=True,checks=checks)
try:
 cfg=json.loads((ROOT/'protocol.json').read_text());budget=json.loads((ROOT/'allocation_budget.json').read_text());execution=json.loads((ROOT/'execution_protocol.json').read_text())
 assert sha256(Path(__file__))==execution['worker_SHA256'];assert all(sha256(ROOT/n)==h for n,h in execution['source_manifest'].items());assert (ROOT/'parent_ready.json').exists() and (ROOT/'prefetch_done.json').exists();assert not (OUT/'started.json').exists()
 write_json(OUT/'started.json',dict(unix=time.time(),worker_SHA256=sha256(Path(__file__)),continuation_of_step=32,no_new_SFT=True,protocol_SHA256=sha256(ROOT/'protocol.json')))
 import torch,numpy as np
 import p31_train as tp
 from mtgrpo.models import Policy,environment_info
 from p31_kl import attach_reference,verify_reference,policy_parameters
 from p31_scorer import Scorer
 from p31_snapshot import make_snapshot
 from sacrebleu.metrics import CHRF
 torch.set_num_threads(4);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
 assert torch.cuda.get_device_capability()>=(8,0) and torch.cuda.get_device_properties(0).total_memory>=22*1024**3
 write_json(OUT/'environment.json',dict(environment_info(),actor_precision='FP32',scorer_precision='BF16',TF32=False))
 tp.SEED=cfg['seed'];train=read_jsonl(ROOT/'data/train.jsonl');dev=read_jsonl(ROOT/'data/fresh_dev.jsonl');assert len(train)==839
 original_sampled=tp.sampled;original_score=tp.score_group;lex=CHRF(word_order=2)
 def sampled(policy,prompt,maximum=512):
  outputs=[]
  for _ in range(2):outputs.extend(original_sampled(policy,prompt,maximum,g=8))
  assert len(outputs)==16;return outputs
 def score_group(scorer,row,outputs):
  result=original_score(scorer,row,outputs);rewards=[]
  for out in outputs:
   cf=lex.sentence_score(out['hypothesis'],[row['reference']]).score/100;out['unused_legacy_length_shaped_reward']=out['reward'];out['reference_chrFpp_fraction']=cf;out['reward']=.5*out['metricx_quality']+.5*cf
   if out['valid']:rewards.append(out['reward'])
  aa,sd=tp.group_advantages(rewards) if rewards else ([],0.);values=[];j=0
  for active in result['loss_active']:values.append(float(aa[j]) if active else 0.);j+=active
  result.update(advantages=values,reward_std=sd,kept=len(rewards)>=2 and sd>1e-6 and result['format_distinct_variants']>=2,G=16,reward_scheme='equal_normalized_MetricX_chrF_no_length_shaping');return result
 tp.sampled=sampled;tp.score_group=score_group
 policy=Policy('cpu',adapter=str(ROOT/'initial_adapter'),trainable=True,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;attach_reference(policy)
 compat={}
 for label,path in [('R0',ROOT/'initial_adapter'),('C64',ROOT/'actor_start_adapter')]:tp.reset(policy,path);compat[label]=check_outputs(policy,label)
 write_json(OUT/'cached_dev_compatibility.json',compat)
 saved=torch.load(ROOT/'parent_complete/optimizer_rng.pt',map_location='cpu',weights_only=False);assert saved['step']==32 and saved['reference_SHA256']==sha256(ROOT/'initial_adapter/adapter_model.safetensors')
 names=[n for n,p in policy.model.named_parameters() if p.requires_grad];assert names==saved['policy_optimizer_parameter_names'] and len(names)==504
 optimizer=torch.optim.AdamW(policy_parameters(policy),lr=1e-6,betas=(.9,.999),eps=1e-8,weight_decay=0.);optimizer.load_state_dict(saved['optimizer']);tp.restore(saved['rng']);tp.STEP=saved['step']
 assert all(float(v['step'])==32 and torch.isfinite(v['exp_avg']).all() and torch.isfinite(v['exp_avg_sq']).all() for v in optimizer.state.values());verify_reference(policy)
 write_json(OUT/'complete_restore_verification.json',dict(passed=True,step=32,own_Adam_and_RNG_restored=True,optimizer_parameter_names_verified=True,parent_weights_SHA256=sha256(ROOT/'actor_start_adapter/adapter_model.safetensors'),reference_SHA256=sha256(ROOT/'initial_adapter/adapter_model.safetensors'),original_optimizer_origin=saved.get('optimizer_origin')));del saved;gc.collect()
 queues={s:sorted([r for r in train if r['stratum']==s],key=lambda r:hashlib.sha256(('p36-coverage/'+r['id']).encode()).hexdigest()) for s in tp.STRATA};positions={s:0 for s in tp.STRATA};attempted=set();points=[];completed=0;generated_tokens=0;last_saved=32;stop_reason='all16batches_complete'
 baseline=json.loads((ROOT/'data/cached_R0_dev_metrics.json').read_text());anchor=json.loads((ROOT/'data/cached_C64_dev_metrics.json').read_text())
 (OUT/'development').mkdir(exist_ok=True);shutil.copy2(ROOT/'data/cached_C64_dev.jsonl',OUT/'development/C64_start.jsonl')
 def failures(score):
  errors=[]
  if score['subsets']['overall']['chrfpp']<anchor['subsets']['overall']['chrfpp']-.3:errors.append('overall:chrF')
  for s in ['general_short','technical_short','technical_medium']:
   if score['subsets'][s]['chrfpp']<max(anchor['subsets'][s]['chrfpp'],baseline['subsets'][s]['chrfpp'])-.5:errors.append(s+':chrF')
  for key in ['truncated','severe_repetition']:
   if score['subsets']['overall'][key]>anchor['subsets']['overall'][key]:errors.append(key)
  return errors
 def promising(score):
  a=score['subsets']['overall'];b=anchor['subsets']['overall'];return not failures(score) and a['bleu']>=b['bleu']+.3 and a['chrfpp']>=b['chrfpp']
 def save_state(folder,tag):
  folder.mkdir(parents=True,exist_ok=False);verify_reference(policy);policy.model.save_pretrained(folder/'adapter',safe_serialization=True,selected_adapters=['default'])
  state=dict(optimizer=optimizer.state_dict(),rng=tp.rng(),step=tp.STEP,arm='online',source_batch=32,G=16,lr=1e-6,beta=.02,stage='G16_B32_own_G64_step32_continuation',seed=tp.SEED,policy_optimizer_parameter_names=names,reference_SHA256=sha256(ROOT/'initial_adapter/adapter_model.safetensors'),actor_start_SHA256=sha256(ROOT/'actor_start_adapter/adapter_model.safetensors'),protocol_SHA256=sha256(ROOT/'protocol.json'),data_SHA256=sha256(ROOT/'data/train.jsonl'),position=dict(source_positions=positions,completed_batches=completed,generated_tokens=generated_tokens,attempted_ids=sorted(attempted)),optimizer_origin='own_G64_step32_Adam_and_RNG_continuation')
  assert all(float(v['step'])==tp.STEP for v in optimizer.state.values());torch.save(state,folder/'optimizer_rng.pt')
  meta=dict(tag=tag,step=tp.STEP,arm='online',stage=state['stage'],weights_sha256=sha256(folder/'adapter/adapter_model.safetensors'),unix=time.time());write_json(folder/'checkpoint.json',meta);return meta
 def checkpoint(tag,rolling):
  score=tp.dev_evaluate(policy,dev,OUT/'development'/(tag+'.jsonl'),tp.STEP,tag);folder=OUT/'checkpoints'/tag;shutil.copytree(rolling,folder);meta=json.loads((folder/'checkpoint.json').read_text());meta['tag']=tag;write_json(folder/'checkpoint.json',meta)
  prefix(tag,meta);emit('snapshot_packaging',tag=tag);make_snapshot(folder,tag,include_optimizer=True);tags=json.loads((ROOT/'snapshot_index.json').read_text());tags.append(tag);write_json(ROOT/'snapshot_index.json',tags)
  point=dict(tag=tag,step=tp.STEP,G=16,source_batch=32,path=str(folder),metrics=score,order=len(points),promising=promising(score),retention_failures=failures(score));points.append(point);write_json(OUT/'points.json',points);emit('checkpoint_durable_in_cloud',tag=tag,step=tp.STEP);return point
 scorer=Scorer();quota=cfg['source_quota_per_batch'];cells=[];left=dict(quota)
 while sum(left.values()):
  for s in tp.STRATA:
   if left[s]:cells.append(s);left[s]-=1
 tp.interleaved_cells=lambda n:cells if n==32 else (_ for _ in ()).throw(AssertionError('Expected32sources'))
 for block in range(16):
  if time.time()>budget['training_deadline_unix']-30*60:stop_reason='fixed_time_reserve_before_new_collection';break
  if generated_tokens>=cfg['target_all_generated_tokens']:stop_reason='matched_generation_token_target_at_complete_batch';break
  try:groups,attempts=tp.collect(policy,scorer,queues,positions,32,f'online_roll_{block:03}',budget['training_deadline_unix']-12*60)
  except AssertionError as ex:
   if str(ex) not in ['Stratum pool exhausted','Collection hit the fixed training cutoff']:raise
   partial_path=OUT/'rollouts'/f'online_roll_{block:03}.jsonl';partial=read_jsonl(partial_path) if partial_path.exists() else [];partial_ids={r['row']['id'] for r in partial};assert not partial_ids&attempted;attempted|=partial_ids;partial_tokens=sum(o['completion_tokens'] for r in partial for o in r['outputs']);generated_tokens+=partial_tokens
   stop_reason=str(ex);write_json(OUT/'collection_stop.json',dict(batch=block+1,reason=stop_reason,no_update_for_incomplete_batch=True,attempted_sources=len(partial),generated_tokens=partial_tokens));break
  ids={r['row']['id'] for r in attempts};assert not ids&attempted;attempted|=ids;generated_tokens+=sum(o['completion_tokens'] for r in attempts for o in r['outputs'])
  if block==0:tp.accumulation_preflight(policy,groups)
  for epoch in range(2):tp.update(policy,optimizer,groups,'online',epoch,1e-6,expect_initial=epoch==0)
  completed=block+1;rolling=OUT/'rolling_states'/f'batch_{completed:03}';save_state(rolling,f'rolling_{completed:03}');write_json(OUT/'rolling_latest.json',dict(step=tp.STEP,path=str(rolling),completed_batches=completed,generated_tokens=generated_tokens,complete=True))
  if completed in [4,8,12,16]:checkpoint(f'g16_step_{tp.STEP:03}',rolling);last_saved=tp.STEP
 if completed and last_saved!=tp.STEP:checkpoint('g16_budget_end',rolling)
 write_json(OUT/'online_stage_summary.json',dict(completed_batches=completed,maximum_batches=16,new_updates=tp.STEP-32,cumulative_step=tp.STEP,G=16,source_batch=32,accepted_unique_sources=completed*32,attempted_unique_sources=len(attempted),generated_tokens=generated_tokens,target_generated_tokens=cfg['target_all_generated_tokens'],stop_reason=stop_reason,no_quality_dip_early_stop=True))
 scorer.close();del scorer,optimizer;gc.collect();torch.cuda.empty_cache()
 def pick(pool):
  if not pool:return None
  best=max(p['metrics']['subsets']['overall']['bleu'] for p in pool);near=[p for p in pool if p['metrics']['subsets']['overall']['bleu']>=best-.1];return max(near,key=lambda p:(p['metrics']['subsets']['overall']['chrfpp'],-p['order']))
 qualified=pick([p for p in points if p['promising']]);measured=qualified or pick([p for p in points if not p['retention_failures']]) or dict(tag='C64_start',step=32,path=str(ROOT/'parent_complete'),metrics=anchor,order=-1)
 decision=dict(selected=qualified,evaluated=measured,qualification_passed=bool(qualified),selection_frozen_unix=time.time(),no_more_SGD=True,confirmation_used_for_selection=False,WMT_used_for_selection=False);write_json(OUT/'final_selection.json',decision)
 verify_reference(policy);del policy;gc.collect();torch.cuda.empty_cache();scores={};final=read_jsonl(ROOT/'data/fresh_final.jsonl')
 for label,path in [('R0',ROOT/'initial_adapter'),('C64',ROOT/'actor_start_adapter'),('candidate',Path(measured['path'])/'adapter')]:
  if label=='candidate' and measured['tag']=='C64_start':shutil.copy2(OUT/'confirmation/C64.jsonl',OUT/'confirmation/candidate.jsonl');scores[label]=scores['C64'];continue
  policy=Policy('cpu',adapter=str(path),trainable=False,checkpointing=False,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;scores[label]=tp.dev_evaluate(policy,final,OUT/'confirmation'/(label+'.jsonl'),measured['step'],label);del policy;gc.collect();torch.cuda.empty_cache()
 write_json(OUT/'confirmation/metrics.json',scores);write_json(ROOT/'final_candidate_ready.json',dict(tag=measured['tag'],adapter_path=str(Path(measured['path'])/'adapter'),adapter_SHA256=sha256(Path(measured['path'])/'adapter/adapter_model.safetensors'),qualification_gate_passed=bool(qualified),selection_role='qualified_development_candidate' if qualified else 'measurement_only_not_promoted',selection_frozen=True,confirmation_complete=True,unix=time.time()))
 from p31_resume_inspect import inspect
 assert inspect()['passed'];write_json(OUT/'summary.json',dict(all_training_finished=True,parent_step=32,new_steps=tp.STEP-32,points=points,decision=decision,training_attempt_ids=sorted(attempted),completed_batches=completed,unix=time.time()));emit('continuation_training_complete',candidate=measured['tag'])
except BaseException as ex:
 write_json(OUT/'error.json',dict(type=type(ex).__name__,message=str(ex),traceback=traceback.format_exc(),unix=time.time()));emit('continuation_failed',error_type=type(ex).__name__)
finally:export()
