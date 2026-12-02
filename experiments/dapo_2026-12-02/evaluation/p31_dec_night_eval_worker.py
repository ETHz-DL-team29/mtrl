from pathlib import Path
import datetime, hashlib, json, os, subprocess, sys, time, traceback, zipfile
train=Path('/content/p88_night')
p=Path('/content/p88_night_eval')
parent=Path('/content/p88_wmt/adapter')
deadline=datetime.datetime.fromisoformat('2026-12-02T06:52:00+01:00').timestamp()
def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
try:
 while not (train/'final_export.json').exists():
  if (train/'coordinator_error.txt').exists() or time.time()>deadline:raise RuntimeError('Training did not finish')
  time.sleep(30)
 assert not json.loads((train/'final_export.json').read_text())['failed']
 chosen=json.loads((train/'run/day_decision.json').read_text())['selected']
 (p/'run').mkdir(exist_ok=True)
 (p/'data').symlink_to('/content/p88_wmt/data',target_is_directory=True)
 sys.path.insert(0,str(train));os.chdir(train);os.environ.update(USE_TF='0',TOKENIZERS_PARALLELISM='false')
 import torch, p31_eval as ev,p31_dev as dv
 from mtgrpo.models import Policy
 from sacrebleu.metrics import BLEU,CHRF
 ev.ROOT=dv.ROOT=p
 torch.set_num_threads(4);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
 policy=Policy('cpu',adapter=str(parent),trainable=False,checkpointing=False,attention_implementation='sdpa')
 policy.model.float().to('cuda');policy.device='cuda';policy.dtype=torch.float32;ev.preflight(policy)
 data=p/'heldout.jsonl'
 assert digest(data)=='6ec1511c0d9a02ac78b9facb5392db761e9bfdddbe2bdba32441e92c98c30662'
 rows=list(map(json.loads,data.read_bytes().splitlines()));assert len(rows)==41
 def metrics(rr,step):
  hy=[r['hypothesis'] for r in rr];rf=[[r['reference'] for r in rr]]
  return dict(step=step,n=len(rr),bleu=BLEU().corpus_score(hy,rf).score,chrfpp=CHRF(word_order=2).corpus_score(hy,rf).score)
 dv.metrics=metrics
 arms={'P88':parent}
 if chosen:
  folder=train/'run/checkpoints'/chosen['tag'];other=folder/'adapter'
  assert digest(other/'adapter_model.safetensors')==json.loads((folder/'checkpoint.json').read_text())['weights_sha256']
  arms[chosen['tag']]=other
 (p/'locked.json').write_text(json.dumps({k:digest(v/'adapter_model.safetensors') for k,v in arms.items()}))
 for label,adapter in arms.items():
  ev.reset(policy,adapter)
  if label!='P88':
   known=list(map(json.loads,(train/'run/development'/(label+'.jsonl')).read_bytes().splitlines()))[:12]
   dv.evaluate(policy,known,p/'run/check.jsonl',chosen['step'],'reproduction')
   actual=list(map(json.loads,(p/'run/check.jsonl').read_bytes().splitlines()))
   assert [r['raw_output'] for r in known]==[r['raw_output'] for r in actual]
  dv.evaluate(policy,rows,p/'run'/('web_'+label+'.jsonl'),88 if label=='P88' else chosen['step'],label)
 if chosen:ev.evaluate(policy,{'candidate':str(other)},'wmt',deadline)
 with zipfile.ZipFile(p/'evaluation.partial','w',zipfile.ZIP_DEFLATED) as z:
  for f in [p/'locked.json',*sorted((p/'run').rglob('*'))]:
   if f.is_file() and 'batches' not in f.parts:z.write(f,f.relative_to(p).as_posix())
 (p/'evaluation.partial').replace(p/'evaluation.zip')
except BaseException:
 (p/'error.txt').write_text(traceback.format_exc());raise
