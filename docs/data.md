# Data: directions and datasets, and why

Which language directions and which data post-training uses, with the reason for each
choice. The data is built by `python scripts/prepare_train_data.py` from
`configs/train_data.yaml`. The pilots behind the language choice are in
[language_selection.md](language_selection.md).

## 0. Constraints (proposal and TA feedback)

| Constraint | Source |
|---|---|
| Low-resource English→xx directions covered by WMT26 | proposal, "Data and models" |
| Training on WMT26 general-MT data plus public parallel data collected with MTData | same |
| The language set is fixed by a pilot: headroom, intra-group reward variance at $G=8$, $T=1.0$, gate failure rate | same |
| Headline results on held-out WMT26 test sets: chrF++ and COMET-22 (need references), COMETKiwi22, cESA | proposal, "Evaluation" |
| FLORES+ excluded from headline results (Qwen has likely seen it) | proposal; TA reply of 2026-10-21 |
| Hyperparameters tuned on development data only | proposal, "Experiments" |

## 1. Directions

**Chosen: en-hy (Armenian), en-kk (Kazakh), en-be (Belarusian), en-is (Icelandic), plus
en-cs (Czech) as a mid-resource control.** Main model: Qwen3.5-2B.

Every candidate has to pass five checks; failing any one rules it out:

| Check | Why |
|---|---|
| (1) The WMT26 test set has a reference (human or PseudoRef) | headline chrF++ / COMET-22 need one |
| (2) Training data exists (WMT26 mtdata recipe) | the SFT warm-up and the equal-compute SFT baseline need parallel data |
| (3) A development set exists outside the WMT26 test set | tuning must not touch the test set |
| (4) The reward can be trusted for the language: when the base model drifts off-target, the gate catches it | otherwise RL games the reward (see lij below) |
| (5) Qwen3.5-2B gets a learning signal: few zero-variance groups, headroom left | groups without variance give GRPO no gradient; their compute is wasted |

| Direction | (1) Reference | (2) Data | (3) Dev set | (4) Reward trustworthy | (5) 2B signal | Decision |
|---|---|---|---|---|---|---|
| en-hy | PseudoRef | yes | NTREX | yes: 0.8B drifts into Russian, the gate rejects it by script | 12% zero-variance, chrF 26.7 | **chosen** |
| en-kk | PseudoRef | yes | NTREX | yes: drifts into Russian, fastText rejects it | 6%, chrF 27.4 | **chosen** |
| en-be | PseudoRef | yes | NTREX | yes: drifts into Russian, fastText rejects it | 2%, chrF 32.3 | **chosen** |
| en-is | human | yes | NTREX, WMT24++, WMT25 | yes | 22%, chrF 27.0 | **chosen**: the only low-resource direction with a human WMT26 reference, so headline results do not rest on synthetic references alone |
| en-cs | human | yes | NTREX, WMT24++, WMT25 | yes | 1%, chrF 41.7 | **control**: does a method also work on a language the model already handles? |
| en-et | human / PseudoRef | yes | yes | yes | 15%, chrF 35.4 | not chosen: mid-resource (~140M OPUS pairs), same role as cs at extra compute |
| en-lij | human | 43k pairs | ZenaMT val | **no**: outputs are Italian; neither fastText nor MetricX tells them apart | – | not chosen |
| en-lld | human | almost only UI strings | FLORES+ only | **no**: same | – | not chosen |
| en-sme | human | UI strings, many misalignments | none | **no**: outputs are Finnish; lid.176 has no Sámi label | – | not chosen |
| other English→xx | PseudoRef only | yes | yes | – | – | not chosen: not low-resource (de, ja, ko, ru, uk, zh, th, id) |

Pilot numbers (120 sentences per direction, single run): [language_selection.md](language_selection.md),
sections 4 and 5.

**About PseudoRef.** On 2026-09-20 WMT26 released `data/systems/PseudoRef.jsonl`: for each
document, the system output with the best cESA human scores, with low-scoring segments
repaired. It makes reference-based metrics possible for hy / kk / be, but it is biased
towards the systems it was built from, so results that use it are reported separately
(`meta.ref_type`). en-is has both a human reference and PseudoRef (kept in
`meta.pseudoref`), which allows estimating how far the two disagree.

## 2. Training data

**Rule, the same for every direction: the human-translated, general-domain corpora of the
WMT26 constrained mtdata recipe.**

| Corpus | Content | Used | Reason |
|---|---|---|---|
| TED2020 | TED talk subtitles, volunteer translations | yes | human, conversational, close to the WMT26 speech domain (2/3 of the test set) |
| QED | educational video subtitles, crowd translations | yes | same |
| Wikimedia | Wikipedia articles (Content Translation) | yes | human translation / post-editing, general domain |
| Tatoeba | example sentences | yes | human; many are short and removed by the 4-word minimum |
| News Commentary | news commentary | yes (kk, cs have it) | human, news domain |
| NLLB, CCMatrix, CCAligned, ParaCrawl, HPLT, WikiMatrix | web-mined | no | noisy (the recipe itself comments NLLB-lij out as "noisy"); the human corpora are large enough; using them would need a filter design that becomes a research variable of its own |
| GNOME, KDE, Ubuntu, translatewiki | software strings | no | wrong domain, very short, placeholders |
| XLEnt, wikititles | entity names, titles | no | not sentences |
| Bible, Tanzil | religious text | no | archaic register |
| OpenSubtitles | film subtitles | no | aligned by timing, many misalignments; the human corpora are enough |

