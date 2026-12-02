"""Independent CPU replay, registered before G16 continuation SGD."""
from p31_common import *
import numpy as np,collections,re,unicodedata,math,importlib.util
from sacrebleu.metrics import BLEU,CHRF
low_priority();name='dapo_technical_retention_continuation_2026-11-29';exp=B/'experiments'/name;run=B/'runs'/name;src=exp/'source';root=run/'exported/run';cfg=read(exp/'protocol.json');execution=read(exp/'execution_protocol.json');summary=read(root/'summary.json')
assert summary['all_training_finished'] and not (root/'error.json').exists();assert sha(src/'p37_worker.py')==sha(run/'exported/p37_worker.py')==execution['worker_SHA256']
assert all(sha(src/n)==sha(run/'exported'/n)==h for n,h in execution['source_manifest'].items())
previous=B/'runs/dapo_g16_coverage_continuation_2026-11-29';assert read(previous/'analysis/mathematical_audit.json')['passed'] and read(previous/'verified_export.json')['sha256']==cfg['previous_export_SHA256']
assert read(root/'complete_restore_verification.json')['passed'] and read(root/'complete_restore_verification.json')['step']==64
assert all(len(v['checks'])==12 for v in read(root/'cached_dev_compatibility.json').values())
assert read(root/'preflight/accumulation.json')['passed']
spec=importlib.util.spec_from_file_location('p37_frozen_guard',src/'p31_guard.py');guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
train={r['id']:r for r in rows(src/'data/train.jsonl')};previous_used=set(read(previous/'exported/run/summary.json')['training_attempt_ids'])|set(read(B/'runs/dapo_largegroup_night_resume_2026-11-28/exported/run/summary.json')['training_attempt_ids']);assert previous_used==set(read(src/'data/prior_attempt_ids.json'));assert len(set(train)-previous_used)==327
lookup={};seen=set();attempted_order=[];groups_by_batch={};lex=CHRF(word_order=2);generated=0
for path in sorted((root/'rollouts').glob('online_roll_*.jsonl')):
 kept=[]
 for group in rows(path):
  rid=group['row']['id'];assert rid not in seen and group['row']==train[rid];seen.add(rid);attempted_order.append(rid);assert group['G']==len(group['outputs'])==16;valid=[];reward=[]
  for out in group['outputs']:
   generated+=out['completion_tokens'];reasons=guard.check(group['row'],out['hypothesis']);assert reasons==out['guard_reasons'];score=out['metricx'];ok=not out['truncated'] and not score['truncated'] and not any(k in reasons for k in ['empty','exact_source_copy','severe_repetition_heuristic']);assert ok==out['valid'];valid.append(ok)
   quality=1-min(25,max(0,score['error']))/25 if not score['truncated'] else 0.;cf=lex.sentence_score(out['hypothesis'],[group['row']['reference']]).score/100;expected=.5*quality+.5*cf;assert abs(out['reward']-expected)<1e-12 and abs(out['reference_chrFpp_fraction']-cf)<1e-12 and abs(out['metricx_quality']-quality)<1e-12
   if ok:reward.append(expected)
  assert valid==group['loss_active'];rr=np.asarray(reward,dtype=np.float32);sd=float(rr.std()) if len(rr) else 0.;aa=(rr-rr.mean())/sd if sd>1e-6 else np.zeros_like(rr);assert abs(sd-group['reward_std'])<1e-6
  variants={tuple(re.findall(r'\w+|[^\w\s]',unicodedata.normalize('NFKC',o['hypothesis']))) for o,v in zip(group['outputs'],valid) if v};assert len(variants)==group['format_distinct_variants'] and group['kept']==(len(rr)>=2 and sd>1e-6 and len(variants)>=2)
  j=0
  for k,(out,active) in enumerate(zip(group['outputs'],valid)):
   if active:
    tol=max(2e-5,8*np.finfo(np.float32).eps*float(np.max(np.abs(rr)))/max(sd,1e-12));assert abs(group['advantages'][k]-aa[j])<tol;j+=1
   else:assert group['advantages'][k]==0
   if active and group['kept']:
    delta=np.abs(np.asarray(out['teacher_old_logps'])-np.asarray(out['sampler_logps']));assert delta.mean()<=.0005 and np.quantile(delta,.99)<=.002 and delta.max()<=.01;lookup[rid,k]=(group,out,group['advantages'][k])
  if group['kept']:kept.append(group)
 groups_by_batch[path.stem]=kept
