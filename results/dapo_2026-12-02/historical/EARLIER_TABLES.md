# Selected numeric tables from earlier reports

Each table uses the scope and column order of its source report. Consult the [history](README.md) for the selection outcomes and limitations.

## dapo_seed_replication_3h_2026-11-24

Archived report: `REPLICATION_RESULTS_2026-11-24.md`.


| WMT subset | N | R0 chrF++ | Replication chrF++ | Delta95%CI | R0 BLEU | Replication BLEU | Delta95%CI |
|---|---:|---:|---:|---|---:|---:|---|
|overall|198|39.7189|40.0439|[-1.4046259316002019, 2.0733958569717417]|19.7572|20.8334|[-1.963239816058107, 4.388272853941204]|
|all_units_short|55|43.6634|43.4216|[-1.01457222551439, 0.5726679597768686]|21.4619|21.1224|[-1.2026641329000416, 0.5075004110158976]|
|all_units_shortmid|153|40.4196|40.7946|[-0.7050229892702727, 1.4804840575528222]|17.3293|18.3693|[-0.7610348905337768, 2.7205621710306858]|

## dapo_exploration_8h_2026-11-24

Archived report: `DAPO_EXPLORATION_REPORT_2026-11-25.md`.


| Model | Selected step | chrF++ | BLEU |
|---|---:|---:|---:|
| Original SFT R0 | 0 | 39.719 | 19.757 |
| Control: reference-based MetricX | 60 | 39.640 | 20.372 |
| Reference anchor: MetricX + scaled chrF++ | 120 | 40.653 | 20.903 |


| Paired comparison | chrF++ delta |95%CI| BLEU delta |95%CI|
|---|---:|---|---:|---|
| control_vs_R0 | -0.079 | [-1.239, 1.206] | +0.615 | [-1.059, 2.085] |
| ref_anchor_vs_R0 | +0.934 | [-0.689, 2.714] | +1.146 | [-1.532, 4.460] |
| ref_anchor_vs_control | +1.014 | [-0.567, 2.583] | +0.530 | [-1.875, 3.305] |


| Domain | Documents | Comparison | chrF++ delta |95%CI| BLEU delta |95%CI|
|---|---:|---|---:|---|---:|---|
| news | 14 | control_vs_R0 | -0.890 | [-2.269, 0.883] | -0.229 | [-1.442, 1.537] |
| news | 14 | ref_anchor_vs_R0 | -0.288 | [-1.965, 1.614] | -0.136 | [-2.555, 1.360] |
| news | 14 | ref_anchor_vs_control | +0.603 | [-1.078, 2.307] | +0.093 | [-2.487, 1.598] |
| social | 44 | control_vs_R0 | +0.627 | [-1.018, 2.381] | +1.332 | [-1.499, 3.279] |
| social | 44 | ref_anchor_vs_R0 | +1.101 | [-0.578, 2.736] | +1.281 | [-1.296, 3.535] |
| social | 44 | ref_anchor_vs_control | +0.473 | [-1.252, 2.294] | -0.051 | [-1.981, 2.595] |
| software | 7 | control_vs_R0 | +0.270 | [-7.271, 9.615] | -0.107 | [-8.385, 11.120] |
| software | 7 | ref_anchor_vs_R0 | +5.014 | [-8.029, 20.095] | +4.584 | [-12.681, 26.959] |
| software | 7 | ref_anchor_vs_control | +4.743 | [-7.958, 18.456] | +4.691 | [-13.894, 25.182] |
| speech | 133 | control_vs_R0 | -0.747 | [-1.661, -0.131] | -1.325 | [-3.137, -0.101] |
| speech | 133 | ref_anchor_vs_R0 | -0.076 | [-0.754, 0.502] | -1.240 | [-3.100, -0.041] |
| speech | 133 | ref_anchor_vs_control | +0.671 | [-0.323, 1.903] | +0.085 | [-2.338, 2.347] |

## dapo_shortmid_kl_15h_2026-11-25

Archived report: `DAY_RESULTS_2026-11-25.md`.


