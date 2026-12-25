"""Opt-in 2B timing control. Requires the training data, SFT adapter and an idle 4070 SUPER."""
import os
from pathlib import Path

import pytest

from mtrl.common.train_config import load_train_config
from mtrl.train import rl


@pytest.mark.skipif(os.environ.get("MTRL_POLICY_REPLAY") != "1", reason="explicit local GPU benchmark")
def test_fixed_rollout_updates(tmp_path, monkeypatch):
    import json
    import math

    import torch

    configs = Path(__file__).resolve().parents[1] / "configs/train/performance"
    runs = []
    for method in ("standard", "shared_prompt"):
        for suffix in ("", "_adaptive"):
            env = "local_4070SAdaptive_12G" if suffix else "local_4070S_12G"
            run = load_train_config(configs / f"{method}{suffix}.yaml", env)
            run.train.schedule["steps"] = 1
            run.env.paths["runs_dir"] = str(tmp_path)
            runs.append(run)

    # Keep the scorer resident. Reset the adapter and AdamW for every two-epoch update.
    session = rl.start(runs[0], need_scorer=True)
    try:
        initial = [p.detach().cpu().clone() for p in session.params]
        sample = rl._sample_until_signal
        records = []
        with monkeypatch.context() as m:
            m.setattr(rl, "start", lambda *args, **kwargs: session)
            m.setattr(rl, "checkpoint", lambda *args: None)
            m.setattr(session, "close", lambda: None)
            m.setattr(session, "log", lambda _, rec: records.append(rec))

            def replay(s, step, score_fn):
                if not frozen:
                    frozen.append(sample(s, source_step, score_fn))
                torch.cuda.synchronize()
                return frozen[0]

            m.setattr(rl, "_sample_until_signal", replay)
            for source_step in range(7):  # group 0 warms all paths
                frozen = []
                for run in (runs if source_step % 2 == 0 else reversed(runs)):
                    session.run = run
                    session.extra.clear()
                    session.optimizer.zero_grad(set_to_none=True)
                    session.optimizer.state.clear()
                    with torch.no_grad():
                        for p, value in zip(session.params, initial):
                            p.copy_(value)
                    rl.train(run)
                    rec = records[-1]
                    assert rec["n_rollouts_updated"] == 8 and math.isfinite(rec["grad_norm"])
                    print("REPLAY", json.dumps(dict(source_step=source_step, name=run.train.run_name,
                          **{k: rec[k] for k in ("sec_policy", "update_micro_batch", "max_tokens_per_row",
                             "n_gen_tokens", "B_test_flops", "B_back_flops", "loss", "grad_norm", "ratio")})))
                assert len({r["n_gen_tokens"] for r in records[-4:]}) == 1
    finally:
        session.close()
