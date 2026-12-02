"""Writes the Colab notebooks (edit here, not in the .ipynb files):

    python setup/make_colab_notebooks.py

  setup/colab_run.ipynb         template: set REF and CONFIGS in the first code cell, Run all
  setup/colab_smoke_test.ipynb  checks a fresh runtime end to end (setup, tests, SFT, RL, resume)
  setup/colab_nllb_baseline.ipynb  NLLB reference point on ntrex_dev (scripts/pilots/nllb_baseline.py)

Both are thin: installation is setup/colab_setup.sh, the experiment pipeline is
scripts/run_experiments.py, the experiment itself is a training YAML.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_URL = "https://github.com/ETHz-DL-team29/mtrl.git"
DRIVE = "/content/drive/MyDrive/mtrl"   # must match configs/env/_colab.yaml (runs_dir, ckpt_dir)


def md(s):
    return {"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(keepends=True)}


def code(s):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": s.strip("\n").splitlines(keepends=True)}


CLONE = f"""
from google.colab import drive
drive.mount('/content/drive')
import os
for d in ('runs', 'ckpt', 'data_cache'):
    os.makedirs(f'{DRIVE}/{{d}}', exist_ok=True)

%cd /content
if not os.path.isdir('/content/mtrl/.git'):
    !git clone -q {REPO_URL} /content/mtrl
!git -C /content/mtrl fetch -q && git -C /content/mtrl checkout -q {{REF}} && (git -C /content/mtrl pull -q --ff-only 2>/dev/null || true)
%cd /content/mtrl
!git log --oneline -1
"""

SETUP = """
!bash setup/colab_setup.sh
import sys
sys.path.insert(0, '/content/mtrl/src')   # this kernel started before mtrl was installed
from mtrl.common.config import load_dotenv
os.environ.pop('MTRL_ENV', None)          # take the value colab_setup.sh just wrote
load_dotenv()
print('MTRL_ENV =', os.environ['MTRL_ENV'])
from google.colab import userdata
os.environ['HF_TOKEN'] = userdata.get('HF_TOKEN')   # Colab secret; data prep downloads gated FLORES+
"""


def colab_run():
    return [
        md("""
# mtrl on Colab: run experiments

The experiment is a training YAML; this notebook only runs it. To use it:

1. **Runtime → Change runtime type**: **L4** (recommended, bf16) or A100 40/80 GB.
   T4 only does fp16, which may overflow with Qwen3.5.
2. **Secrets** (🔑, left bar): `HF_TOKEN` of a Hugging Face account that accepted the
   terms of `openlanguagedata/flores_plus`, with notebook access on.
3. Edit the **first code cell** (`REF`, `CONFIGS`, `EVAL`).
4. **Runtime → Run all.**

What happens (`scripts/run_experiments.py`):

| Step | What |
|---|---|
| setup | `setup/colab_setup.sh`: packages, scorer and mtdata venvs, env config for this GPU (skips what is already there) |
| data | builds the splits for the directions the configs use; cached on Drive (`mtrl/data_cache`), so later sessions skip it |
| train | each config in order; runs and checkpoints are on Drive (`mtrl/runs`, `mtrl/ckpt`) |
| evaluate | greedy evaluation on the config's eval split (NTREX-128 `ntrex_dev` by default) |
| compare | one table over these runs |

**Disconnected?** Open the notebook again and Run all: finished steps are skipped and
training resumes from its last checkpoint. Set `schedule.max_hours` in the config below
the session length to stop cleanly with a checkpoint.

**Trying a variation without committing it:** write a YAML on Drive that inherits from
one in the repo, and put its path in `CONFIGS`:

```yaml
# /content/drive/MyDrive/mtrl/configs/try_lr.yaml
base: /content/mtrl/configs/train/ym/wide_all_ref.yaml
run_name: try_lr_5e-5
optim: {lr: 5.0e-5}
```

