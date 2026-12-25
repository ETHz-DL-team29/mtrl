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


def test_commit_guard_before_resume_and_at_analysis(tmp_path, monkeypatch):
    import json
    import yaml
    monkeypatch.setattr(analysis, "RUNS", tmp_path)
    monkeypatch.setattr(analysis, "OUT", tmp_path)
    monkeypatch.setattr(analysis, "adapter_hashes", lambda path: {})
    monkeypatch.setattr(analysis, "split_hashes", lambda *splits: {})
    records = {arm: {"git_commit": "first", "train": {"arm": arm}} for arm in analysis.ARMS}
    pin = dict(commit="first", arms=records, adapter={}, data={})
    monkeypatch.setattr(analysis, "training_inputs", lambda: pin)
    analysis.guard(start=True)
    for arm in analysis.ARMS:
        d = tmp_path / f"pb_{arm}_0"
        d.mkdir()
        (d / "config.resolved.yaml").write_text(yaml.safe_dump(records[arm]))
    analysis.guard()
    assert analysis.verify_training() == "first"
    monkeypatch.setattr(analysis, "training_inputs", lambda: dict(pin, commit="second"))
    for start in [False, True]:
        with pytest.raises(ValueError, match="Pinned"):
            analysis.guard(start=start)
    assert json.loads((tmp_path/"training.json").read_text())["commit"] == "first"
    monkeypatch.setattr(analysis, "training_inputs", lambda: pin)
    path = tmp_path / "pb_stop_0/config.resolved.yaml"
    path.write_text(yaml.safe_dump(dict(records["stop"], git_commit="other")))
    with pytest.raises(ValueError, match="mismatch"):
        analysis.guard()
    with pytest.raises(ValueError, match="mismatch"):
        analysis.verify_training()
    (tmp_path / "training.json").unlink()
    with pytest.raises(ValueError, match="Refusing"):
        analysis.guard(start=True)

def test_pre_pin_analysis_preserves_selection_and_refuses_mixed_history(tmp_path, monkeypatch):
    import json
    import yaml
    monkeypatch.setattr(analysis, 'OUT', tmp_path)
    monkeypatch.setattr(analysis, 'RUNS', tmp_path)
    point = dict(step=99, pf=1., sec=1., chrf=35.)
    monkeypatch.setattr(analysis, 'timeline', lambda arm: dict(curve=[point]))
    commit = 'a' * 40
    pair = tmp_path / 'pair.log'
    pair.write_text(commit + '\n')
    for arm in analysis.ARMS:
        folder = tmp_path / f'pb_{arm}_0'
        folder.mkdir()
        config = folder / 'config.resolved.yaml'
        config.write_text(yaml.safe_dump(dict(git_commit=commit)))
        log = tmp_path / f'{arm}.log'
        log.write_text('[train] env test\n')
    selection = analysis.freeze()
    assert 'training_commit' not in selection and not (tmp_path / 'training.json').exists()
    assert selection == analysis.freeze()
    log.write_text('[train] env test\n[train] resumed from step 5\n')
    with pytest.raises(ValueError, match='legacy'):
        analysis.freeze()
    log.write_text('[train] env test\n')
    config.write_text(yaml.safe_dump(dict(git_commit='b' * 40)))
    with pytest.raises(ValueError, match='legacy'):
        analysis.freeze()
    pair.write_text((commit + '\n') * 2)
    with pytest.raises(ValueError, match='exactly one'):
        analysis.freeze()
    assert json.loads((tmp_path / 'selection.json').read_text()) == selection


def test_evaluation_pin(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, 'analyze', analysis)
    spec = importlib.util.spec_from_file_location("budget_eval", script.with_name('evaluate.py'))
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    monkeypatch.setattr(ev, 'OUT', tmp_path)
    monkeypatch.setattr(ev, 'clean_revision', lambda: 'a')
    monkeypatch.setattr(ev, 'split_hashes', lambda *splits: {'val': 'hash'})
    ev.evaluation_pin()
    ev.evaluation_pin()
    monkeypatch.setattr(ev, 'clean_revision', lambda: 'b')
    with pytest.raises(ValueError, match='Evaluation'):
        ev.evaluation_pin()
    monkeypatch.setattr(ev, 'clean_revision', lambda: 'a')
    monkeypatch.setattr(ev, 'split_hashes', lambda *splits: {'val': 'other'})
    with pytest.raises(ValueError, match='Evaluation'):
        ev.evaluation_pin()
