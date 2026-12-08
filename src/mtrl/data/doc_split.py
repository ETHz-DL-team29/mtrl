"""Sentence-level translation of WMT26 documents (#9): split each source document into
sentences, translate them one by one, and join the translations back into the document.

Splitting follows Huaqing's WMT26 evaluation (branch `huaq`,
experiments/dapo_2026-12-02/evaluation/segment.py): pysbd English sentence boundaries, no
boundary inside a URL, inline code or a fenced code block, and the source whitespace between
units kept as separators. In addition every newline is a boundary (WMT26 sources have one
paragraph per line, speech transcripts one utterance per line), so the layout survives.
Splitting is lossless: join(units, seps, tail) == text.
"""
from __future__ import annotations

import re
from dataclasses import replace

# Generation cap per sentence: tokens per source token, plus slack. References reach 5.9 target tokens
# per source token (en-hy, ntrex_dev; is 3.0, cs 2.8); 8x + 32 is about what the fixed 256 of ntrex_dev
# allows its ~28-token sources, and keeps a looping output from running to the document-level cap.
TOKENS_PER_SRC_TOKEN, TOKEN_SLACK = 8, 32
PROTECTED = re.compile(r"```[\s\S]*?```|`[^`\n]+`|https?://[^\s<>]+")


def split_document(text: str) -> tuple[list[str], list[str], str]:
    """(units, separators, tail): each unit is a stripped sentence, separators[k] the source
    text between unit k-1 and unit k, tail what follows the last unit."""
    import pysbd

    sbd = pysbd.Segmenter(language="en", clean=False, char_span=True)
    protected = [m.span() for m in PROTECTED.finditer(text)]
    ends, pos = {len(text)}, 0
    for line in text.split("\n"):
        ends.add(pos + len(line))
        ends.update(pos + span.end for span in sbd.segment(line) if line.strip())
        pos += len(line) + 1
    units, seps, cursor = [], [], 0
    for end in sorted(e for e in ends if not any(a < e < z for a, z in protected)):
        raw = text[cursor:end]
        if not raw.strip():
            continue                      # whitespace only: it becomes part of the next separator
        start = cursor + len(raw) - len(raw.lstrip())
        stop = start + len(raw.strip())
        seps.append(text[cursor:start])
        units.append(text[start:stop])
        cursor = stop
    return units, seps, text[cursor:]


def join_document(units: list[str], seps: list[str], tail: str) -> str:
    return "".join(s + u for s, u in zip(seps, units)) + tail


def split_segments(segs):
    """Documents -> (sentence segments, plans). Sentence k of document seg_id gets
    seg_id "{seg_id}#{k:04d}" and no reference; plans[i] = (n_units, seps, tail) of segs[i]."""
    units, plans = [], []
    for seg in segs:
        us, seps, tail = split_document(seg.src)
        plans.append((len(us), seps, tail))
        units += [replace(seg, seg_id=f"{seg.seg_id}#{k:04d}", src=u, ref=None) for k, u in enumerate(us)]
    return units, plans


def join_rollouts(segs, plans, unit_rolls):
    """Sentence rollouts (in split_segments order) -> one rollout per document: translations
    joined with the source separators, token counts summed, finish_reason "length" if any
    sentence was truncated, parse_ok only if every sentence parsed."""
    out, i = [], 0
    for seg, (n, seps, tail) in zip(segs, plans):
        rs = unit_rolls[i:i + n]
        i += n
        text = join_document([r.translation for r in rs], seps, tail)
        out.append(replace(rs[0], seg_id=seg.seg_id, raw_output=text, translation=text,
                           reasoning="\n".join(r.reasoning for r in rs if r.reasoning),
                           n_prompt_tokens=sum(r.n_prompt_tokens for r in rs),
                           n_reasoning_tokens=sum(r.n_reasoning_tokens for r in rs),
                           n_translation_tokens=sum(r.n_translation_tokens for r in rs),
                           finish_reason="length" if any(r.finish_reason == "length" for r in rs) else "stop",
                           parse_ok=all(r.parse_ok for r in rs),
                           reasoning_capped=any(r.reasoning_capped for r in rs)))
    return out
