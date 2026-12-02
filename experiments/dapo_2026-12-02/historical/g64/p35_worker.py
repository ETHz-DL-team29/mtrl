"""Remote-only paired DAPO comparison from original SFT R0, on fresh heldouts."""
from pathlib import Path
import os,json,time,hashlib,copy,gc,traceback,zipfile,math
ROOT=Path('/content/p31_project/largegroup_followup');os.chdir(ROOT)
os.environ.update(HF_HOME='/content/p31_project/.cache/huggingface',TOKENIZERS_PARALLELISM='false',USE_TF='0',USE_FLAX='0')
from mtgrpo.common import read_jsonl,write_json,append_jsonl,sha256
OUT=ROOT/'run';OUT.mkdir(exist_ok=True)
def emit(phase,**kw):
 value=dict(phase=phase,unix=time.time(),**kw);write_json(OUT/'progress.json',value);append_jsonl(OUT/'events.jsonl',value);print(json.dumps(value),flush=True)
def prefix(tag,checkpoint):
 destination=ROOT/'evidence_snapshots'/tag;destination.mkdir(parents=True,exist_ok=False)
 scope=dict(tag=tag,step=checkpoint['step'],checkpoint_weights_SHA256=checkpoint['weights_sha256'],scope='completed update prefix, separate linked model/Adam archive',not_whole_experiment=True)
 files={}
 for folder in ['run','data','mtgrpo']:
  for p in (ROOT/folder).rglob('*'):
   if p.is_file() and 'checkpoints' not in p.parts and '__pycache__' not in p.parts and not ('mixtures' in p.parts and 'adapter' in p.parts):files[p.relative_to(ROOT).as_posix()]=p
 for p in ROOT.iterdir():
  if p.is_file() and p.suffix in ['.py','.json'] and p.name!='final_export.json':files[p.name]=p
 manifest={name:dict(bytes=p.stat().st_size,sha256=sha256(p)) for name,p in files.items()}
 archive=destination/'prefix.zip'
 with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
  for name,p in files.items():z.write(p,name)
  z.writestr('checkpoint_evidence_scope.json',json.dumps(scope));z.writestr('evidence_manifest.json',json.dumps(manifest))
 data=archive.read_bytes();parts=[]
 for i,start in enumerate(range(0,len(data),6*1024**2)):
  block=data[start:start+6*1024**2];name=f'part_{i:03}.bin';(destination/name).write_bytes(block);parts.append(dict(name=name,bytes=len(block),sha256=hashlib.sha256(block).hexdigest()))
 write_json(destination/'info.json',dict(scope,bytes=len(data),sha256=sha256(archive),parts=parts))
 tags=json.loads((ROOT/'evidence_snapshot_index.json').read_text());tags.append(tag);write_json(ROOT/'evidence_snapshot_index.json',tags)
def export():
 archive=ROOT/'final_export.zip'
 with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
  for folder in ['run','data','mtgrpo']:
   for p in (ROOT/folder).rglob('*'):
    if p.is_file() and 'checkpoints' not in p.parts and '__pycache__' not in p.parts and not ('mixtures' in p.parts and 'adapter' in p.parts):z.write(p,p.relative_to(ROOT).as_posix())
  for p in ROOT.iterdir():
   if p.is_file() and p.suffix in ['.py','.json'] and p.name!='final_export.json':z.write(p,p.name)
 data=archive.read_bytes();parts=[];folder=ROOT/'export_parts';folder.mkdir(exist_ok=True)
 for i,start in enumerate(range(0,len(data),6*1024**2)):
  block=data[start:start+6*1024**2];name=f'part_{i:03}.bin';(folder/name).write_bytes(block);parts.append(dict(name=name,bytes=len(block),sha256=hashlib.sha256(block).hexdigest()))
 write_json(ROOT/'final_export.json',dict(bytes=len(data),sha256=sha256(archive),parts=parts,all_GPU_work_finished=True,scientific_stage_closed=True,failed=(OUT/'error.json').exists(),unix=time.time()))
