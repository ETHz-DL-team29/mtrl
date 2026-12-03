"""Ask Qwen3.5-2B Icelandic questions (months, weekdays, declension, translation both ways,
free writing), thinking off and on, greedy, vLLM (run on LinuxServer, 2026-12-02):

    python scripts/pilots/probe_icelandic.py out.json

Findings: docs/experiments_2026-12-02.md, section 6.
"""
import json, sys
from vllm import LLM, SamplingParams
P = [
 ("months_is", "Hvað heita mánuðir ársins á íslensku? Teldu þá alla upp í réttri röð."),
 ("months_en", "List the twelve months of the year in Icelandic, in order."),
 ("june", "What is the Icelandic word for the month 'June'? Answer with one word."),
 ("days", "Hvað heita vikudagarnir á íslensku?"),
 ("capital", "Hvað heitir höfuðborg Íslands og hvað búa margir þar?"),
 ("is2en", "Translate into English: Ég fór í sund í gær og hitti gamlan vin minn sem ég hafði ekki séð í mörg ár."),
 ("en2is_simple", "Translate into Icelandic: In June, the commission published the results of a public consultation."),
 ("en2is_daily", "Translate into Icelandic: My grandmother lives in a small house near the sea, and every Sunday we drink coffee together."),
 ("decline", "Beygðu orðið 'hestur' í öllum föllum eintölu (nefnifall, þolfall, þágufall, eignarfall)."),
 ("write", "Skrifaðu stutta málsgrein (3–4 setningar) á íslensku um veðrið á Íslandi á veturna."),
 ("chat", "Hæ! Hvernig hefur þú það í dag? Geturðu sagt mér eitthvað skemmtilegt um íslenska hestinn?"),
 ("alþingi", "What is the Icelandic parliament called, and what does 'Welsh Parliament' translate to in Icelandic?"),
]
def main():
    llm = LLM("Qwen/Qwen3.5-2B", max_model_len=4096, gpu_memory_utilization=0.6, enforce_eager=True)
    tok = llm.get_tokenizer()
    sp = SamplingParams(temperature=0.0, max_tokens=400)
    out = {}
    for think in (False, True):
        prompts = [tok.apply_chat_template([{"role": "user", "content": q}], tokenize=False, add_generation_prompt=True,
                                           enable_thinking=think) for _, q in P]
        res = llm.generate(prompts, SamplingParams(temperature=0.0, max_tokens=1500 if think else 400))
        for (k, q), r in zip(P, res):
            out[f"{k}|think={think}"] = r.outputs[0].text
    json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
    print("done")


if __name__ == "__main__":
    main()
