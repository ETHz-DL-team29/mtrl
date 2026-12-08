"""GPU check for the frozen KL reference adapter (issue #8), as set up by mtrl.train.common.start.

Loads Qwen3.5-2B + an SFT adapter as the trainable `default` and again as the frozen `ref`, then checks:
  1. loading `ref` adds no trainable parameters;
  2. before any update, `ref` and `default` give the same log-probs (KL = 0);
  3. after an optimizer step on `default`, the log-probs differ and `ref` still equals a fresh load;
  4. switching to `ref` and back leaves `default` trainable, `ref` frozen and the model in train mode;
  5. a checkpoint saves only `default`.

    python scripts/pilots/check_kl_ref_adapter.py runs/exp1_sft/ckpt/step_011576/adapter
"""
import sys
import tempfile
from pathlib import Path

import torch

from mtrl.train.checkpoint import save
from mtrl.train.common import REF_ADAPTER
from mtrl.train.policy import load_adapter, load_base

path = sys.argv[1]
tok, model = load_base("Qwen/Qwen3.5-2B", "bf16")
model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
model.enable_input_require_grads()
model = load_adapter(model, path, trainable=True)
n_train = sum(p.numel() for p in model.parameters() if p.requires_grad)
model.load_adapter(path, adapter_name=REF_ADAPTER, is_trainable=False)
model.train()
params = [p for p in model.parameters() if p.requires_grad]
assert sum(p.numel() for p in params) == n_train, "ref added trainable parameters"
print(f"1. trainable params unchanged: {n_train:,}")

ids = tok(["Translate into Icelandic: The weather is nice today, and the children are playing outside."],
          return_tensors="pt").input_ids.cuda()


def logp(name):
    model.set_adapter(name, inference_mode=name == REF_ADAPTER)
    with torch.no_grad():
        out = torch.log_softmax(model(input_ids=ids).logits.float(), -1)
    model.set_adapter("default")
    return out


d0, r0 = logp("default"), logp(REF_ADAPTER)
assert torch.equal(d0, r0), (d0 - r0).abs().max()
print("2. default == ref before training")

opt = torch.optim.AdamW(params, lr=1e-3)
loss = -model(input_ids=ids).logits.float().log_softmax(-1)[0, :-1].gather(-1, ids[0, 1:, None]).mean()
loss.backward()
assert all(p.grad is None for n, p in model.named_parameters() if f".{REF_ADAPTER}." in n), "grad on ref"
opt.step()
d1, r1 = logp("default"), logp(REF_ADAPTER)
assert not torch.equal(d1, d0) and torch.equal(r1, r0)
print(f"3. after a step: default moved (max |dlogp| {(d1 - d0).abs().max():.3f}), ref unchanged")

flags = {n: p.requires_grad for n, p in model.named_parameters() if "lora_" in n}
assert all(v for n, v in flags.items() if ".default." in n) and not any(v for n, v in flags.items() if f".{REF_ADAPTER}." in n)
assert model.training and model.active_adapter == "default"
print("4. after switching: default trainable, ref frozen, train mode, active = default")

with tempfile.TemporaryDirectory() as d:
    out = save(Path(d), 0, model, opt)
    files = sorted(str(p.relative_to(out / "adapter")) for p in (out / "adapter").rglob("*") if p.is_file())
    assert not any(f.startswith(REF_ADAPTER + "/") for f in files), files
    print(f"5. checkpoint adapter files: {files}")
print("ALL OK")
