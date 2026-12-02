"""Pure numerical advantage transform; no model or optimizer dependencies."""
import math


def transform(groups, mode):
    assert mode in ('group', 'common')
    entries = []
    for group in groups:
        assert group['kept'] and group['reward_std'] > 1e-6
        for j, (out, active, advantage) in enumerate(zip(group['outputs'], group['loss_active'], group['advantages'])):
            if active:
                n = len(out['completion_ids'])
                assert n > 0 and math.isfinite(advantage)
                entries.append((group, j, n, float(advantage), float(advantage) * group['reward_std']))
    total = sum(x[2] for x in entries)
    assert total > 0
    rms_group = math.sqrt(sum(n * a * a for _, _, n, a, _ in entries) / total)
    rms_centered = math.sqrt(sum(n * d * d for _, _, n, _, d in entries) / total)
    assert rms_centered > 1e-8, 'Degenerate batch must be skipped, never force amplified'
    scale = rms_group / rms_centered
    changes = []
    for group, j, n, a, d in entries:
        new = a if mode == 'group' else scale * d
        group['advantages'][j] = new
        changes.append(dict(id=group['row']['id'], candidate=j, tokens=n, group_advantage=a, centered_reconstructed=d, used_advantage=new, reward_std=group['reward_std']))
    rms_used = math.sqrt(sum(x['tokens'] * x['used_advantage'] ** 2 for x in changes) / total)
    assert abs(rms_used - rms_group) <= 1e-10 * max(1., rms_group)
    return dict(mode=mode, active_tokens=total, group_rms=rms_group, centered_rms=rms_centered, common_scale=scale, used_rms=rms_used, group_weights_only_changed=mode=='common', rows=changes)
