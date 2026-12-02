from pathlib import Path
import os,sys,time,json,subprocess,hashlib,zipfile,traceback,gc,shutil
ROOT=Path('/content/p88_night');os.chdir(ROOT);OUT=ROOT/'run';OUT.mkdir(exist_ok=True)
os.environ.update(HF_HOME=str(ROOT/'.cache/huggingface'),HF_HUB_DISABLE_XET='1',TOKENIZERS_PARALLELISM='false',USE_TF='0',USE_FLAX='0')
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dump(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2));t.replace(p)
def emit(phase,**v):dump(OUT/'progress.json',dict(phase=phase,unix=time.time(),**v));print('P31_'+phase+':'+json.dumps(v),flush=True)
try:
 assert not (OUT/'prefetch_started.json').exists();dump(OUT/'prefetch_started.json',dict(unix=time.time()))
 protocol=json.loads((ROOT/'protocol.json').read_text());budget=json.loads((ROOT/'allocation_budget.json').read_text())
 assert time.time()<budget['training_deadline_unix']
 assert all(sha(ROOT/n)==h for n,h in json.loads((ROOT/'source_manifest.json').read_text()).items())
 emit('install_dependencies')
 with (OUT/'pip.log').open('w') as log:
  subprocess.run([sys.executable,'-m','pip','install','-q','transformers==5.22.1','peft==0.21.2','accelerate==1.15.0','safetensors==0.8.0','sentencepiece==0.2.2','sacrebleu==2.6.0','psutil'],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
  subprocess.run([sys.executable,'-m','pip','uninstall','-y','torchao'],stdout=log,stderr=subprocess.STDOUT,timeout=90)
 from huggingface_hub import snapshot_download,hf_hub_download
 emit('download_frozen_R0')
 parent=ROOT/'initial_adapter';parent.mkdir(exist_ok=True)
 for remote,local in [('adapter_model.safetensors','adapter_model.safetensors'),('original_adapter_config.json','adapter_config.json')]:
  cached=hf_hub_download('huaq99/mtrl-qwen25-3b-en-is-sft-r0',remote,revision='ae660dd4ea272fff7caf840d2c9ccc76401e6780')
  shutil.copy2(cached,parent/local)
 assert sha(parent/'adapter_model.safetensors')==protocol['parent_SHA256']
 emit('download_base')
 snapshot_download('Qwen/Qwen2.5-3B-Instruct',revision=protocol['base_revision'],local_dir=ROOT/'models/qwen2.5-3b-instruct',allow_patterns=['config.json','tokenizer*.json','special_tokens_map.json','vocab.json','merges.txt','generation_config.json','*.safetensors','*.safetensors.index.json'],max_workers=2)
 emit('download_reward')
 for model,revision,folder,patterns in [('google/metricx-24-hybrid-large-v2p6','51e875ba5c525c81627cfd135ee10f43c87dce00','metricx-24-hybrid-large',['config.json','*.safetensors','*.safetensors.index.json','pytorch_model*.bin','pytorch_model*.bin.index.json']),('google/mt5-xl','63fc6450d80515b48e026b69ef2fbbd426433e84','metricx-tokenizer',['config.json','spiece.model','tokenizer*.json','special_tokens_map.json'])]:
  snapshot_download(model,revision=revision,local_dir=ROOT/'models'/folder,allow_patterns=patterns,max_workers=2)
 emit('prefetch_complete');dump(ROOT/'prefetch_done.json',dict(unix=time.time(),models_downloaded=True,policy_training_started=False))
except BaseException as ex:
 dump(ROOT/'prefetch_error.json',dict(type=type(ex).__name__,traceback=traceback.format_exc(),unix=time.time()));raise
