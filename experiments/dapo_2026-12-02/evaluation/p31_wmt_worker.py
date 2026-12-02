from pathlib import Path
import os,sys,time,json,hashlib,subprocess,datetime,traceback,zipfile
p=Path('/content/p88_wmt');os.chdir(p);os.environ.update(HF_HOME=str(p/'cache'),HF_HUB_DISABLE_XET='1',USE_TF='0',TOKENIZERS_PARALLELISM='false')
end=datetime.datetime.fromisoformat('2026-12-02T06:40:00+01:00').timestamp()
try:
 subprocess.run([sys.executable,'-m','pip','install','-q','transformers==5.22.1','peft==0.21.2','accelerate==1.15.0','safetensors==0.8.0','sentencepiece==0.2.2','sacrebleu==2.6.0','psutil'],check=True)
 subprocess.run([sys.executable,'-m','pip','uninstall','-y','torchao'],stdout=subprocess.DEVNULL)
 from huggingface_hub import snapshot_download
 snapshot_download('Qwen/Qwen2.5-3B-Instruct',revision='aa8e72537993ba99e69dfaafa59ed015b17504d1',local_dir=p/'models/qwen2.5-3b-instruct',allow_patterns=['config.json','tokenizer*.json','special_tokens_map.json','vocab.json','merges.txt','generation_config.json','*.safetensors','*.safetensors.index.json'])
 while not (p/'parts.json').exists() and time.time()<end:time.sleep(2)
 manifest=json.loads((p/'parts.json').read_text());weight=p/'adapter/adapter_model.safetensors'
 with weight.open('wb') as f:
  for n,h in manifest:
   b=(p/n).read_bytes();assert hashlib.sha256(b).hexdigest()==h;f.write(b)
 with weight.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()=='b50e6ff4cd7cf73d463a9a5a15fc1dfbd7027f54f830018b9bae19fa72fa3c99'
 import torch
 from transformers import GenerationConfig
 from mtgrpo.models import Policy
 import p31_eval as ev
 torch.set_num_threads(4);torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
 pol=Policy('cpu',adapter=str(weight.parent),trainable=False,checkpointing=False,attention_implementation='sdpa');pol.model.float().to('cuda');pol.device='cuda';pol.dtype=torch.float32;ev.preflight(pol);ev.reset(pol,weight.parent)
 rows=json.loads((p/'devcheck.json').read_text());eos=pol.model.generation_config.eos_token_id or pol.tokenizer.eos_token_id;eos=[eos] if isinstance(eos,int) else eos
 for j in range(0,len(rows),4):
  rr=rows[j:j+4];enc=ev.encode(pol,rr);cfg=GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=512,repetition_penalty=1.,eos_token_id=eos,pad_token_id=pol.tokenizer.pad_token_id,use_cache=True)
  with torch.inference_mode():gen=pol.model.generate(**enc,generation_config=cfg)
  assert all(pol.tokenizer.decode(seq[enc.input_ids.shape[1]:],skip_special_tokens=True)==r['raw_output'] for seq,r in zip(gen,rr))
 (p/'ready.json').write_text('{"dev_exact":12}')
 ev.evaluate(pol,{'candidate':str(weight.parent)},'wmt',end);(p/'done.json').write_text('{"complete":true}')
except BaseException:
 (p/'error.txt').write_text(traceback.format_exc());raise
