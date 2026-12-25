"""Paired single-seed analysis. No model loading or score-dependent checkpoint choice."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / 'runs'
OUT = RUNS / 'pb'
LANGS = ('en-hy', 'en-kk', 'en-be', 'en-is', 'en-cs')
ARMS = ('full', 'stop')


def load(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def timeline(arm):
    path = RUNS / f'pb_{arm}_0'
    rows = load(path / 'train_log.jsonl')
    ts = {r['step']: r for r in rows}
    vs = {r['step']: r for r in load(path / 'val_log.jsonl')}
    if sorted(ts) != list(range(1000)) or sorted(vs) != list(range(99, 1000, 100)):
        raise ValueError(f'{arm}: incomplete training or validation')
    accum = dict(pf=0., sec=0., generation=0., policy=0., val_sec=0., skips=0, peak=0.)
    curve = []
    for i in range(1000):
        r = ts[i]
        if r.get('skipped'):
            accum['skips'] += 1
        else:
            if (r['n_rollouts_updated'] != 8 or (r['n_prefix_tokens'] > 0) != (arm != 'full')
                    or not math.isfinite(r['grad_norm'])):
                raise ValueError(f'{arm}: unexpected update {i}')
            p = r['n_prefix_tokens']
            n = r['n_exec_tokens']
            expected = 2 * 2e9 * (6 * (n - 8*p) + (2 if arm == 'stop' else 6)*p)
            if expected != r['B_back_flops']:
                raise ValueError(f'{arm}: bad cost at {i}')
        accum['pf'] += (r['B_test_flops'] + r['B_back_flops']) / 1e15
        accum['sec'] += r['sec']
        accum['generation'] += r['sec_gen']
        accum['policy'] += r.get('sec_policy', 0.)
        accum['peak'] = max(accum['peak'], r.get('vram_gb', 0.))
        if i not in vs:
            continue
        v = vs[i]
        if (v['val_n'] != 200 or set(v['by_direction']) != set(LANGS)
                or any(x['n'] != 40 for x in v['by_direction'].values()) or not math.isfinite(v['val_chrf'])):
            raise ValueError(f'{arm}: invalid val at {i}')
        if not (path / f'ckpt/step_{i:06d}/adapter/adapter_model.safetensors').is_file():
            raise ValueError(f'{arm}: missing checkpoint {i}')
        accum['val_sec'] += v['sec']
        curve.append(dict(**accum, step=i, chrf=v['val_chrf']))
    repeat = [r for r in rows if ts[r['step']] is not r]
    return dict(curve=curve, repeated_steps=len(repeat), repeated_sec=sum(x['sec'] for x in repeat),
                repeated_pf=sum(x['B_back_flops'] + x['B_test_flops'] for x in repeat)/1e15)


def choose(curves):
    budget = min(c[-1]['pf'] for c in curves.values())
    plan = {}
    for arm, curve in curves.items():
        eligible = [r for r in curve if r['pf'] <= budget]
        if not eligible:
            raise ValueError('No checkpoint under common budget')
        for name, cap in [('budget', len(eligible)), ('next', min(len(eligible)+1, len(curve))),
                          ('end', len(curve))]:
            best = max(curve[:cap], key=lambda r: (r['chrf'], -r['step']))
            last = curve[cap-1]
            plan[f'{arm}_{name}'] = dict(cap=last['step']+1, pf=last['pf'], sec=last['sec'],
                                         best=best['step'], chrf=best['chrf'], best_pf=best['pf'],
                                         key=f"pb_{arm}_0_s{best['step']}")
    return budget, plan


def freeze():
    logs = {a: timeline(a) for a in ARMS}
    budget, plan = choose({a: logs[a]['curve'] for a in ARMS})
    record = dict(budget=budget, plan=plan, logs=logs)
    dest = OUT / 'selection.json'
    if dest.exists() and json.loads(dest.read_text()) != record:
        raise ValueError('Frozen inputs changed')
    dest.write_text(json.dumps(record, indent=2, allow_nan=False))
    return record


def summarize(split, arms):
    count = {'ntrex_dev': 200, 'wmt26_test_sent': 198}[split]
    src = {}
    for lang in LANGS:
        path = ROOT / 'data/processed' / lang / (split.removesuffix('_sent') + '.jsonl')
        rows = load(path)[:count]   # same per-direction slice as train.common.load_split
        if len(rows) != count:
            raise ValueError(f'Incomplete input for {lang}')
        for r in rows:
            if r['seg_id'] in src or r['direction'] != lang:
                raise ValueError('Invalid source id')
            src[r['seg_id']] = r['src']
    grouped = {}
    for sid, text in src.items():
        grouped.setdefault(text, []).append(sid)
    if len(grouped) != count or any(len(ids) != 5 or {s.split('/')[0] for s in ids} != set(LANGS)
                                    for ids in grouped.values()):
        raise ValueError('Unmatched sources')
    candidates = {}
    details = {}
    for key in sorted(set(arms.values())):
        d = RUNS / key / 'eval'
        rows = load(d / split / 'scores.jsonl')
        if any(not math.isfinite(r['metrics'].get('comet22', float('nan'))) for r in rows):
            raise ValueError(f'Missing or invalid COMET score for {key}')
        vals = {r['seg_id']: 100*r['metrics']['comet22'] for r in rows}
        if len(rows) != len(src) or set(vals) != set(src) or not all(map(math.isfinite, vals.values())):
            raise ValueError(f'Incomplete scores for {key}')
        candidates[key] = np.array([[vals[i] for i in ids] for ids in grouped.values()])
        summary = json.loads((d / f'{split}_summary.json').read_text())
        details[key] = dict(comet=float(candidates[key].mean()),
                            by_lang=dict(zip(LANGS, candidates[key].mean(0).tolist())),
                            chrf=summary['all']['chrf'], gate=summary['all']['gate_pass'],
                            trunc=summary['all']['truncated'], mx_ref=summary['all']['metricx_ref'])
    rng = np.random.default_rng(20261225)
    draws = rng.integers(count, size=(5000, count))
    deltas = {}
    for cap in ('budget', 'next', 'end'):
        a, b = (arms[f'{arm}_{cap}'] for arm in ARMS)
        diff = (candidates[b] - candidates[a]).mean(1)
        deltas[cap] = dict(full=a, stop=b, delta=float(diff.mean()),
                           ci=np.quantile(diff[draws].mean(1), [.025, .975]).tolist())
    return dict(sources=count, models=details, paired=deltas)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['freeze', 'ntrex_dev', 'wmt26_test_sent'])
    opt = parser.parse_args()
    record = freeze()
    if opt.action == 'freeze':
        print(json.dumps(record['plan'], indent=2))
    else:
        comparisons = {k: v['key'] for k, v in record['plan'].items()}
        comparisons['anchor'] = 'exp1_sft_s11576'
        result = summarize(opt.action, comparisons)
        text = json.dumps(result, indent=2, allow_nan=False)
        (OUT / f'{opt.action}.json').write_text(text)
        print(text)
