import json

from mtrl.data.wmt26_converter import from_wmt26, html_to_text

LANG_IS = {"name": "Icelandic", "wmt26": "isl_Latn"}


def test_html_to_text():
    assert html_to_text("<p>Hello &amp; welcome</p>\n<p>Line one<br>Line two</p>") == \
        "Hello & welcome\nLine one\nLine two"
    assert html_to_text("no tags &lt;b&gt;") == "no tags <b>"


def test_from_wmt26_filters_direction_and_reads_refs(tmp_path):
    rows = [
        {"doc_id": "d1", "domain": "news", "src_lang": "eng_Latn", "tgt_lang": "isl_Latn",
         "src_text": "<p>Hi</p>", "refs": {"refA": "<p>Hae</p>"}, "video": None, "screenshot": None,
         "gold_transcript": None},
        {"doc_id": "d2", "domain": "speech", "src_lang": "eng_Latn", "tgt_lang": "isl_Latn",
         "src_text": "asr text", "refs": {}, "video": {"id": "v", "path": "x.mp4"}, "screenshot": None,
         "gold_transcript": "gold text"},
        {"doc_id": "d3", "domain": "news", "src_lang": "eng_Latn", "tgt_lang": "hye_Armn",
         "src_text": "<p>Hi</p>", "refs": {}, "video": None, "screenshot": None, "gold_transcript": None},
        {"doc_id": "d4", "domain": "edu", "src_lang": "ces_Latn", "tgt_lang": "isl_Latn",
         "src_text": "Ahoj", "refs": {}, "video": None, "screenshot": None, "gold_transcript": None},
    ]
    path = tmp_path / "wmt26.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out = from_wmt26(path, LANG_IS)
    assert [r["meta"]["orig_id"] for r in out] == ["d1", "d2"]
    assert out[0]["src"] == "Hi" and out[0]["ref"] == "Hae"
    assert out[1]["ref"] is None and out[1]["meta"]["has_video"] and out[1]["meta"]["gold_transcript"] == "gold text"


def test_system_rollouts_matches_docs_and_requires_full_coverage(tmp_path):
    from mtrl.common.records import Segment
    from mtrl.data.wmt26_converter import read_pseudoref, system_rollouts

    p = tmp_path / "Sys A.jsonl"
    p.write_text("\n".join(json.dumps({"doc_id": d, "hypothesis": h, "metadata": {}}, ensure_ascii=False)
                           for d, h in [("d1", "<p>Hæ &amp; bless</p>\n<p>Tvö</p>"), ("d2", "Annað\u2028")]),
                 encoding="utf-8")
    hyps = read_pseudoref(p)
    segs = [Segment("en-is/wmt26_test/000001", "en-is", "B", "r", {"orig_id": "d2"}),
            Segment("en-is/wmt26_test/000000", "en-is", "A", "r", {"orig_id": "d1"})]
    rolls = system_rollouts(hyps, segs, "Sys A")
    assert [r.seg_id for r in rolls] == [s.seg_id for s in segs]
    assert [r.translation for r in rolls] == ["Annað", "Hæ & bless\nTvö"]     # U+2028 inside a string: one record
    assert all(r.model == "Sys A" and r.sample_idx == -1 and r.parse_ok for r in rolls)
    missing = segs + [Segment("en-is/wmt26_test/000002", "en-is", "C", "r", {"orig_id": "d3"})]
    assert system_rollouts(hyps, missing, "Sys A") is None