try:
 cfg=json.loads((ROOT/'implementation_protocol.json').read_text());design=json.loads((ROOT/'design_protocol.json').read_text());budget=json.loads((ROOT/'resume_allocation_budget.json').read_text());resume=json.loads((ROOT/'resume_execution_protocol.json').read_text())
 assert sha256(Path(__file__))==resume['worker_SHA256'] and all(sha256(ROOT/n)==h for n,h in cfg['source_manifest'].items())
 assert not (OUT/'resume_started.json').exists() and (ROOT/'prefetch_done.json').exists() and (ROOT/'G8_pass2_adapter_ready.json').exists()
 assert time.time()<budget['training_deadline_unix']-40*60
 write_json(OUT/'resume_started.json',dict(unix=time.time(),worker_SHA256=sha256(Path(__file__)),resume_protocol_SHA256=sha256(ROOT/'resume_execution_protocol.json'),inherited_G8_steps=20,no_candidate_bank_regeneration=True))
 import torch,numpy as np,shutil
 import p31_train as tp
 import p31_eval as ev
 from mtgrpo.models import Policy
 from p31_kl import attach_reference,policy_parameters,verify_reference
 from p31_scorer import Scorer
 from sacrebleu.metrics import CHRF
 from transformers import GenerationConfig
 from p34_mix import construct_mix
 torch.set_num_threads(4);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
 write_json(OUT/'resume_environment.json',dict(torch=torch.__version__,GPU=torch.cuda.get_device_name(),VRAM=torch.cuda.get_device_properties(0).total_memory,actor_precision='FP32',TF32=False))
 assert torch.cuda.get_device_capability()>=(8,0) and torch.cuda.get_device_properties(0).total_memory>=22*1024**3
 tp.SEED=design['seed'];train=read_jsonl(ROOT/'data/train.jsonl');dev=read_jsonl(ROOT/'data/fresh_dev.jsonl')
 points=json.loads((OUT/'inherited_pause/paused_execution.json').read_text())['points']
 for p in points:p['trained_in_previous_session']=p['tag'].startswith('G8_')
 CURRENT_G=8
 original_sampled=tp.sampled;original_score=tp.score_group;lexmetric=CHRF(word_order=2)
 def sampled(policy,prompt,maximum=512):
  outputs=[]
  for _ in range(CURRENT_G//8):outputs.extend(original_sampled(policy,prompt,maximum,g=8))
  assert len(outputs)==CURRENT_G;return outputs
 tp.sampled=sampled
 def score_group(scorer,row,outputs):
  record=original_score(scorer,row,outputs);rr=[]
  for out in outputs:
   cf=lexmetric.sentence_score(out['hypothesis'],[row['reference']]).score/100
   out['unused_legacy_length_shaped_reward']=out['reward'];out['reference_chrFpp_fraction']=cf;out['reward']=.5*out['metricx_quality']+.5*cf
   if out['valid']:rr.append(out['reward'])
  adv,std=tp.group_advantages(rr) if rr else ([],0.);values=[];i=0
  for active in record['loss_active']:values.append(float(adv[i]) if active else 0.);i+=active
  record.update(advantages=values,reward_std=std,kept=len(rr)>=2 and std>1e-6 and record['format_distinct_variants']>=2,G=CURRENT_G,reward_scheme='equal_normalized_MetricX_chrF_no_length_shaping')
  return record
 tp.score_group=score_group
 baseline=json.loads((OUT/'development/R0_metrics.json').read_text());bank=read_jsonl(OUT/'unused') if False else json.loads((OUT/'bank_G8.json').read_text());large=json.loads((OUT/'bank_G64.json').read_text());banks={'G8':bank,'G64':large};schedules=json.loads((OUT/'bank_schedule.json').read_text())
 assert len(bank)==160 and len(large)==16 and all(g['G']==64 for g in large)
 policy=Policy('cpu',adapter=str(ROOT/'initial_adapter'),trainable=True,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;attach_reference(policy)
 compatibility={}
 for label,path in [('R0',ROOT/'initial_adapter'),('G8_pass2',OUT/'checkpoints/G8_pass2/adapter')]:
  tp.reset(policy,path);checks=[];expected=read_jsonl(OUT/'development'/(label+'.jsonl'))[:12]
  for offset in range(0,12,4):
   rr=expected[offset:offset+4];enc=ev.encode(policy,rr);eos=policy.model.generation_config.eos_token_id or policy.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
   settings=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=512,repetition_penalty=1.,eos_token_id=eos,pad_token_id=policy.tokenizer.pad_token_id,use_cache=True)
   with torch.inference_mode():generated=policy.model.generate(**enc,generation_config=settings)
   for row,seq in zip(rr,generated):
    ids=seq[enc.input_ids.shape[1]:].tolist();hits=[i for i,t in enumerate(ids) if t in eos]
    if hits:ids=ids[:hits[0]+1]
    raw=policy.tokenizer.decode(ids,skip_special_tokens=True);checks.append(dict(id=row['id'],exact=raw==row['raw_output']))
   del generated,enc;gc.collect();torch.cuda.empty_cache()
  compatibility[label]=dict(adapter_SHA256=sha256(path/'adapter_model.safetensors'),checks=checks,all_exact=all(c['exact'] for c in checks))
  write_json(OUT/'resume_cached_dev_compatibility.json',compatibility);assert compatibility[label]['all_exact'],'Cached development outputs differ on the restored runtime; stop before SGD'
 tp.reset(policy,ROOT/'initial_adapter');tp.STEP=0;deltas=[];ref_deltas=[]
 for gi,group in enumerate(large):
  prompt=torch.tensor([group['prompt_ids']],device='cuda')
  for out,valid in zip(group['outputs'],group['loss_active']):
   if not valid:continue
   ids=torch.tensor(out['completion_ids'],device='cuda')
   with torch.no_grad():actual,_=tp.log_probabilities(policy,prompt,ids)
   ref=tp.reference_logps(policy,prompt,ids);deltas.extend((actual.cpu()-torch.tensor(out['teacher_old_logps'])).tolist());ref_deltas.extend((ref.cpu()-torch.tensor(out['reference_logps'])).tolist())
  emit('restored_bank_LP_check',completed_sources=gi+1,total_sources=len(large))
 lp=tp.parity(deltas);rp=tp.parity(ref_deltas);tp.parity_gate(lp);tp.parity_gate(rp)
 write_json(OUT/'resume_bank_probability_reproduction.json',dict(passed=True,all_G64_active_candidates_checked=True,teacher_old=lp,reference=rp,banks_not_regenerated=True))
 if (OUT/'preflight').exists():shutil.copytree(OUT/'preflight',OUT/'inherited_pause/preflight_before_resume',dirs_exist_ok=True)
 tp.accumulation_preflight(policy,bank)
 queues={s:sorted([r for r in train if r['stratum']==s],key=lambda r:hashlib.sha256(('p34-bank/'+r['id']).encode()).hexdigest()) for s in tp.STRATA}
 attempted={g['row']['id'] for path in (OUT/'rollouts').glob('bank_G8_roll_*.jsonl') for g in read_jsonl(path)}
 positions={s:sum(r['id'] in attempted for r in queues[s]) for s in tp.STRATA}
 assert all({r['id'] for r in queues[s][:positions[s]]}=={r['id'] for r in queues[s] if r['id'] in attempted} for s in tp.STRATA)
 write_json(OUT/'resume_source_positions.json',dict(positions=positions,previous_attempt_ids=sorted(attempted)))
 old_make=tp.make_snapshot
 def snapshot(checkpoint,tag,include_optimizer=False):prefix(tag,json.loads((checkpoint/'checkpoint.json').read_text()));return old_make(checkpoint,tag,include_optimizer)
 tp.make_snapshot=snapshot
 def failures(score,full=True):
  errors=[]
  for cell,tol in [('overall',.3)]+([(s,.5) for s in design['selection']['protected_strata']] if full else []):
   if score['subsets'][cell]['chrfpp']<baseline['subsets'][cell]['chrfpp']-tol:errors.append(cell+':chrF')
  for key in ['truncated','severe_repetition']:
   if score['subsets']['overall'][key]>baseline['subsets']['overall'][key]:errors.append(key)
  return errors
 def promising(score):
  a=score['subsets']['overall'];b=baseline['subsets']['overall'];return a['bleu']>=b['bleu']+.3 and a['chrfpp']>=b['chrfpp']
 def pick(require=True,pool=None):
  valid=[p for p in (points if pool is None else pool) if not failures(p['metrics'],require) and (not require or promising(p['metrics']))]
  if not valid:return None
  best=max(p['metrics']['subsets']['overall']['bleu'] for p in valid);near=[p for p in valid if p['metrics']['subsets']['overall']['bleu']>=best-.1];return max(near,key=lambda p:(p['metrics']['subsets']['overall']['chrfpp'],-p['order']))
 def checkpoint(tag,arm,optimizer,stage):
  score=tp.dev_evaluate(policy,dev,OUT/'development'/(tag+'.jsonl'),tp.STEP,tag);settings=design['arms'][arm] if arm in design['arms'] else extension_settings
  path=tp.full_snapshot(policy,optimizer,tag,arm,settings['source_batch'],1e-6,stage,dict(source_positions=positions),sha256(OUT/('bank_'+arm+'.json')) if arm in banks else sha256(ROOT/'implementation_protocol.json'),extra=dict(G=settings['G'],positive_auxiliary_gamma=0.,implementation_protocol_SHA256=sha256(ROOT/'implementation_protocol.json'),resume_execution_protocol_SHA256=sha256(ROOT/'resume_execution_protocol.json')))
  point=dict(tag=tag,arm=arm,step=tp.STEP,G=settings['G'],source_batch=settings['source_batch'],metrics=score,path=str(path),order=len(points),newly_trained_here=True,retention_failures=failures(score),promising=promising(score));points.append(point);write_json(OUT/'points.json',points);return point
 for arm in ['G64']:
  assert time.time()<budget['training_deadline_unix']-35*60
  tp.reset(policy,ROOT/'initial_adapter');tp.STEP=0;optimizer=torch.optim.AdamW(policy_parameters(policy),lr=1e-6,betas=(.9,.999),eps=1e-8,weight_decay=0.);batch=design['arms'][arm]['source_batch']
  for epoch in range(2):
   for start in range(0,len(banks[arm]),batch):
    assert time.time()<budget['training_deadline_unix']-12*60
    tp.update(policy,optimizer,banks[arm][start:start+batch],arm,epoch,1e-6,expect_initial=epoch==0 and start==0)
   checkpoint(f'{arm}_pass{epoch+1}',arm,optimizer,'fixed_R0_bank')
  del optimizer;gc.collect();torch.cuda.empty_cache()
 new_pure=[p for p in points if p.get('newly_trained_here')];selected=pick(True,new_pure);write_json(OUT/'group_screen_decision.json',dict(selected=selected,points=points,selection_used_fresh_dev_only=True))
 # Predetermined larger-source online stage: complete16batches unless the
 # fixed clock or exhausted data prevents it; never stop for one score dip.
 extension_settings=dict(G=64,source_batch=8);CURRENT_G=64
 if selected:
  saved=torch.load(Path(selected['path'])/'optimizer_rng.pt',map_location='cpu',weights_only=False);tp.reset(policy,Path(selected['path'])/'adapter');optimizer=torch.optim.AdamW(policy_parameters(policy),lr=1e-6,betas=(.9,.999),eps=1e-8,weight_decay=0.);optimizer.load_state_dict(saved['optimizer']);tp.restore(saved['rng']);tp.STEP=saved['step'];del saved
  origin=dict(tag=selected['tag'],step=tp.STEP,own_optimizer_and_RNG=True)
 else:
  tp.reset(policy,ROOT/'initial_adapter');tp.STEP=0;optimizer=torch.optim.AdamW(policy_parameters(policy),lr=1e-6,betas=(.9,.999),eps=1e-8,weight_decay=0.)
  origin=dict(tag='original_R0',step=0,own_optimizer_and_RNG=False,fresh_Adam=True,reason='No pure point passed the original development gates')
 write_json(OUT/'online_restore.json',dict(**origin,G=64,source_batch=8,excluded_bank_attempts=sorted(attempted),planned_batches=16,passes_per_batch=2,early_quality_stop=False))
 scorer=Scorer();plan=tp.interleaved_cells(160);original_cells=tp.interleaved_cells;completed=0;last_saved=0;stop_reason='all16batches_complete'
 for block in range(16):
  if budget['training_deadline_unix']-time.time()<30*60:
   stop_reason='fixed_budget_reserve_before_new_collection';break
  cells=plan[block*8:(block+1)*8];tp.interleaved_cells=lambda n,cc=cells:cc
  try:
   groups,attempts=tp.collect(policy,scorer,queues,positions,8,f'online_roll_{block:03}',budget['training_deadline_unix']-12*60)
  except AssertionError as ex:
   if str(ex) not in ['Stratum pool exhausted','Collection hit the fixed training cutoff']:raise
   stop_reason=str(ex);write_json(OUT/'online_collection_stop.json',dict(batch=block+1,reason=stop_reason,no_optimizer_update_for_incomplete_batch=True));break
  finally:tp.interleaved_cells=original_cells
  ids={r['row']['id'] for r in attempts};assert not ids&attempted;attempted|=ids
  for epoch in range(2):tp.update(policy,optimizer,groups,'online',epoch,1e-6,expect_initial=epoch==0)
  completed=block+1
  if completed in [4,8,12,16]:checkpoint(f'online_batch_{completed:02}','online',optimizer,'fresh_online_G64_B8');last_saved=completed
 if completed and last_saved!=completed:checkpoint('online_budget_end','online',optimizer,'fresh_online_G64_B8_budget_end')
 write_json(OUT/'online_stage_summary.json',dict(completed_batches=completed,planned_batches=16,stop_reason=stop_reason,source_batch=8,G=64,stopping_not_based_on_quality_dips=True))
 scorer.close();del scorer,optimizer;gc.collect();torch.cuda.empty_cache()
 verify_reference(policy);del policy;gc.collect();torch.cuda.empty_cache()
 # A fixed mixing grid is selected only on the new development set. The
 # retained old R2 is an explicitly labeled historical candidate in this pool.
 best=max(p['metrics']['subsets']['overall']['bleu'] for p in points);near=[p for p in points if p['metrics']['subsets']['overall']['bleu']>=best-.1];mix_parent=max(near,key=lambda p:(p['metrics']['subsets']['overall']['chrfpp'],-p['order']));write_json(OUT/'mix_parent_selection.json',dict(parent=mix_parent,selection_used_fresh_dev_only=True))
 for alpha in [.25,.5,.75]:
  assert time.time()<budget['deadline_unix']-95*60
  tag=f'mix_{int(alpha*100):03}';folder=OUT/'mixtures'/tag;folder.mkdir(parents=True,exist_ok=False);proof=construct_mix(ROOT/'initial_adapter',Path(mix_parent['path'])/'adapter',folder/'adapter',alpha);write_json(folder/'mixing_proof.json',proof)
  policy=Policy('cpu',adapter=str(folder/'adapter'),trainable=False,checkpointing=False,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32
  score=tp.dev_evaluate(policy,dev,OUT/'development'/(tag+'.jsonl'),mix_parent['step'],tag);del policy;gc.collect();torch.cuda.empty_cache()
  from p31_snapshot import make_snapshot
  write_json(folder/'checkpoint.json',dict(tag=tag,step=mix_parent['step'],arm='mixed',weights_sha256=sha256(folder/'adapter/adapter_model.safetensors'),alpha=alpha,parent_tag=mix_parent['tag'],inference_only=True))
  prefix(tag,json.loads((folder/'checkpoint.json').read_text()));make_snapshot(folder,tag,include_optimizer=False);tags=json.loads((ROOT/'mix_index.json').read_text());tags.append(tag);write_json(ROOT/'mix_index.json',tags)
  point=dict(tag=tag,arm='mixed',step=mix_parent['step'],alpha=alpha,parent_tag=mix_parent['tag'],metrics=score,path=str(folder),order=len(points),newly_trained_here=False,inference_only_mixture=True,retention_failures=failures(score),promising=promising(score));points.append(point);write_json(OUT/'points.json',points)
 qualified=pick(True);evaluated=qualified or pick(False);decision=dict(selected=qualified,evaluated=evaluated,qualification_passed=bool(qualified),selection_frozen_unix=time.time(),confirmation_used_for_selection=False,WMT_used_for_selection=False,no_more_SGD=True,mixing_allowed_by_user=True)
 write_json(OUT/'final_selection.json',decision)
 if evaluated:
  scores={};final=read_jsonl(ROOT/'data/fresh_final.jsonl')
  for label,path in [('R0',ROOT/'initial_adapter'),('candidate',Path(evaluated['path'])/'adapter')]:
   policy=Policy('cpu',adapter=str(path),trainable=False,checkpointing=False,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;scores[label]=tp.dev_evaluate(policy,final,OUT/'confirmation'/(label+'.jsonl'),evaluated['step'],label);del policy;gc.collect();torch.cuda.empty_cache()
  write_json(OUT/'confirmation/metrics.json',scores);write_json(ROOT/'final_candidate_ready.json',dict(tag=evaluated['tag'],adapter_path=str(Path(evaluated['path'])/'adapter'),adapter_SHA256=sha256(Path(evaluated['path'])/'adapter/adapter_model.safetensors'),selection_frozen=True,confirmation_complete=True,qualification_gate_passed=bool(qualified),selection_role='qualified_development_candidate' if qualified else 'measurement_only_not_promoted',unix=time.time()))
 from p31_resume_inspect import inspect
 inspection=inspect();assert inspection['passed'];write_json(OUT/'summary.json',dict(status='RESUMED_LARGEGROUP_AND_MIXING_COMPLETE',inherited_G8_steps=20,new_session=True,points=points,decision=decision,bank_schedule=schedules,training_attempt_ids=sorted(attempted),all_training_finished=True,policy_training_steps_total=sum(len(read_jsonl(p)) for p in (OUT/'updates').glob('*.jsonl')),unix=time.time()));emit('largegroup_followup_complete',candidate=evaluated['tag'] if evaluated else None)
except BaseException as ex:
 write_json(OUT/'error.json',dict(type=type(ex).__name__,message=str(ex),traceback=traceback.format_exc(),unix=time.time()));emit('largegroup_followup_failed',error_type=type(ex).__name__)
finally:
 export()
