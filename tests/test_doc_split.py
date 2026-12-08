import pytest

pytest.importorskip("pysbd")

from mtrl.common.records import Rollout, Segment
from mtrl.data.doc_split import join_document, join_rollouts, split_document, split_segments

SAMPLES = [
    "Dr. Smith gave 3.5 mg. It worked!",
    "See https://example.com/a.b?x=2. Next sentence.",
    "First.  Second?\n\nThird!",
    "Use `a.b()` safely. Done.",
    "Code:\n```python\na.b()\nc.d()\n```\nThen continue.",
    "No punctuation here",
    "  Spaces before.  After. \n",
    "Good morning.\nWhat do you do baby?\nIt is day two of Iceland.",
]


@pytest.mark.parametrize("text", SAMPLES)
def test_lossless(text):
    units, seps, tail = split_document(text)
    assert join_document(units, seps, tail) == text
    assert units and all(u == u.strip() and u for u in units)


def test_boundaries():
    assert split_document(SAMPLES[0])[0] == ["Dr. Smith gave 3.5 mg.", "It worked!"]
    assert split_document(SAMPLES[1])[0] == ["See https://example.com/a.b?x=2.", "Next sentence."]
    assert split_document(SAMPLES[2])[0] == ["First.", "Second?", "Third!"]
    assert split_document(SAMPLES[7])[0] == ["Good morning.", "What do you do baby?", "It is day two of Iceland."]
    assert split_document(SAMPLES[4])[0] == ["Code:", "```python\na.b()\nc.d()\n```", "Then continue."]


def _roll(seg_id, text, finish="stop", n=3):
    return Rollout(seg_id=seg_id, sample_idx=-1, model="m", thinking=False, temperature=0.0, raw_output=text,
                   reasoning="", translation=text, n_prompt_tokens=10, n_reasoning_tokens=0,
                   n_translation_tokens=n, finish_reason=finish, parse_ok=True)


def test_split_and_join_rollouts():
    segs = [Segment("en-is/wmt26_test/000000", "en-is", "A b. C d.\nE f.", "ref"),
            Segment("en-is/wmt26_test/000001", "en-is", "One.", None)]
    units, plans = split_segments(segs)
    assert [u.seg_id for u in units] == ["en-is/wmt26_test/000000#0000", "en-is/wmt26_test/000000#0001",
                                         "en-is/wmt26_test/000000#0002", "en-is/wmt26_test/000001#0000"]
    assert all(u.ref is None and u.direction == "en-is" for u in units)
    rolls = [_roll(u.seg_id, u.src.upper(), finish="length" if k == 1 else "stop") for k, u in enumerate(units)]
    docs = join_rollouts(segs, plans, rolls)
    assert [d.seg_id for d in docs] == [s.seg_id for s in segs]
    assert docs[0].translation == "A B. C D.\nE F." and docs[1].translation == "ONE."
    assert docs[0].n_translation_tokens == 9 and docs[0].n_prompt_tokens == 30
    assert docs[0].finish_reason == "length" and docs[1].finish_reason == "stop"
