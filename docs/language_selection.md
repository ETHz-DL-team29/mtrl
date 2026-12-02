# Language selection: data inventory and pilots (2026-11-22/23)

The proposal trains on WMT26 general-MT data plus MTData parallel corpora, develops on WMT26
development data (past test sets), reports headline results on the WMT26 test set, and
leaves FLORES+ out of headline results. It fixes the language set with a pilot. The
directions used before (is / lij / lld, and is / hy / be / kk / et in the zero-shot stage)
were picked ad hoc; this is the pilot. The resulting choice and its reasons: [data.md](data.md).

## 1. WMT26 test set (released 2026-06-18)

198 documents per English→X direction (news 14, social 44, software 7, speech 133),
852 characters on average.

| Human reference | No human reference |
|---|---|
| ces, deu, jpn, isl, ekk (Estonian), arz (Egyptian Arabic), lij, lld, sme | hye, bel, kaz, ind, kor, rus, tha, ukr, zho, zho_TW |

**Update 2026-11-23:** on 2026-09-20 the WMT26 repository added
`data/systems/PseudoRef.jsonl` ("add synthetic refs") for English→ bel, hye, kaz, ind, kor,
rus, tha, ukr, zho, zho_TW and deu, ekk, isl, jpn: hybrid synthetic references built from
the system outputs with the best cESA human scores, with low-scoring segments repaired. So
hy / be / kk can now report chrF++ / COMET-22, against synthetic references that are biased
towards the systems they come from (to be stated in the report). The cESA human
annotations are released too (GitHub release `humeval`), which the proposal's reward audit
can use.

## 2. Training corpora (WMT26 mtdata recipes, OPUS sizes)

| Direction | Parallel data | Quality |
|---|---|---|
| en-is | ~42.5M pairs on OPUS (CCMatrix, NLLB, HPLT, ParaCrawl, ...) | plenty |
| en-et | ~143M pairs | plenty |
| en-lij | ~43k unique sentence pairs: ZenaMT sentence 33k + document 19k, OLDI seed 6.2k, SMOL 1.7k, Tatoeba 160; NLLB (1.1M) is commented out in the recipe ("noisy") | real sentences, 14–23 words on average; enough for SFT |
| en-lld | 48k pairs, 46k of them Motorola phone UI strings; only 17k with >= 5 English words | mostly UI phrases, 6 words on average |
| en-sme | 78k pairs, nearly all KDE / Ubuntu UI and opus100, many misaligned (English paired with another language) | poor |

ZenaMT, OLDI seed, SMOL and all lld / sme corpora share no English sentence with FLORES+
dev/devtest or the WMT26 test set (normalised exact match).

mtdata 0.5.1 fails on ZenaMT (HF config name mismatch) and OLDI seed (parse error); they were
downloaded with huggingface_hub.

## 3. Development sets

| Direction | Available |
|---|---|
| is, et | WMT25 test (87 documents, references), WMT24++ (998 sentences), FLORES+, NTREX-128 |
| arz | WMT25 en-ar_EG, WMT24++ ar_EG |
| cs | WMT25, WMT24++, NTREX-128 |
| hy, kk, be | NTREX-128 (hy, kk also FLORES+; kk also WMT19 newstest) |
| lij | ZenaMT validation/test (112 / 104 sentences), FLORES+ |
| lld | FLORES+ only |
| sme | none |

WMT24++ carries a canary GUID for detecting whether it was trained on.

## 4. Pilot 1: base models on WMT24++

Setup: 120 random WMT24++ English sentences, the same for every direction (social 63,
literary 29, news 16, speech 12); Qwen3.5-0.8B and 2B, thinking off; per sentence one
greedy output and 8 samples at $T=1.0$; reward = gate × (1 − MetricX-QE/25). Config
`configs/pilots/pilot_langs.yaml`, data `scripts/pilots/prepare_wmt24pp_pilot.py`, full table
`docs/pilot_langs_summary.csv`.

| Direction | Model | chrF (greedy, sentence mean) | QE (greedy) ↓ | Gate failures | Zero-variance groups | Within-group reward std |
|---|---|---|---|---|---|---|
| en-cs (control) | 0.8B | 29.2 | 15.3 | 12% | 42% | 0.075 |
| | 2B | 37.8 | 10.0 | 4% | 6% | 0.148 |
| en-is | 0.8B | 14.6 | 20.0 | 25% | **62%** | 0.035 |
| | 2B | 24.5 | 17.4 | 8% | 32% | 0.074 |
| en-et | 0.8B | 22.5 | 21.4 | 19% | **72%** | 0.025 |
| | 2B | 34.5 | 15.7 | 8% | 27% | 0.075 |
| en-arz | 0.8B | 21.7 | 8.8 | 5% | 1% | 0.147 |
| | 2B | 24.9 | 6.1 | 9% | 0% | 0.173 |
| en-lij | 0.8B | – | 13.0 | 17% | 2% | 0.147 |
| | 2B | – | 10.8 | 9% | 0% | 0.143 |
| en-lld | 0.8B | – | 17.3 | 37% | 5% | 0.142 |
| | 2B | – | 12.8 | 11% | 0% | 0.127 |
| en-sme | 0.8B | – | 16.1 | 31% | 10% | 0.111 |
| | 2B | – | 16.6 | 21% | 3% | 0.119 |

A zero-variance group is one whose 8 rewards have a standard deviation below 0.02; GRPO gets
no gradient from it.

### Which language the outputs are in (fastText on the greedy outputs)