assert seen==set(summary['training_attempt_ids'])
for cell in STRATA:
 actual=[i for i in attempted_order if train[i]['stratum']==cell];expected=sorted([r for r in train.values() if r['stratum']==cell],key=lambda r:(r['id'] in previous_used,hashlib.sha256(('p37-retention/'+r['id']).encode()).hexdigest()));assert actual==[r['id'] for r in expected[:len(actual)]]

stage=read(root/'online_stage_summary.json');assert generated==stage['generated_tokens'] and summary['completed_batches']==stage['completed_batches']
traces=collections.defaultdict(list)
for trace in rows(root/'new_logps/online.jsonl'):traces[trace['update']].append(trace)
proof=[];updates=rows(root/'updates/online.jsonl');assert [u['step'] for u in updates]==list(range(65,65+summary['new_steps']))
for u in updates:
 pg=kl=ratios=clips=0.;total=0;ids=set()
 for trace in traces[u['step']]:
  group,out,adv=lookup[trace['id'],trace['candidate']];assert trace['advantage']==adv;old=np.asarray(trace['old_logps']);new=np.asarray(trace['new_logps']);ref=np.asarray(trace['reference_logps']);assert np.array_equal(old,np.asarray(out['teacher_old_logps'])) and np.array_equal(ref,np.asarray(out['reference_logps']))
  ratio=np.exp(new-old);raw=ratio*adv;clipped=ratio.clip(.8,1.28)*adv;difference=ref-new;pg+=float((-np.minimum(raw,clipped)).sum());kl+=float((np.expm1(difference)-difference).sum());ratios+=float(ratio.sum());clips+=float((raw>clipped).sum());total+=len(new);ids.add(trace['id']);assert trace['total_optimizer_batch_active_tokens']==u['active_tokens']
 assert len(ids)==u['distinct_sources']==32 and total==u['active_tokens'] and len(traces[u['step']])==u['active_candidates'];assert u['learning_rate']==1e-6 and math.isfinite(u['grad_norm']) and u['grad_norm']>0
 errors=dict(loss=abs((pg+.02*kl)/total-u['loss']),policy=abs(pg/total-u['policy_loss']),KL=abs(kl/total-u['mean_sampled_k3']),ratio=abs(ratios/total-u['ratio_mean']),clip=abs(clips/total-u['clip_fraction']))
 assert errors['loss']<2e-5 and errors['policy']<2e-5 and errors['KL']<2e-4 and errors['ratio']<2e-5 and errors['clip']<1e-6
 batch=(u['step']-65)//2;expected=groups_by_batch[f'online_roll_{batch:03}'];assert u['source_ids']==[g['row']['id'] for g in expected]
 assert dict(collections.Counter(g['row']['stratum'] for g in expected))==cfg['source_quota_per_batch']
 if u['epoch']==0:assert u['max_ratio_delta']<=.0005 and u['parameter_l2_delta']>0
 proof.append(dict(step=u['step'],active_tokens=total,errors=errors))
assert len(proof)==stage['new_updates']==2*stage['completed_batches']
metrics={'bleu':BLEU(),'chrfpp':CHRF(word_order=2)}
def recompute(pred,saved,role):
 assert len(pred)==len(role)==240 and {r['id'] for r in pred}==set(role)
 for r in pred:assert all(r[k]==role[r['id']][k] for k in ['source','reference','stratum'])
 for cell,value in saved['subsets'].items():
  rr=[r for r in pred if cell=='overall' or cell==r['stratum'] or (cell in ['general','technical'] and r['stratum'].startswith(cell+'_'))];assert len(rr)==value['n']
  for key,metric in metrics.items():assert abs(metric.corpus_score([r['hypothesis'] for r in rr],[[r['reference'] for r in rr]]).score-value[key])<1e-10
  assert sum(r['truncated'] for r in rr)==value['truncated'] and sum('severe_repetition_heuristic' in guard.check(r,r['hypothesis']) for r in rr)==value['severe_repetition']