| Arm | Step | Overall chrF++ | Overall BLEU | General chrF++ | Technical chrF++ | Technical BLEU |
|---|---:|---:|---:|---:|---:|---:|
|R0|0|43.169|21.465|39.590|47.236|26.452|
|control|60|42.744|21.908|39.260|46.677|25.894|
|control|120|42.374|21.512|38.152|47.211|26.516|
|kl|60|43.057|22.422|39.312|47.333|27.487|
|kl|120|42.625|21.681|39.155|46.555|25.815|


| Stratum | N | R0 chrF++ | Selected chrF++ | Delta | R0 BLEU | Selected BLEU | Delta |
|---|---:|---:|---:|---:|---:|---:|---:|
|general_short|120|41.656|41.197|-0.458|20.966|21.842|+0.876|
|general_medium|48|37.335|37.254|-0.082|14.713|15.025|+0.312|
|technical_short|36|47.218|48.009|+0.791|25.600|27.225|+1.625|
|technical_medium|36|47.265|47.066|-0.199|26.394|27.609|+1.215|


| Training-only calibration stratum | Groups | Mean candidate chrF++ | MetricX-top chrF++ | Best-of-G chrF++ |
|---|---:|---:|---:|---:|
|overall|96|53.601|60.204|65.715|
|general_short|24|52.454|61.691|66.377|
|general_medium|24|45.013|50.556|56.902|
|technical_short|24|59.363|66.076|72.696|
|technical_medium|24|57.574|62.493|66.884|

## dapo_source_batch_4h_8h_2026-11-26

Archived report: `DAY_SOURCE_BATCH_RESULTS_2026-11-26.md`.


| Arm | Adam steps | Active token visits | Update seconds | Peak allocated GiB |
|---|---:|---:|---:|---:|
| A | 80 | 79,350 | 1170.0 | 15.25 |
| B | 20 | 79,350 | 1170.8 | 15.25 |
| C | 80 | 79,350 | 1171.9 | 15.25 |


| Checkpoint | Adam steps | BLEU | chrF++ | GS chrF++ | TM chrF++ | Truncated / Repeated |
|---|---:|---:|---:|---:|---:|---:|
| Original SFT R0 | 0 | 20.56 | 42.65 | 41.34 | 48.23 | 0 / 0 |
| KL60 | 0 | 21.12 | 43.02 | 42.18 | 48.68 | 0 / 0 |
| A_epoch_1 | 40 | 21.35 | 43.21 | 42.34 | 48.67 | 0 / 0 |
| A_epoch_2 | 80 | 20.32 | 42.04 | 42.19 | 48.50 | 1 / 1 |
| B_epoch_1 | 10 | 21.21 | 43.27 | 42.34 | 48.74 | 0 / 0 |
| B_epoch_2 | 20 | 21.07 | 43.13 | 42.33 | 48.72 | 0 / 0 |
| C_epoch_1 | 40 | 20.99 | 42.99 | 42.23 | 48.68 | 0 / 0 |
| C_epoch_2 | 80 | 21.01 | 43.02 | 42.24 | 48.72 | 0 / 0 |


| Checkpoint | Adam steps | BLEU | chrF++ | GS chrF++ | TM chrF++ | Truncated / Repeated |
|---|---:|---:|---:|---:|---:|---:|
| KL60 | 0 | 22.42 | 43.06 | 41.20 | 47.07 | 0 / 0 |
| A_epoch_1 | 40 | 21.63 | 42.47 | 41.06 | 46.40 | 0 / 0 |
| A_epoch_2 | 80 | 22.15 | 42.89 | 41.11 | 46.88 | 0 / 0 |
| B_epoch_1 | 10 | 22.07 | 42.54 | 40.95 | 46.11 | 0 / 0 |
| B_epoch_2 | 20 | 21.98 | 42.57 | 41.32 | 46.19 | 0 / 0 |
| C_epoch_1 | 40 | 22.33 | 42.93 | 41.43 | 46.61 | 0 / 0 |
| C_epoch_2 | 80 | 22.15 | 42.75 | 41.24 | 46.62 | 0 / 0 |

## dapo_word_recovery_2026-11-28

Archived report: `DAPO_RECOVERY_REPORT_2026-11-28.md`.


