"""Run one frozen split. GPU must be idle. Run dev before held-out testing."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from analyze import OUT, RUNS, ROOT, adapter_hashes, clean_revision, freeze, load, split_hashes

ENV = "local_4070SAdaptive_12G"
SFT = 'runs/exp1_sft/ckpt/step_011576/adapter'


def call(*args):
    print(*map(str, args), flush=True)
    subprocess.run(args, check=True)


def evaluate(key, adapter, split):
    val = split == 'ntrex_val'
    wmt = split == 'wmt26_test'
    label = 'wmt26_test_sent' if split == 'wmt26_test' else split
    d = RUNS / key / 'eval'
    d.mkdir(parents=True, exist_ok=True)
    digest = adapter_hashes(ROOT / adapter)
    digest = hashlib.sha256(json.dumps([digest, split, wmt, 32 if wmt else 16,
                                       2048 if wmt else 256, 40 if val else 200, 'greedy']).encode()).hexdigest()
    mark = d / f'{label}.sha256'
    if mark.exists() and mark.read_text() != digest:
        raise ValueError(f'Adapter changed for {key}')
    complete = d / label / 'score.yaml'
    if complete.exists() and not mark.exists():
        raise ValueError(f'Unidentified outputs for {key}')
    mark.write_text(digest)
    if not complete.exists():
        call(sys.executable, '-u', 'scripts/eval_adapter.py', 'configs/train/prompt_budget/full.yaml',
             '--env', ENV, '--adapter', adapter, '--name', key, '--split', split,
             '--limit', '40' if val else '200', '--batch-size', '32' if wmt else '16',
             *(['--doc-split', '--max-new-tokens', '2048'] if wmt else []))
    meta = json.loads((d / f'{label}_summary.json').read_text())['_meta']
    if (meta['adapter'] != adapter or meta['split'] != split or meta['sampling'] is not None
            or meta['doc_split'] != wmt or meta['max_new_tokens'] != (2048 if wmt else 256)
            or meta['batch_size'] != (32 if wmt else 16)):
        raise ValueError('Unexpected evaluation')
    if not val:
        score = Path.home() / 'miniforge3/envs/mtrl-score/bin/python'
        call(score, '-u', 'scripts/score.py', '--config', complete, '--env', ENV, '--metric', 'comet22')
        rows = load(d / label / 'scores.jsonl')
        if any(r['metrics'].get('comet22') is None for r in rows):
            raise ValueError(f'Missing COMET, check empty outputs in {key}')


def evaluation_pin():
    """Pin the evaluator independently of the training checkout, including on cache hits."""
    pin = dict(commit=clean_revision(), data=split_hashes('ntrex_val', 'ntrex_dev', 'wmt26_test'))
    path = OUT / 'evaluation.json'
    if not path.exists():
        with path.open('x') as f:
            json.dump(pin, f, indent=2)
    if pin != json.loads(path.read_text()):
        raise ValueError('Evaluation checkout or data changed')


def main(split):
    os.chdir(ROOT)
    os.environ.update(HF_HUB_OFFLINE='1', OMP_NUM_THREADS='1', PYTHONPATH=str(ROOT / 'src'))
    with (OUT/'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if subprocess.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader']).strip():
            raise RuntimeError('GPU busy')
        record = freeze()
        evaluation_pin()
        if split == 'ntrex_dev':
            evaluate('pb_anchor', SFT, 'ntrex_val')
        elif not (OUT/'ntrex_dev.json').exists():
            raise ValueError('Evaluate dev first')
        done = set()
        for name, row in record['plan'].items():
            arm = name.split('_')[0]
            if row['key'] not in done:
                evaluate(row['key'], f"runs/pb_{arm}_0/ckpt/step_{row['best']:06d}/adapter", split)
                evaluation_pin()
                done.add(row['key'])
        call(sys.executable, 'scripts/prompt_budget/analyze.py',
             'wmt26_test_sent' if split == 'wmt26_test' else split)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('split', choices=['ntrex_dev', 'wmt26_test'])
    main(p.parse_args().split)