| Direction | 0.8B | 2B |
|---|---|---|
| en-is | is 101/120 | is 114/120 |
| en-arz | ar 120/120 | ar 118/120, arz 1 |
| en-lij | it 49, fr 21, oc 13, en 13 | it 97, lmo 7 |
| en-lld | **en 41**, ku 8, sq 7 | it 54, ca 15, es 9 |
| en-sme | en 27, no 20, fi 20 | **fi 27**, en 18, cs 16 |

Example: for the same English sentence, 2B gives almost the same output for lij and lld
("Congress ha non adoperà tuti i 12 lëgìs…" / "Congress ha non passàt tuti 12 lëgìs…"), a
generic northern-Italian mix; for sme it writes Finnish ("Kongressa ei loppu 12 laissa…").

## 5. Pilot 2: NTREX-128 (hy / kk / be)

Same setup on 120 NTREX-128 sentences (newstest2019 English with human references for is,
et, cs, hy, kk, be). Config `configs/pilots/pilot_ntrex.yaml`, data
`scripts/pilots/prepare_ntrex_pilot.py`, full table `docs/pilot_ntrex_summary.csv`.

| Direction | Model | chrF (greedy) | QE ↓ | Gate failures | Zero-variance groups | Within-group std | Greedy output language |
|---|---|---|---|---|---|---|---|
| en-cs (control) | 0.8B | 32.8 | 13.9 | 13% | 18% | 0.096 | cs 114 |
| | 2B | 41.7 | 7.6 | 6% | 1% | 0.174 | cs 119 |
| en-is | 0.8B | 16.7 | 20.7 | 21% | 48% | 0.040 | is 99 |
| | 2B | 27.0 | 15.9 | 11% | 22% | 0.083 | is 116 |
| en-et | 0.8B | 23.0 | 20.2 | 21% | 55% | 0.030 | et 105 |
| | 2B | 35.4 | 12.8 | 9% | 15% | 0.084 | et 119 |
| en-hy | 0.8B | **4.2** | 11.1 | **90%** | **98%** | 0.002 | **ru 70**, hy 26 |
| | 2B | 26.7 | 12.6 | 16% | 12% | 0.111 | hy 120 |
| en-kk | 0.8B | 14.5 | 14.4 | 60% | 54% | 0.032 | kk 65, **ru 45** |
| | 2B | 27.4 | 11.2 | 18% | 6% | 0.125 | kk 118 |
| en-be | 0.8B | 17.6 | 17.5 | 21% | 33% | 0.057 | be 96, ru 15 |
| | 2B | 32.3 | 9.8 | 8% | 2% | 0.138 | be 118 |

- **2B has a strong signal on hy / kk / be**: outputs are in the target language, only 2–12%
  zero-variance groups, fewer than is / et (15–22%).
- **0.8B is unusable on hy**: 70% of its outputs are Russian, 90% are rejected by the gate
  (mostly wrong script), 98% of groups carry no signal. On kk half the outputs are Russian.
- **The key difference from lij / lld:** here the language that impersonates the target is
  Russian, which fastText and the script check recognise, so the gate catches it (0.8B's
  Russian outputs for hy still get MetricX-QE ≈ 11, i.e. look good to MetricX alone). For
  lij / lld the impersonator is Italian and the gate cannot catch it.
- Corpora: hy 18.7M, kk 35.7M, be 48.7M pairs on OPUS, mostly web-mined (NLLB); the
  human-translated subsets are used (data.md).

## 6. Conclusions

1. **On lij / lld / sme the base model does not know the language.** It writes Italian, a
   dialect mix, Finnish or English, and MetricX-QE still scores these 10–17 with large
   within-group variance, so the "signal" looks good. That is exactly where RL games the
   reward (the earlier FLORES+ exploration saw lij / lld collapse into Italian). RL cannot
   teach a language from nothing; such directions would need SFT first and a reward that
   checks the language.
2. **lld and sme have no usable training data** (mostly UI strings), and sme has no
   development set.
3. **arz is a dialect problem**: the model writes Modern Standard Arabic, fastText calls
   almost all of it `ar`, and MetricX scores it well: again a close bigger language
   impersonating the target.
4. **On is / et the reward is trustworthy, but 0.8B at $T=1.0$ leaves most groups without
   signal** (48–72% zero-variance, mostly all 8 samples rejected or uniformly poor). 2B
   reduces this to 15–32%.
5. **cs, the mid-resource control, has the strongest signal on 2B.**
6. **hy / kk / be are the best low-resource directions on 2B**: trustworthy reward (the gate
   catches the drift into Russian), a strong learning signal, room to improve, and
   PseudoRef for evaluation.

## 7. Recommendation

| Role | Directions | Reference | Note |
|---|---|---|---|
| Low-resource main set | en-hy, en-kk, en-be | WMT26 PseudoRef (synthetic) | strongest signal on 2B; all three drift into Russian, which the gate recognises |
| Low-resource, human reference | en-is | WMT26 human | at least one headline direction independent of synthetic references |
| Mid-resource control | en-cs (en-et optional) | WMT26 human | does a method also help where the model is already competent? |
| Not chosen | lij, lld, sme, arz | – | the reward is fooled by a related bigger language, or there is no training / development data |

Main model 2B. 0.8B writes almost only Russian on hy; a 0.8B scale comparison needs SFT
first, or only is / be / cs.

Limits: 120 sentences per direction, one sampling run: enough to rule directions out; the
numbers must be re-checked on the full development set. lij / lld / sme have no WMT24++
reference, hence no chrF.