| Point | SGD steps | Generated tokens | Guard BLEU | Guard chrF++ | Historical BLEU | Historical chrF++ |
|---|---:|---:|---:|---:|---:|---:|
| KL60 anchor | — | — | 21.1168 | 43.0173 | 22.4220 | 43.0571 |
| N0_mid | 12 | 24683 | 20.8199 | 42.7021 | 21.8882 | 43.0149 |
| N0_end | 20 | 41016 | 21.1509 | 43.0968 | 21.9414 | 43.1179 |
| N1_mid | 12 | 24691 | 21.2271 | 43.0519 | 22.1041 | 43.0219 |
| N1_end | 20 | 41049 | 21.3446 | 43.1162 | 21.7147 | 42.9320 |
| R1_mid | 12 | 24765 | 21.1093 | 43.1829 | 22.3014 | 43.1321 |
| R1_end | 20 | 41130 | 21.1466 | 43.1445 | 22.1668 | 43.2271 |
| C1_160 | 40 | 82468 | 21.2050 | 43.3402 | 22.0300 | 43.3634 |
| C1_320 | 60 | 123624 | 20.1283 | 42.5111 | 22.0397 | 43.1136 |
| C1_480 | 80 | 164126 | 20.0520 | 42.4840 | 21.7939 | 42.9432 |
| C1_640 | 100 | 206659 | 20.3538 | 42.7135 | 21.7421 | 42.8955 |
| R2_mid | 12 | 24672 | 21.1690 | 43.1905 | 22.3085 | 43.0614 |
| R2_end | 20 | 41041 | 21.3638 | 43.2176 | 21.8977 | 43.0369 |


