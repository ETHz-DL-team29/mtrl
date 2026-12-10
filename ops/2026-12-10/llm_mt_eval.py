"""Reference point: an off-the-shelf translation LLM on the same ntrex_dev segments (greedy).

Run from the repo root on the server (mtrl env):
  PYTHONPATH=src python llm_mt_eval.py Unbabel/Tower-Plus-2B tower_plus_2b
then score with scripts/score.py --config runs/<name>/eval/ntrex_dev/score.yaml (mtrl-score env).
Prompt: the Tower+ model card's, "Translate the following English source text to <Lang>:\\nEnglish: <src>\\n<Lang>: ".
"""
import json
import sys
from pathlib import Path

import torch
import yaml
from transformers import AutoModelForCausalLM, AutoTokenizer

model_name, name = sys.argv[1], sys.argv[2]
DIRS = ["en-hy", "en-kk", "en-be", "en-is", "en-cs"]
LANG = {"hy": "Armenian", "kk": "Kazakh", "be": "Belarusian", "is": "Icelandic", "cs": "Czech"}
N, BS, MAX_NEW = 200, 16, 256

tok = AutoTokenizer.from_pretrained(model_name, padding_side="left")
if tok.pad_token is None:
    tok.pad_token = tok.eos_token
model = AutoModelForCausalLM.from_pretrained(model_name, dtype=torch.bfloat16).to("cuda").eval()
out_dir = Path(f"runs/{name}/eval/ntrex_dev")
out_dir.mkdir(parents=True, exist_ok=True)
rows = []
for d in DIRS:
    segs = [json.loads(l) for l in open(f"data/processed/{d}/ntrex_dev.jsonl")][:N]
    lang = LANG[d.split("-")[1]]
    for b in range(0, len(segs), BS):
        bs = segs[b:b + BS]
        prompts = [tok.apply_chat_template([{"role": "user", "content":
                   f"Translate the following English source text to {lang}:\nEnglish: {s['src']}\n{lang}: "}],
                   tokenize=False, add_generation_prompt=True) for s in bs]
        enc = tok(prompts, return_tensors="pt", padding=True, add_special_tokens=False).to("cuda")
        with torch.inference_mode():
            gen = model.generate(**enc, do_sample=False, max_new_tokens=MAX_NEW)
        P = enc.input_ids.shape[1]
        for s, ids in zip(bs, gen[:, P:]):
            n = int((ids != tok.pad_token_id).sum())
            text = tok.decode(ids, skip_special_tokens=True).strip()
            rows.append(dict(seg_id=s["seg_id"], sample_idx=-1, model=model_name, thinking=False, temperature=0.0,
                             raw_output=text, reasoning="", translation=text, n_prompt_tokens=0,
                             n_reasoning_tokens=0, n_translation_tokens=n,
                             finish_reason="length" if n >= MAX_NEW else "stop", parse_ok=True))
    print(f"[{name}] {d} done", flush=True)
with open(out_dir / "rollouts.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
cfg = yaml.safe_load(open("runs/nllb_600m/eval/ntrex_dev/score.yaml"))
cfg["run_name"] = f"{name}/eval/ntrex_dev"
cfg["models"] = [{"name": model_name, "n_params": 2.0e9}]
(out_dir / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
print(f"[{name}] wrote {out_dir}", flush=True)