**Cleaning** (`src/mtrl/data/parallel_corpus.py`; what each rule removed is counted in
`data/processed/{direction}/wmt_train.stats.json`):

1. English side 4–80 words: shorter has no translation content, longer exceeds the SFT `max_len`.
2. English side identified as English by fastText: removes reversed or misaligned pairs.
3. **The target side must pass the gate the RL reward uses** (not empty, not a copy of the
   source, right script, right fastText language, plausible length ratio). A reference the
   reward would score 0 should not be an SFT target; training data and reward follow the
   same standard.
4. Deduplicated on the normalised English side; the first occurrence wins.
5. **Decontamination** against NTREX-128, FLORES+ and the WMT26 test set: a pair is dropped
   when its normalised English side equals a sentence of those sets (documents are split
   into sentences) or shares any word 8-gram with them (catches a training sentence inside
   a multi-sentence WMT26 paragraph). A source listed in `decontaminate` that is missing is
   an error, never skipped: skipping it would change which pairs survive and so the sampled
   training set.
6. Shuffled (fixed seed) and capped at **20,000 pairs per direction**.

**Why the same 20k for every direction:** data size must not confound comparisons across
languages. 1000 RL steps use 1000 sources; 1000 SFT steps × 8 use 8000 examples, so 20k is
2.5 epochs with room for a longer equal-compute SFT baseline. kk and is have the fewest
clean human pairs (about 31k each), so the cap binds nowhere.

## 3. Development data

**NTREX-128**: the 1997 English sentences of newstest2019, translated by professional
translators into 128 languages, covering all five directions.

| Split | Sentences | Use |
|---|---|---|
| `ntrex_val` | 200 | greedy validation during training (curves, early stopping) |
| `ntrex_dev` | 1797 | model selection, development evaluation |

Why:
- **The same English sentences** for every direction, so development results are comparable
  across languages.
- **Human references** throughout.
- One of the development sets the WMT26 task page recommends.
- Its English side has been public since 2019 and may be in the pretraining data, like
  FLORES+; it is used for development only, never for headline results.

Not chosen: WMT24++ and WMT25 cover only is / cs; FLORES+ has no be, and the proposal
excludes it.

## 4. Test data

**WMT26 General MT test set**, 198 documents per direction (speech 133, social 44, news 14,
software 7).

| Direction | Reference |
|---|---|
| en-is, en-cs | human (`meta.ref_type: human`) |
| en-hy, en-kk, en-be | PseudoRef (`meta.ref_type: pseudoref`) |

Evaluated once, at the end, for the selected systems. Inputs are whole documents (852
characters on average); how to handle their length is still open.

## 5. Build results (2026-12-02, local 4070 SUPER server)

### Training data

| Direction | Read | Clean | Used | Largest removals | The 20k come from |
|---|---|---|---|---|---|
| en-hy | 99,095 | 55,846 | 20,000 | duplicates 21,717 (QED overlaps TED), too short 10,639 | TED 12.1k, Wikimedia 3.9k, QED 3.8k, Tatoeba 0.2k |
| en-kk | 41,286 | 31,345 | 20,000 | duplicates 2,609, too short 2,389, length ratio 2,036 | News Commentary 8.7k, TED 5.2k, Wikimedia 4.8k, QED 1.1k |
| en-be | 62,048 | 44,727 | 20,000 | too short 6,716, duplicates 3,752, target language 2,078 | Wikimedia 7.1k, QED 6.6k, TED 4.2k, Tatoeba 2.1k |
| en-is | 44,093 | 30,797 | 20,000 | too short 5,187, duplicates 3,273, target language 2,580 | QED 12.1k, Tatoeba 4.7k, Wikimedia 1.9k, TED 1.3k |
| en-cs | 1,057,291 | 798,808 | 20,000 | duplicates 87,954, too short 70,531, length ratio 55,859 | News Commentary 6.6k, QED 6.2k, TED 3.9k, Wikimedia 2.6k |

Removed as development / test overlap: hy 23, kk 7, be 27, is 28, cs 189 pairs (exact
sentence or shared 8-gram; whole-sentence matching alone found 17 / 6 / 26 / 26 / 150).

### Development and test data

| Direction | `ntrex_val` | `ntrex_dev` | `wmt26_test` |
|---|---|---|---|
| en-hy, en-kk, en-be | 200 | 1797 | 198 documents, PseudoRef |
| en-is, en-cs | 200 | 1797 | 198 documents, human reference |

### Gate calibration

The RL gate applied to the human references themselves: if it rejected many of them, its
thresholds (length ratio, language) would not fit the language.

| Direction | NTREX references accepted | WMT26 references accepted |
|---|---|---|
| en-hy | 99.2% | 197/198 |
| en-kk | 98.4% | 197/198 |
| en-be | 98.1% | 197/198 |
| en-is | 98.3% | 198/198 |
| en-cs | 98.6% | 198/198 |

The few rejections are mostly length ratio (free translation, omissions) and fastText
mislabelling very short sentences. The thresholds are unchanged.
