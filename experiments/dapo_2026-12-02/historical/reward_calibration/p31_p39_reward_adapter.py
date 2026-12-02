"""Experimental reference-MetricX reward adapter; no neural training here.

Pass the error from the pinned source+hypothesis+reference MetricX scorer in
FP32. chrF++ is deliberately kept outside this experimental online reward.
Optional literal penalties are narrow checks, not a semantic correctness oracle.
"""
import math
from p31_p39_reward_methods import literal_guard,GUARD_PENALTY

def reference_metricx_reward(source,hypothesis,reference,metricx_error,apply_literal_penalty=False):
    if not math.isfinite(metricx_error):raise ValueError('Nonfinite MetricX error')
    error=min(25.,max(0.,float(metricx_error)));quality=1.-error/25.
    flags=literal_guard(source,reference,hypothesis)
    penalty=GUARD_PENALTY if apply_literal_penalty and flags['flagged'] else 0.
    return dict(reward=quality-penalty,metricx_error=error,metricx_quality=quality,chrF_online_weight=0.,literal_guard=flags,literal_penalty=penalty,experimental_not_policy_validated=True)
