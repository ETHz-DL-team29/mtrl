"""Single-seed feasibility probe for differentiable prefix sharing, not a speed benchmark.

Generate and score once per prompt from SFT, compare first-epoch gradients before
clipping, and run both optimizer steps with fresh AdamW state for each path.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import torch

from mtrl.common.train_config import load_train_config
from mtrl.train import rl
from mtrl.train.prompt_gradient import PromptGradient


def compare(a, b):
    a, b = a.double(), b.double()
    return {'cos': float(torch.dot(a, b)/(a.norm()*b.norm())),
            'relative': float((a-b).norm()/a.norm())}


def run_replay(folder):
    arms = {}
    for name in ['full', 'stop', 'grad']:
        cfg = load_train_config(f'configs/train/prompt_budget/{name}.yaml', 'local_4070SAdaptive_12G')
        cfg.train.schedule.update(steps=1, val_every=0)
        cfg.env.paths['runs_dir'] = folder
        arms[name] = cfg
    s = rl.start(arms['full'], need_scorer=True)
    try:
        initial = [p.detach().cpu().clone() for p in s.params]
        original_step, get_logp = s.optimizer_step, rl.token_logprobs
        sample, chain = rl._sample_until_signal, PromptGradient.backward

        def replay(session, step, score_fn):
            if not fixed:
                fixed.append(sample(session, source_step, score_fn))
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
            return fixed[0]

        def optimizer_step():
            if not grad:
                grad.append(torch.cat([p.grad.detach().flatten().cpu() for p in s.params]))
            norm = original_step()
            norms.append(norm)
            return norm

        def logp(*args, **kw):
            x, entropy = get_logp(*args, **kw)
            if not grad:
                values.append(x.detach().cpu())
            return x, entropy

        def back(prefix):
            edges.append(len(prefix.edges))
            chain(prefix)

        with (patch.object(rl, 'start', return_value=s), patch.object(s, 'close'),
              patch.object(rl, 'checkpoint'), patch.object(rl, '_sample_until_signal', replay),
              patch.object(s, 'optimizer_step', optimizer_step), patch.object(rl, 'token_logprobs', logp),
              patch.object(PromptGradient, 'backward', back)):
            for source_step in (1, 5, 2, 3):
                fixed, gradients, probs, costs = [], {}, {}, {}
                for tag in ['full', 'repeat', 'stop', 'grad']:
                    arm = 'full' if tag == 'repeat' else tag
                    s.run = arms[arm]
                    s.extra.clear()
                    s.optimizer.zero_grad(set_to_none=True)
                    s.optimizer.state.clear()
                    with torch.no_grad():
                        for p, value in zip(s.params, initial):
                            p.copy_(value)
                    grad, values, edges, rec, norms = [], [], [], {}, []
                    torch.cuda.empty_cache()
                    torch.cuda.reset_peak_memory_stats()
                    with patch.object(s, 'log', side_effect=lambda _, x: rec.update(x)):
                        rl.train(s.run)
                    if len(grad) != 1 or rec.get('n_rollouts_updated') != 8:
                        raise RuntimeError(f'No usable group {source_step}')
                    if len(norms) != 2 or not all(map(math.isfinite, norms)):
                        raise RuntimeError(f'Invalid optimizer steps {norms}')
                    if tag == 'grad' and edges != [48, 48]:
                        raise RuntimeError(f'Unexpected gradient edges {edges}')
                    gradients[tag] = grad[0]
                    batch = fixed[0][0][0]
                    probs[tag] = torch.cat(values)[batch.valid.cpu()]
                    costs[tag] = {'PF': (rec['B_test_flops']+rec['B_back_flops'])/1e15,
                                  'peak_GiB': torch.cuda.max_memory_allocated()/2**30,
                                  'edges': edges, 'norms': norms, 'micro': rec['update_micro_batch']}
                delta = {}
                for a, b in [('full', 'repeat'), ('full', 'grad'), ('full', 'stop'), ('grad', 'stop')]:
                    d = (probs[a]-probs[b]).abs()
                    delta[f'{a}_{b}'] = dict(**compare(gradients[a], gradients[b]),
                                              mean_logp=float(d.mean()), max_logp=float(d.max()))
                result = dict(step=source_step, prompt=batch.prompt_len, completion=batch.tokens.size(1),
                              distances=delta, costs=costs)
                print('PROBE', json.dumps(result, allow_nan=False), flush=True)
    finally:
        s.close()


if __name__ == '__main__':
    if os.environ.get('HF_HUB_OFFLINE') != '1':
        raise ValueError('Use the cached 2B model and offline scoring')
    Path('runs/pb').mkdir(exist_ok=True, parents=True)
    with Path('runs/pb/lock').open('a') as lock, tempfile.TemporaryDirectory() as folder:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader']).strip():
            raise RuntimeError('GPU busy')
        run_replay(folder)
