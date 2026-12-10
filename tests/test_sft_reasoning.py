import json
from types import SimpleNamespace

from mtrl.common.records import Segment
from mtrl.train.sft import encode_example, load_reasoning


class _CharTok:
    """One id per character; the chat template is a fixed prefix plus the thinking-on opening."""

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, enable_thinking=True):
        return "P<think>\n" if enable_thinking else "P<think>\n\n</think>\n\n"

    def __call__(self, text, add_special_tokens=False):
        return SimpleNamespace(input_ids=[ord(c) for c in text])


def test_reasoning_is_masked(tmp_path):
    seg = Segment("en-is/x/0", "en-is", "the cat", "köttur")
    lang = {"name": "Icelandic"}
    p = tmp_path / "r.jsonl"
    p.write_text(json.dumps({"seg_id": seg.seg_id, "raw_output": "hmm\n</think>\n\nkisa"}) + "\n"
                 + json.dumps({"seg_id": "en-is/x/1", "raw_output": "no close"}) + "\n")
    reasoning = load_reasoning(p)
    assert reasoning == {seg.seg_id: "hmm\n</think>\n\n"}
    ids, labels = encode_example(_CharTok(), seg, lang, "{src}", True, 100, 0, reasoning=reasoning[seg.seg_id])
    text = "".join(chr(i) for i in ids[:-1])
    assert text == "P<think>\nhmm\n</think>\n\nköttur"
    trained = "".join(chr(i) for i, lab in zip(ids, labels) if lab != -100 and i)
    assert trained == "köttur"
    # thinking off without reasoning: the same trained tokens after the empty think block
    ids0, labels0 = encode_example(_CharTok(), seg, lang, "{src}", False, 100, 0)
    assert "".join(chr(i) for i, lab in zip(ids0, labels0) if lab != -100 and i) == "köttur"
    # reasoning_loss: same sequence, the reasoning is trained too
    ids1, labels1 = encode_example(_CharTok(), seg, lang, "{src}", True, 100, 0,
                                   reasoning=reasoning[seg.seg_id], reasoning_loss=True)
    assert ids1 == ids
    assert "".join(chr(i) for i, lab in zip(ids1, labels1) if lab != -100 and i) == "hmm\n</think>\n\nköttur"