The merged config and the git commit end up in `mtrl/runs/<run_name>/config.resolved.yaml`.
Move configs worth keeping into `configs/train/` in the repo.

**Speed:** Colab's CPU makes small batches and token-by-token generation about 3x slower
than the local server; RL runs are better there (docs/training.md, Platforms).
"""),
        code("""
# ---------------- edit this cell only ----------------
REF = 'main'                  # branch, tag or commit of the code (a commit pins the run)
CONFIGS = [                   # training YAMLs, run in order: repo paths or files on Drive
    'configs/train/quick_sft.yaml',
]
EVAL = True                   # evaluate each run after training
# ------------------------------------------------------
"""),
        md("## Drive and code"),
        code(CLONE),
        md("## Setup (idempotent)"),
        code(SETUP),
        md("## Data, training, evaluation"),
        code(f"""
args = ' '.join(CONFIGS) + ('' if EVAL else ' --no-eval')
!python scripts/run_experiments.py {{args}} --data-cache {DRIVE}/data_cache
"""),
        md("## Training curves"),
        code(f"""
import json, pathlib
import matplotlib.pyplot as plt
from mtrl.common.train_config import load_train_config

fig, axes = plt.subplots(1, 2, figsize=(12, 3.5))
for cfg in CONFIGS:
    name = load_train_config(cfg).train.run_name
    run = pathlib.Path('{DRIVE}/runs') / name
    tl = [x for x in map(json.loads, (run / 'train_log.jsonl').read_text().splitlines()) if not x.get('skipped')]
    if not tl:
        continue
    key = 'reward' if 'reward' in tl[0] else 'loss'
    axes[0].plot([x['step'] for x in tl], [x[key] for x in tl], label=f'{{name}} ({{key}})')
    vp = run / 'val_log.jsonl'
    vl = [v for v in map(json.loads, vp.read_text().splitlines()) if 'val_chrf' in v] if vp.exists() else []
    axes[1].plot([v['step'] for v in vl], [v['val_chrf'] for v in vl], marker='o', label=name)
axes[0].set_title('training: reward (RL) or loss (SFT)'); axes[0].set_xlabel('step'); axes[0].legend()
axes[1].set_title('validation chrF++ (ntrex_val)'); axes[1].set_xlabel('step'); axes[1].legend()
plt.tight_layout(); plt.show()
"""),
    ]


def colab_smoke_test():
    return [
        md("""
# mtrl on Colab: smoke test

Checks a fresh runtime end to end: setup, unit tests, a few SFT and RL steps with
Qwen3.5-2B on en-is and en-kk, and resume from a checkpoint. About 15–25 minutes, mostly
installs and the first model download. Pick **L4** (or A100) under Runtime → Change
runtime type, add the `HF_TOKEN` secret (🔑; an account that accepted the
`openlanguagedata/flores_plus` terms), then Run all. To run real experiments use `setup/colab_run.ipynb`.
"""),
        code("REF = 'main'   # branch or commit to test"),
        code(CLONE),
        code(SETUP),
        md("## Unit tests"),
        code("!python -m pytest -q tests 2>&1 | tail -3"),
        md("## SFT and RL smoke runs (6 steps each), starting from scratch"),
        code(f"""
!rm -rf {DRIVE}/runs/quick_sft {DRIVE}/runs/quick_rl {DRIVE}/ckpt/quick_sft {DRIVE}/ckpt/quick_rl
!python scripts/run_experiments.py configs/train/quick_sft.yaml configs/train/quick_rl.yaml --no-eval --data-cache {DRIVE}/data_cache
"""),
        md("## Resume: raise the step count; training must continue at step 6, not 0"),
        code("""
!sed -i 's/steps: 6/steps: 8/' configs/train/quick_sft.yaml
!python scripts/train.py configs/train/quick_sft.yaml 2>&1 | grep -E "resumed|^\\[sft\\]" | cut -c1-160
!git checkout -q configs/train/quick_sft.yaml
"""),
        md("## Summary to report back"),
        code(f"""
