"""Source-only greedy development inference; no WMT-based model selection."""
import time,json,gc,torch
from transformers import GenerationConfig
from sacrebleu.metrics import CHRF,BLEU
from mtgrpo.common import ROOT,write_json,append_jsonl,extract_translation
from p31_eval import encode
from p31_guard import check
def metrics(rows,step):
 result=dict(step=step,subsets={})
 for key in ['overall','general','technical','general_short','general_medium','technical_short','technical_medium']:
  rr=[r for r in rows if key=='overall' or (key in ['general','technical'] and r['stratum'].startswith(key+'_')) or r['stratum']==key]
  assert rr
  hyp=[r['hypothesis'] for r in rr];ref=[[r['reference'] for r in rr]]
  result['subsets'][key]=dict(n=len(rr),chrfpp=CHRF(word_order=2).corpus_score(hyp,ref).score,bleu=BLEU().corpus_score(hyp,ref).score,truncated=sum(r['truncated'] for r in rr),severe_repetition=sum('severe_repetition_heuristic' in check(r,r['hypothesis']) for r in rr))
 return result
def evaluate(policy,rows,path,step,label):
 assert not path.exists();result=[];policy.model.eval()
 for i in range(0,len(rows),4):
  rr=rows[i:i+4];enc=encode(policy,rr);eos=policy.model.generation_config.eos_token_id or policy.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
  cfg=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=512,repetition_penalty=1.,eos_token_id=eos,pad_token_id=policy.tokenizer.pad_token_id,use_cache=True)
  with torch.inference_mode():out=policy.model.generate(**enc,generation_config=cfg)
  for row,s in zip(rr,out):
   ids=s[enc.input_ids.shape[1]:].tolist();hits=[j for j,t in enumerate(ids) if t in eos]
   if hits:ids=ids[:hits[0]+1]
   raw=policy.tokenizer.decode(ids,skip_special_tokens=True);r=dict(row,hypothesis=extract_translation(raw),raw_output=raw,completion_tokens=len(ids),truncated=len(ids)>=512 and ids[-1] not in eos);result.append(r);append_jsonl(path,r)
  write_json(ROOT/'run/progress.json',dict(unix=time.time(),phase='selection_dev_inference',label=label,completed=len(result),total=len(rows)))
  del enc,out
 score=metrics(result,step);write_json(path.with_name(path.stem+'_metrics.json'),score);return score