| Point | Split | Cell | n | BLEU | chrF++ | ΔchrF++ vs KL60 |
|---|---|---|---:|---:|---:|---:|
| N0_mid | guard | general_short | 80 | 21.8353 | 41.9294 | -0.2551 |
| N0_mid | guard | general_medium | 32 | 12.8196 | 35.4866 | +0.0890 |
| N0_mid | guard | technical_short | 24 | 25.2985 | 46.2854 | +0.0331 |
| N0_mid | guard | technical_medium | 24 | 25.4935 | 47.8466 | -0.8318 |
| N0_mid | historical | general_short | 120 | 21.6256 | 41.2471 | +0.0498 |
| N0_mid | historical | general_medium | 48 | 15.2018 | 37.6232 | +0.3697 |
| N0_mid | historical | technical_short | 36 | 25.3072 | 46.8856 | -1.1235 |
| N0_mid | historical | technical_medium | 36 | 26.7632 | 47.0131 | -0.0526 |
| N0_end | guard | general_short | 80 | 22.3893 | 42.5747 | +0.3902 |
| N0_end | guard | general_medium | 32 | 13.5958 | 36.5804 | +1.1829 |
| N0_end | guard | technical_short | 24 | 25.2985 | 46.2854 | +0.0331 |
| N0_end | guard | technical_medium | 24 | 25.2897 | 47.5618 | -1.1166 |
| N0_end | historical | general_short | 120 | 21.9554 | 41.4323 | +0.2350 |
| N0_end | historical | general_medium | 48 | 15.3038 | 37.7470 | +0.4934 |
| N0_end | historical | technical_short | 36 | 25.4616 | 46.9918 | -1.0174 |
| N0_end | historical | technical_medium | 36 | 26.4814 | 47.0129 | -0.0528 |
| N1_mid | guard | general_short | 80 | 22.2002 | 42.1888 | +0.0043 |
| N1_mid | guard | general_medium | 32 | 12.7164 | 35.5285 | +0.1309 |
| N1_mid | guard | technical_short | 24 | 25.1626 | 46.3189 | +0.0665 |
| N1_mid | guard | technical_medium | 24 | 26.5898 | 48.6765 | -0.0019 |
| N1_mid | historical | general_short | 120 | 21.7249 | 41.1708 | -0.0266 |
| N1_mid | historical | general_medium | 48 | 15.2724 | 37.4099 | +0.1563 |
| N1_mid | historical | technical_short | 36 | 25.3550 | 47.0542 | -0.9550 |
| N1_mid | historical | technical_medium | 36 | 27.0892 | 47.1958 | +0.1301 |
| N1_end | guard | general_short | 80 | 22.4036 | 42.5695 | +0.3851 |
| N1_end | guard | general_medium | 32 | 12.8111 | 35.4592 | +0.0616 |
| N1_end | guard | technical_short | 24 | 25.1626 | 46.3189 | +0.0665 |
| N1_end | guard | technical_medium | 24 | 26.6395 | 48.5807 | -0.0977 |
| N1_end | historical | general_short | 120 | 21.8562 | 41.1825 | -0.0148 |
| N1_end | historical | general_medium | 48 | 15.0987 | 37.2933 | +0.0397 |
| N1_end | historical | technical_short | 36 | 25.4370 | 46.9707 | -1.0385 |
| N1_end | historical | technical_medium | 36 | 26.1080 | 47.0180 | -0.0478 |
| R1_mid | guard | general_short | 80 | 22.4947 | 42.7382 | +0.5537 |
| R1_mid | guard | general_medium | 32 | 12.6696 | 35.6552 | +0.2577 |
| R1_mid | guard | technical_short | 24 | 23.2175 | 45.6107 | -0.6416 |
| R1_mid | guard | technical_medium | 24 | 26.6673 | 48.7395 | +0.0612 |
| R1_mid | historical | general_short | 120 | 21.6256 | 41.2072 | +0.0098 |
| R1_mid | historical | general_medium | 48 | 15.7469 | 37.5291 | +0.2755 |
| R1_mid | historical | technical_short | 36 | 25.3550 | 46.9555 | -1.0536 |
| R1_mid | historical | technical_medium | 36 | 27.3446 | 47.4671 | +0.4013 |
| R1_end | guard | general_short | 80 | 22.4709 | 42.8239 | +0.6395 |
| R1_end | guard | general_medium | 32 | 12.8929 | 35.7190 | +0.3215 |
| R1_end | guard | technical_short | 24 | 23.2175 | 45.6107 | -0.6416 |
| R1_end | guard | technical_medium | 24 | 26.5091 | 48.4552 | -0.2231 |
| R1_end | historical | general_short | 120 | 21.9921 | 41.4305 | +0.2332 |
| R1_end | historical | general_medium | 48 | 15.3282 | 37.6519 | +0.3983 |
| R1_end | historical | technical_short | 36 | 25.3905 | 47.2518 | -0.7573 |
| R1_end | historical | technical_medium | 36 | 27.1826 | 47.3549 | +0.2891 |
| C1_160 | guard | general_short | 80 | 22.6156 | 42.7824 | +0.5980 |
| C1_160 | guard | general_medium | 32 | 12.9561 | 36.4549 | +1.0573 |
| C1_160 | guard | technical_short | 24 | 23.0934 | 45.6123 | -0.6401 |
| C1_160 | guard | technical_medium | 24 | 26.6521 | 48.5250 | -0.1534 |
| C1_160 | historical | general_short | 120 | 21.9817 | 41.2678 | +0.0704 |
| C1_160 | historical | general_medium | 48 | 15.5146 | 37.7261 | +0.4726 |
| C1_160 | historical | technical_short | 36 | 25.3305 | 47.3302 | -0.6790 |
| C1_160 | historical | technical_medium | 36 | 26.6262 | 47.7790 | +0.7133 |
| C1_320 | guard | general_short | 80 | 22.4234 | 42.8553 | +0.6708 |
| C1_320 | guard | general_medium | 32 | 13.2371 | 36.8737 | +1.4762 |
| C1_320 | guard | technical_short | 24 | 15.5936 | 39.2751 | -6.9772 |
| C1_320 | guard | technical_medium | 24 | 26.3527 | 48.2326 | -0.4458 |
| C1_320 | historical | general_short | 120 | 21.6342 | 41.0996 | -0.0977 |
| C1_320 | historical | general_medium | 48 | 15.4594 | 38.1847 | +0.9312 |
| C1_320 | historical | technical_short | 36 | 25.2699 | 46.9190 | -1.0902 |
| C1_320 | historical | technical_medium | 36 | 27.1218 | 46.9926 | -0.0731 |
| C1_480 | guard | general_short | 80 | 22.2816 | 42.5768 | +0.3924 |
| C1_480 | guard | general_medium | 32 | 13.4927 | 36.9579 | +1.5604 |
| C1_480 | guard | technical_short | 24 | 15.1958 | 38.8052 | -7.4471 |
| C1_480 | guard | technical_medium | 24 | 26.0704 | 48.5378 | -0.1406 |
| C1_480 | historical | general_short | 120 | 21.4725 | 40.9901 | -0.2072 |
| C1_480 | historical | general_medium | 48 | 14.9115 | 37.6493 | +0.3958 |
| C1_480 | historical | technical_short | 36 | 25.1629 | 46.6641 | -1.3451 |
| C1_480 | historical | technical_medium | 36 | 27.0840 | 47.1067 | +0.0410 |
| C1_640 | guard | general_short | 80 | 22.3480 | 42.5196 | +0.3352 |
| C1_640 | guard | general_medium | 32 | 14.1991 | 37.3669 | +1.9693 |
| C1_640 | guard | technical_short | 24 | 15.6692 | 39.1506 | -7.1017 |
| C1_640 | guard | technical_medium | 24 | 26.1185 | 48.8249 | +0.1465 |
| C1_640 | historical | general_short | 120 | 21.4684 | 41.0516 | -0.1457 |
| C1_640 | historical | general_medium | 48 | 15.2294 | 37.8026 | +0.5491 |
| C1_640 | historical | technical_short | 36 | 25.2467 | 46.7833 | -1.2258 |
| C1_640 | historical | technical_medium | 36 | 26.5300 | 46.7325 | -0.3333 |
| R2_mid | guard | general_short | 80 | 22.6068 | 42.9384 | +0.7540 |
| R2_mid | guard | general_medium | 32 | 12.7764 | 35.6580 | +0.2605 |
| R2_mid | guard | technical_short | 24 | 23.0934 | 45.5438 | -0.7085 |
| R2_mid | guard | technical_medium | 24 | 26.6176 | 48.5822 | -0.0962 |
| R2_mid | historical | general_short | 120 | 21.7418 | 41.2655 | +0.0681 |
| R2_mid | historical | general_medium | 48 | 15.5524 | 37.4708 | +0.2172 |
| R2_mid | historical | technical_short | 36 | 25.3550 | 46.9555 | -1.0536 |
| R2_mid | historical | technical_medium | 36 | 27.2562 | 47.2436 | +0.1779 |
| R2_end | guard | general_short | 80 | 22.6211 | 43.0065 | +0.8220 |
| R2_end | guard | general_medium | 32 | 12.8093 | 35.6110 | +0.2135 |
| R2_end | guard | technical_short | 24 | 25.0282 | 46.2683 | +0.0159 |
| R2_end | guard | technical_medium | 24 | 26.5091 | 48.3570 | -0.3213 |
| R2_end | historical | general_short | 120 | 21.8229 | 41.3374 | +0.1401 |
| R2_end | historical | general_medium | 48 | 15.0029 | 37.6000 | +0.3465 |
| R2_end | historical | technical_short | 36 | 25.4370 | 47.0050 | -1.0042 |
| R2_end | historical | technical_medium | 36 | 26.7151 | 46.9869 | -0.0789 |


| Point | Single-row counterfactual change in cell chrF++ (not an actual model gain) |
|---|---:|
| C1_160 | +0.9956 |
| C1_320 | +0.9951 |
| C1_480 | +0.9950 |
| C1_640 | +0.9961 |
| N0_end | +0.9975 |
| N0_mid | +0.9965 |
| N1_end | +0.9965 |
| N1_mid | +0.9971 |
| R1_end | +0.9976 |
| R1_mid | +0.9977 |
| R2_end | +0.9966 |
| R2_mid | +0.9977 |

## dapo_largegroup_night_resume_2026-11-28

Archived report: `LATEST_RESULTS_AND_MODEL_USE_2026-11-28.md`.


| Evaluation | R0 BLEU | Candidate BLEU | R0 chrF++ | Candidate chrF++ |
|---|---:|---:|---:|---:|
| Fresh final240 | 17.8292 | 19.7883 | 41.1479 | 42.0497 |
| WMT26 primary153original documents | 17.3293 | 18.1713 | 40.4196 | 41.1853 |