import json, pathlib
runs = pathlib.Path('{DRIVE}/runs')
for r in ['quick_sft', 'quick_rl']:
    log = [x for x in map(json.loads, (runs / r / 'train_log.jsonl').read_text().splitlines()) if not x.get('skipped')]
    val = [json.loads(l) for l in (runs / r / 'val_log.jsonl').read_text().splitlines()] if (runs / r / 'val_log.jsonl').exists() else []
    print(r, '| steps', len(log), '| max vram_gb', max(x.get('vram_gb', 0) for x in log),
          '| median sec/step', sorted(x['sec'] for x in log[1:])[len(log[1:]) // 2] if len(log) > 1 else None,
          '| min loss_scale', min(x.get('loss_scale', 1.0) for x in log),
          '| last val', {{k: v for k, v in (val[-1] if val else {{}}).items() if k in ('val_chrf', 'val_gate_pass', 'error')}})
"""),
    ]


def colab_nllb_baseline():
    return [
        md("""
# mtrl on Colab: NLLB reference point

Translates the same 5 × 200 `ntrex_dev` segments as `runs/exp1_base` with a dedicated MT
model (`scripts/pilots/nllb_baseline.py`) and scores them with the full metric set, to see
whether Qwen3.5-2B is unusually weak on these languages. About 15 minutes on an L4 or A100,
mostly setup. Add the `HF_TOKEN` secret (🔑), then Run all. Results land on Drive in
`mtrl/runs/<name>/eval/ntrex_dev/` (`scores.jsonl`).
"""),
        code("""
REF = 'main'
MODELS = [   # (Hugging Face id, parameter count, output name)
    ('facebook/nllb-200-distilled-600M', 0.6e9, 'nllb_600m'),
    ('facebook/nllb-200-distilled-1.3B', 1.3e9, 'nllb_1.3b'),
]
"""),
        code(CLONE),
        code(SETUP),
        md("## ntrex_dev only (no training data needed)"),
        code("""
import sys, yaml
from pathlib import Path
sys.path.insert(0, 'scripts')
from prepare_train_data import write_split
from mtrl.data import ntrex_converter as NT
langs = yaml.safe_load(open('configs/languages.yaml'))
for d in ['en-hy', 'en-kk', 'en-be', 'en-is', 'en-cs']:
    c = d.split('-')[1]
    write_split(Path('data'), d, 'ntrex_dev', NT.from_ntrex(Path('data'), {'code': c, **langs[c]}, 'ntrex_dev'), False)
"""),
        md("## Translate and score"),
        code(f"""
for model, n_params, name in MODELS:
    !python scripts/pilots/nllb_baseline.py --model {{model}} --n-params {{n_params}} --name {{name}}
    !/content/score-venv/bin/python scripts/score.py --config {DRIVE}/runs/{{name}}/eval/ntrex_dev/score.yaml 2>&1 | grep "\\[score\\]"
"""),
        md("## Summary"),
        code(f"""
import json, statistics as st
from collections import defaultdict
for _, _, name in MODELS:
    rows = [json.loads(l) for l in open('{DRIVE}/runs/' + name + '/eval/ntrex_dev/scores.jsonl')]
    by = defaultdict(list)
    for r in rows:
        by[r['seg_id'].split('/')[0]].append(r)
    for d, rs in sorted(by.items()):
        print(name, d, 'COMET-22', round(st.mean(r['metrics'].get('comet22', 0) for r in rs), 4),
              'gate', round(st.mean(r['gate_ok'] for r in rs), 3))
"""),
    ]


def write(path, cells):
    nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "L4"},
                                       "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                       "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 0}
    path.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")
    print(path)


if __name__ == "__main__":
    write(HERE / "colab_run.ipynb", colab_run())
    write(HERE / "colab_smoke_test.ipynb", colab_smoke_test())
    write(HERE / "colab_nllb_baseline.ipynb", colab_nllb_baseline())
