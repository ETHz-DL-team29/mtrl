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
 plan=json.loads((ROOT/'final_evaluation_protocol.json').read_text());chosen=json.loads((ROOT/'final_candidate_ready.json').read_text());selection=json.loads((OUT/'final_selection.json').read_text());summary=json.loads((OUT/'summary.json').read_text())
 assert sha256(Path(__file__))==plan['source_SHA256'] and chosen==plan['candidate'] and summary['all_training_finished']
 assert not (OUT/'final_evaluation_started.json').exists() and selection['selection_frozen_unix']<time.time()
 assert selection['no_more_SGD'] and (selection['selected'] or selection['evaluated'])['tag']==chosen['tag']
 assert sha256(Path(chosen['adapter_path'])/'adapter_model.safetensors')==chosen['adapter_SHA256']
 write_json(OUT/'final_evaluation_started.json',dict(unix=time.time(),candidate=chosen,selection_SHA256=sha256(OUT/'final_selection.json'),no_more_SGD=True))
 import torch
 from transformers import GenerationConfig
 from mtgrpo.models import Policy
 import p31_eval as ev
 torch.set_num_threads(4);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
 units=read_jsonl(ROOT/'data/wmt_segments.jsonl');documents=read_jsonl(ROOT/'data/wmt_documents.jsonl');maps=read_jsonl(ROOT/'data/reconstruction_map.jsonl');byid={r['id']:r for r in units};assert len(byid)==2551 and len(documents)==len(maps)==198
 caches={label:read_jsonl(ROOT/'data'/segment) for label,segment in [('R0','baseline_segments.jsonl'),('C64','cached_C64_wmt_segments.jsonl')]};proof={};batches=json.loads((ROOT/'data/baseline_spotcheck_batches.json').read_text())
 policy=Policy('cpu',adapter=str(ROOT/'initial_adapter'),trainable=False,checkpointing=False,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;ev.preflight(policy)
 for label,path,docfile in [('R0',ROOT/'initial_adapter','baseline_documents.jsonl'),('C64',ROOT/'actor_start_adapter','cached_C64_wmt_documents.jsonl')]:
  cache={r['id']:r for r in caches[label]};assert set(cache)==set(byid);weight_SHA=sha256(path/'adapter_model.safetensors');assert {r['adapter_SHA256'] for r in cache.values() if r.get('adapter_SHA256')}=={weight_SHA}
  for rid,row in cache.items():assert all(row[k]==byid[rid][k] for k in ['source','instruction','doc_id','index','separator_before'])
  saved_docs={r['doc_id']:r for r in read_jsonl(ROOT/'data'/docfile)};assert len(saved_docs)==198
  for doc,mapping in zip(documents,maps):
   assert doc['doc_id']==mapping['doc_id'];saved=saved_docs[doc['doc_id']];assert saved['source']==doc['src_text'] and saved['reference']==doc['refs']['refA'] and saved['domain']==doc['domain'];assert ''.join(cache[i]['separator_before']+cache[i]['hypothesis'] for i in mapping['segments'])+mapping['tail']==saved['hypothesis']
  ev.reset(policy,path);checks=[]
  for batch in batches:
   rr=[byid[r['id']] for r in batch];enc=ev.encode(policy,rr);eos=policy.model.generation_config.eos_token_id or policy.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
   settings=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=1024,repetition_penalty=1.,eos_token_id=eos,pad_token_id=policy.tokenizer.pad_token_id,use_cache=True)
   with torch.inference_mode():generated=policy.model.generate(**enc,generation_config=settings)
   for row,seq in zip(rr,generated):
    ids=seq[enc.input_ids.shape[1]:].tolist();hits=[i for i,t in enumerate(ids) if t in eos]
    if hits:ids=ids[:hits[0]+1]
    raw=policy.tokenizer.decode(ids,skip_special_tokens=True);checks.append(dict(id=row['id'],expected=cache[row['id']]['raw_output'],actual=raw,exact=raw==cache[row['id']]['raw_output']))
   del generated,enc;gc.collect();torch.cuda.empty_cache()
  proof[label]=dict(adapter_SHA256=weight_SHA,all_source_and_document_bindings_verified=True,checks=checks,exact=all(r['exact'] for r in checks));emit('cache_spotchecks_complete',label=label,exact=proof[label]['exact'])
 del policy;gc.collect();torch.cuda.empty_cache();write_json(OUT/'WMT_cache_compatibility.json',proof)
 budget=json.loads((ROOT/'allocation_budget.json').read_text());remaining=budget['deadline_unix']-time.time()
 if proof['R0']['exact']:arms={'candidate':chosen['adapter_path']};mode='R0_cache_compatible';allowed=[k for k,v in proof.items() if v['exact']]
 elif remaining>=125*60:arms={'R0_recomputed':str(ROOT/'initial_adapter'),'candidate':chosen['adapter_path']};mode='fresh_R0_pair';allowed=[]
 else:arms={'candidate':chosen['adapter_path']};mode='candidate_only_no_fair_baseline';allowed=[]
 write_json(OUT/'WMT_final_schedule.json',dict(arms=list(arms),reference_mode=mode,compatible_cache_labels=allowed,remaining_seconds=remaining,decision_based_on_compatibility_not_quality=True,candidate_frozen_before_any_WMT=True))
 for arm,path in arms.items():
  policy=Policy('cpu',adapter=str(path),trainable=False,checkpointing=False,attention_implementation='sdpa');policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;ev.preflight(policy)
  ev.reset(policy,path)
  if arm=='candidate':
   # Reproduce the exact pure model selected before final tests.
   check_rows=read_jsonl(OUT/'development'/(chosen['tag']+'.jsonl'))[:12];checks=[]
   for offset in range(0,len(check_rows),4):
    rr=check_rows[offset:offset+4];enc=ev.encode(policy,rr);eos=policy.model.generation_config.eos_token_id or policy.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
    settings=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=512,repetition_penalty=1.,eos_token_id=eos,pad_token_id=policy.tokenizer.pad_token_id,use_cache=True)
    with torch.inference_mode():generated=policy.model.generate(**enc,generation_config=settings)
    for row,seq in zip(rr,generated):
     ids=seq[enc.input_ids.shape[1]:].tolist();hits=[i for i,t in enumerate(ids) if t in eos]
     if hits:ids=ids[:hits[0]+1]
     raw=policy.tokenizer.decode(ids,skip_special_tokens=True);checks.append(dict(id=row['id'],exact=raw==row['raw_output']))
    del generated,enc;gc.collect();torch.cuda.empty_cache()
   write_json(OUT/'selected_model_loading_reproduction.json',dict(adapter_SHA256=chosen['adapter_SHA256'],checks=checks,all_exact=all(c['exact'] for c in checks),strict_state_loading=True));assert all(c['exact'] for c in checks),'Selected model loading differs from its recorded development inference'
   if proof['C64']['exact'] and chosen['adapter_SHA256']==proof['C64']['adapter_SHA256']:
    import shutil
    destination=OUT/'wmt_final/candidate';destination.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/'data/cached_C64_wmt_segments.jsonl',destination/'segment_outputs.jsonl');shutil.copy2(ROOT/'data/cached_C64_wmt_documents.jsonl',destination/'documents.jsonl');write_json(OUT/'candidate_WMT_cache_reuse.json',dict(exact_same_weights=True,fresh_spotchecks_all_exact=True,source_and_reconstruction_bindings_verified=True,no_new_candidate_corpus_generated=True));del policy;gc.collect();torch.cuda.empty_cache();continue
  ev.evaluate(policy,{arm:path},'wmt_final',budget['deadline_unix']-600);del policy;gc.collect();torch.cuda.empty_cache()
 write_json(OUT/'final_evaluation_done.json',dict(status='COMPLETE',reference_mode=mode,compatible_cache_labels=allowed,models=list(arms),candidate_tag=chosen['tag'],candidate_SHA256=chosen['adapter_SHA256'],qualification_gate_passed=chosen['qualification_gate_passed'],selection_role=chosen['selection_role'],WMT_documents=198,WMT_segments=2551,selection_changed_after_WMT=False,unix=time.time()));emit('final_WMT_complete',candidate=chosen['tag'])
except BaseException as ex:
 write_json(OUT/'final_evaluation_error.json',dict(type=type(ex).__name__,message=str(ex),traceback=traceback.format_exc(),unix=time.time()));emit('final_WMT_incomplete',error_type=type(ex).__name__)
finally:
 (ROOT/'resource_stop.json').write_text(json.dumps(dict(unix=time.time())))
 limit=time.time()+13
 while (ROOT/'resource_pid.json').exists() and not (ROOT/'resource_sampler_done.json').exists() and time.time()<limit:time.sleep(1)
 export(evaluation_complete=(OUT/'final_evaluation_done.json').exists());info=json.loads((ROOT/'final_export.json').read_text());info['evaluation_complete']=(OUT/'final_evaluation_done.json').exists();info['final_evaluation_incomplete']=(OUT/'final_evaluation_error.json').exists();write_json(ROOT/'final_export.json',info)
