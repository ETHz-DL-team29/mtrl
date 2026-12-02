# Evidence preceding the December release

The checkpoints below cover separate experiments. Step numbers are local to a lineage. The November 29 technical-retention step 96 is distinct from the December multidomain P96.

| Date | Experiment and observations | Interpretation |
|---|---|---|
| Nov 23–24 | Short/medium DAPO improved BLEU on 153 documents from 17.33 to 20.33. The independent-seed run scored 18.37 on those documents and 20.83 on all 198. | The strongest subset result did not repeat at the same magnitude. |
| Nov 24–25 | Reference MetricX control scored 20.372 BLEU / 39.640 chrF++ on all 198 documents. Adding a chrF++ reward anchor scored 20.903 / 40.653. | Favorable estimates, but the reliability criterion did not pass. |
| Nov 25–26 | KL60 reached 22.422 BLEU / 43.057 chrF++ on its development set. At step 120 the KL arm scored 21.681 / 42.625. Later expansion retained the KL60 anchor. | These development scores use a different corpus from WMT. The archived KL60 weights support inference; exact step-60 optimizer restoration is unavailable. |
| Nov 26 | Larger-source-batch screen matched 79,350 active token visits. Two arms used 80 versus 20 Adam updates, with update times of 1,170.0 versus 1,170.8 seconds. A subsequent online pilot missed the quality gates. | Fewer optimizer steps alone did not demonstrate wall-time savings. |
| Nov 27–28 | Reward and word-recovery experiments showed development gains without confirmed transfer. On confirmation240, R0 scored 21.541 BLEU, KL60 20.903 and R2_end 20.683. | The decline from R0 already appeared at the initialization checkpoint. |
| Nov 28 | Fresh online G64/B8 from R0 produced step 32. On the 153-document WMT subset it scored 18.171 BLEU against 17.329 for R0; the paired interval crossed zero. | Retained as the parent of the G16 continuation. |
| Nov 29 | G16/B32 P64 reached 22.003 BLEU / 41.223 chrF++ on WMT198. On its separate fresh final240 set, gains over R0 were +2.018 BLEU and +1.153 chrF++; both intervals excluded zero. | An important prior comparator. The technical-retention branch subsequently failed to establish broad improvement over P64. |
| Nov 30 | Reward calibration found 13/13 on natural validation pairs for both reference MetricX and the old mix. On eight lexical-conflict pairs, 5/8 versus 7/8 favored MetricX alone. Some semantic errors fooled multiple scorers. | A diagnostic result. The released P96 still uses the mixed reward. Candidate audits did not establish a model-capacity ceiling. |
| Dec 1–2 | Multidomain training continued from P64 to P88 and then P96. Development BLEU peaked early in the final continuation. P104, P112 and P120 were retained locally for analysis. | P96 was locked before its independent web and WMT scoring. |

## External systems on exactly the same WMT documents

The [external comparison](external_wmt26/comparison.json) and [official release hashes](external_wmt26/release.json) cover all 198 documents with identical English sources and refA. The submitted systems may use different context, decoding and retrieval. These are project automatic scores.

| System | BLEU | chrF++ |
|---|---:|---:|
| Gemma 4 31B | 35.07 | 53.13 |
| AMI | 32.34 | 50.34 |
| GPT OSS 120B | 31.38 | 50.15 |
| Qwen 3.6 27B | 28.40 | 46.77 |
| Gemma 4 4B | 25.79 | 43.99 |
| Project P96 | 22.32 | 41.73 |

AMI leads P96 by about 10.02 BLEU and 8.61 chrF++ on this benchmark. The intervals in the November external comparison use P64 as the comparator. The published AMI figure of 45.88 chrF++ comes from a different WMT25 experiment.

The dated evidence directories retain aggregate numerical analyses from earlier runs. Machine-local paths and free-text example fields are omitted from the historical analysis extracts. Subsets, development cohorts, and held-out sets should be compared only within the same experiment.

[Original numeric tables for the replication, reward, KL, batch and large-group experiments](EARLIER_TABLES.md)