dev={r['id']:r for r in rows(src/'data/fresh_dev.jsonl')};anchor=read(root/'development/P64_anchor_metrics.json');baseline=read(root/'development/R0_anchor_metrics.json')
for label in ['P64','R0']:recompute(rows(root/'development'/(label+'_anchor.jsonl')),read(root/'development'/(label+'_anchor_metrics.json')),dev)
def failures(point):
 a=point['metrics']['subsets'];errors=[]
 if a['overall']['chrfpp']<anchor['subsets']['overall']['chrfpp']-.3:errors.append('overall:chrF')
 for cell in ['general_short','technical_medium']:
  if a[cell]['chrfpp']<max(anchor['subsets'][cell]['chrfpp'],baseline['subsets'][cell]['chrfpp'])-.5:errors.append(cell+':chrF')
 if a['technical_short']['chrfpp']<max(anchor['subsets']['technical_short']['chrfpp'],baseline['subsets']['technical_short']['chrfpp']):errors.append('technical_short:chrF')
 for key in ['truncated','severe_repetition']:
  if a['overall'][key]>anchor['subsets']['overall'][key]:errors.append(key)
 return errors
def promising(p):
 a=p['metrics']['subsets']['overall'];b=anchor['subsets']['overall'];return not failures(p) and a['bleu']>=b['bleu']+.2 and a['chrfpp']>=b['chrfpp']
def pick(pp):
 if not pp:return None
 best=max(p['metrics']['subsets']['overall']['bleu'] for p in pp);near=[p for p in pp if p['metrics']['subsets']['overall']['bleu']>=best-.1];return max(near,key=lambda p:(p['metrics']['subsets']['overall']['chrfpp'],-p['order']))
for p in summary['points']:recompute(rows(root/'development'/(p['tag']+'.jsonl')),p['metrics'],dev);assert p['promising']==promising(p) and p['retention_failures']==failures(p)
decision=read(root/'final_selection.json');qualified=pick([p for p in summary['points'] if promising(p)]);measured=qualified or pick([p for p in summary['points'] if not failures(p)])
assert (qualified or {}).get('tag')==(decision['selected'] or {}).get('tag');assert (measured or {'tag':'P64_start'})['tag']==decision['evaluated']['tag'];assert decision['no_more_SGD'] and not decision['confirmation_used_for_selection'] and not decision['WMT_used_for_selection']
final={r['id']:r for r in rows(src/'data/fresh_final.jsonl')};saved=read(root/'confirmation/metrics.json')
for label in ['R0','P64','candidate']:recompute(rows(root/'confirmation'/(label+'.jsonl')),saved[label],final)
record=dict(UTC=utc(),passed=True,auditor_SHA256=sha(Path(__file__)),worker_SHA256=execution['worker_SHA256'],export_SHA256=read(run/'verified_export.json')['sha256'],inherited_parent_audit_bound=True,parent_step=64,new_updates=len(proof),cumulative_step=64+len(proof),source_reference_and_LP_bindings_verified=True,all_G16_rewards_advantages_and_token_global_DAPO_KL_replayed=True,development_and_final_scores_recomputed=True,selection_replayed=True,generated_tokens=generated,attempted_unique_sources=len(seen),globally_new_attempted_sources=len(seen-previous_used),previously_attempted_revisited_sources=len(seen&previous_used),semantic_correctness_not_proven=True,rows=proof)
dump(run/'analysis/mathematical_audit.json',record);print(json.dumps({k:v for k,v in record.items() if k!='rows'}),flush=True)
