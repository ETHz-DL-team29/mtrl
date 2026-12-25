from pathlib import Path
import importlib.util

import pytest

pytest.importorskip("numpy")
script = Path(__file__).resolve().parents[1] / "scripts/prompt_budget/analyze.py"
spec = importlib.util.spec_from_file_location("budget_analysis", script)
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)


def test_cap_precedes_ranking():
    def curve(costs, val):
        return [dict(step=i*100-1, pf=p, sec=3*i, chrf=q)
                for i, (p, q) in enumerate(zip(costs, val), 1)]

    b, plan = analysis.choose({"full": curve([2, 4, 6, 8], [1, 1, 5, 2]),
                               "stop": curve([1, 2, 3, 5], [1, 4, 2, 3])})
    assert b == 5
    assert plan['full_budget']['cap'] == 200 and plan['full_budget']['best'] == 99
    assert plan['full_budget']['pf'] == 4 and plan['full_budget']['best_pf'] == 2
    assert plan['full_next']['best'] == plan['full_end']['best'] == 299
    assert plan['stop_budget']['cap'] == 400 and plan['stop_budget']['best'] == 199


@pytest.mark.parametrize("split", ["ntrex_dev", "wmt26_test_sent"])
def test_historical_anchor_alignment(split):
    anchor = "exp1_sft_s11576"
    if not (analysis.RUNS / anchor / 'eval' / split / 'scores.jsonl').exists():
        pytest.skip("requires historical scores")
    arms = {f"{a}_{k}": anchor for a in ["full", "stop"] for k in ["budget", "next", "end"]}
    stats = analysis.summarize(split, arms)
    assert stats['paired']['budget']['ci'] == [0., 0.]
