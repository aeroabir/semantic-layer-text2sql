# BEAVER results

## BEAVER 2026 leaderboard samples (Setting 0, end-to-end, 4 x 100 questions)

Scorer = port of the official `eval/utils/ex_acc.compare_results` (set equality after str/strip, equal column count/order, both-empty = correct). `ok` = our lenient scorer (column-subset / order-insensitive).

Leaderboard / paper reference (Setting 0): NVIDIA Auto-Ontology + Claude-Opus-5.5 14.1; ReFoRCE + Claude-Opus-5.5 14.0; ReFoRCE (paper, avg over LLMs) 9.5; ReFoRCE + Claude 4.5 Sonnet (paper best) 11.4.

### gpt-4.1 (1 run(s); this section = one run)

| split | raw official | raw ok | prof official | prof ok | kg official | kg ok |
|---|---|---|---|---|---|---|
| dw | 3.0 | 6.0 | 3.0 | 4.0 | 3.0 | 4.0 |
| nova | 15.0 | 17.0 | 14.0 | 16.0 | - | - |
| neutron | 16.0 | 28.0 | 13.0 | 24.0 | - | - |
| dw_real | 5.0 | 6.0 | 10.0 | 10.0 | 6.0 | 8.0 |
| **avg (4 splits)** | 9.8 | - | 10.0 | - | - | - |

Avg excluding the 14 empty-gold dw_real questions: raw 9.1, prof 9.1.

- dw: kg vs prof (official): +3 / -3, McNemar p=1
- dw_real: kg vs prof (official): +1 / -5, McNemar p=0.219
- all splits: prof vs raw (official): +14 / -13, McNemar p=1

Per category (official). kg runs on dw/dw_real only, so it is compared with prof on those same questions:

| category | n (all) | raw | prof | n (dw splits) | prof (dw) | kg (dw) |
|---|---|---|---|---|---|---|
| complex query | 134 | 4.5 | 5.2 | 43 | 0.0 | 2.3 |
| domain-specific complex query | 131 | 9.2 | 6.9 | 48 | 4.2 | 2.1 |
| domain-specific query | 35 | 45.7 | 40.0 | 9 | 11.1 | 11.1 |
| real | 100 | 5.0 | 10.0 | 100 | 10.0 | 6.0 |

Crashes: 0. Mean agent seconds: 112.

### gpt-6-sol (2 run(s); this section = one run)

| split | raw official | raw ok | prof official | prof ok | kg official | kg ok |
|---|---|---|---|---|---|---|
| dw | 2.0 | 3.0 | 7.0 | 10.0 | 3.0 | 6.0 |
| nova | 23.0 | 26.0 | 22.0 | 24.0 | - | - |
| neutron | 22.0 | 28.0 | 22.0 | 29.0 | - | - |
| dw_real | 11.0 | 12.0 | 9.0 | 11.0 | 11.0 | 12.0 |
| **avg (4 splits)** | 14.5 | - | 15.0 | - | - | - |

Avg excluding the 14 empty-gold dw_real questions: raw 13.5, prof 14.0.

- dw: kg vs prof (official): +1 / -5, McNemar p=0.219
- dw_real: kg vs prof (official): +2 / -0, McNemar p=0.5
- all splits: prof vs raw (official): +9 / -7, McNemar p=0.804

Per category (official). kg runs on dw/dw_real only, so it is compared with prof on those same questions:

| category | n (all) | raw | prof | n (dw splits) | prof (dw) | kg (dw) |
|---|---|---|---|---|---|---|
| complex query | 134 | 6.7 | 7.5 | 43 | 2.3 | 0.0 |
| domain-specific complex query | 131 | 13.0 | 13.0 | 48 | 2.1 | 2.1 |
| domain-specific query | 35 | 60.0 | 68.6 | 9 | 55.6 | 22.2 |
| real | 100 | 11.0 | 9.0 | 100 | 9.0 | 11.0 |

Crashes: 0. Mean agent seconds: 91.

### gpt-6-sol (2 run(s); this section = one run)

| split | raw official | raw ok | prof official | prof ok | kg official | kg ok |
|---|---|---|---|---|---|---|
| dw | 3.0 | 5.0 | 2.0 | 6.0 | 5.0 | 7.0 |
| nova | 20.0 | 25.0 | 21.0 | 23.0 | - | - |
| neutron | 20.0 | 26.0 | 20.0 | 26.0 | - | - |
| dw_real | 10.0 | 10.0 | 9.0 | 11.0 | 9.0 | 11.0 |
| **avg (4 splits)** | 13.2 | - | 13.0 | - | - | - |

Avg excluding the 14 empty-gold dw_real questions: raw 12.2, prof 11.9.

- dw: kg vs prof (official): +4 / -1, McNemar p=0.375
- dw_real: kg vs prof (official): +1 / -1, McNemar p=1
- all splits: prof vs raw (official): +6 / -7, McNemar p=1

Per category (official). kg runs on dw/dw_real only, so it is compared with prof on those same questions:

| category | n (all) | raw | prof | n (dw splits) | prof (dw) | kg (dw) |
|---|---|---|---|---|---|---|
| complex query | 134 | 7.5 | 7.5 | 43 | 0.0 | 2.3 |
| domain-specific complex query | 131 | 10.7 | 9.2 | 48 | 0.0 | 0.0 |
| domain-specific query | 35 | 54.3 | 60.0 | 9 | 22.2 | 44.4 |
| real | 100 | 10.0 | 9.0 | 100 | 9.0 | 9.0 |

Crashes: 0. Mean agent seconds: 96.

### Summary: 4-split average, official scorer (mean ± sd over runs)

| model | runs | raw | prof |
|---|---|---|---|
| gpt-4.1 | 1 | 9.8 ± 0.0 | 10.0 ± 0.0 |
| gpt-6-sol | 2 | 13.9 ± 0.9 | 14.0 ± 1.4 |

## Train-mined knowledge graph (BEAVER 2026, Setting 0 + knowledge mined from train only)

No official train split exists; train = dev minus the official 100-question sample of that split (dw_real uses the dw train). Arms on top of prof: **tkJ** = join keys used by train queries; **tkR** = annotated column aliases + values used + domain rules (business phrase => predicate); **tkP** = 3 most similar solved train questions with their SQL (BM25); **tk** = all; **tkS** = all, mined from the *strict* train (items sharing a table set with any test question removed; not possible for nova, where every test table set occurs in train). Official scorer.

Closest-train-question similarity (token Jaccard; share of test questions with max >= 0.8 / median max):

| split | random: >=0.8 | random: median | strict: >=0.8 | strict: median |
|---|---|---|---|---|
| dw | 40% | 0.77 | 5% | 0.61 |
| nova | 11% | 0.60 | 0% | 0.12 |
| neutron | 27% | 0.68 | 0% | 0.43 |
| dw_real | 0% | 0.22 | 0% | 0.22 |

### gpt-6-sol

| split | prof | tkJ | tkR | tkP | tk | tkS |
|---|---|---|---|---|---|---|
| dw | 7.0 | - | - | - | 39.0 | 21.0 |
| nova | 22.0 | - | - | - | 36.0 | - |
| neutron | 22.0 | - | - | - | 45.0 | 32.0 |
| dw_real | 9.0 | - | - | - | 13.0 | 12.0 |
| **avg** | 15.0 | - | - | - | 33.2 | 21.7 |

On the tkS questions only (nova excluded): prof 12.7, tk 32.3, tkS 21.7.

- tk vs prof: +77 / -4, McNemar p=1.45e-18 (n=400)
- tkS vs prof: +31 / -4, McNemar p=3.47e-06 (n=300)

Per category (all splits; tkS excludes nova):

| category | prof | tkJ | tkR | tkP | tk | tkS |
|---|---|---|---|---|---|---|
| complex query | 7.5 | - | - | - | 30.6 | 15.6 |
| domain-specific complex query | 13.0 | - | - | - | 37.4 | 25.9 |
| domain-specific query | 68.6 | - | - | - | 85.7 | 73.9 |
| real | 9.0 | - | - | - | 13.0 | 12.0 |

Crashes: 0.

### gpt-4.1

| split | prof | tkJ | tkR | tkP | tk | tkS |
|---|---|---|---|---|---|---|
| dw | 3.0 | 6.0 | 6.0 | 31.0 | 33.0 | 17.0 |
| nova | 14.0 | 13.0 | 11.0 | 29.0 | 26.0 | - |
| neutron | 13.0 | 14.0 | 15.0 | 38.0 | 43.0 | 21.0 |
| dw_real | 10.0 | 8.0 | 6.0 | 5.0 | 8.0 | 11.0 |
| **avg** | 10.0 | 10.2 | 9.5 | 25.8 | 27.5 | 16.3 |

On the tkS questions only (nova excluded): prof 8.7, tk 28.0, tkS 16.3.

- tkJ vs prof: +16 / -15, McNemar p=1 (n=400)
- tkR vs prof: +14 / -16, McNemar p=0.856 (n=400)
- tkP vs prof: +74 / -11, McNemar p=1.29e-12 (n=400)
- tk vs prof: +78 / -8, McNemar p=1.52e-15 (n=400)
- tkS vs prof: +30 / -7, McNemar p=0.000191 (n=300)

Per category (all splits; tkS excludes nova):

| category | prof | tkJ | tkR | tkP | tk | tkS |
|---|---|---|---|---|---|---|
| complex query | 5.2 | 5.2 | 5.2 | 26.1 | 27.6 | 10.4 |
| domain-specific complex query | 6.9 | 7.6 | 6.1 | 23.7 | 27.5 | 16.0 |
| domain-specific query | 40.0 | 45.7 | 48.6 | 91.4 | 82.9 | 65.2 |
| real | 10.0 | 8.0 | 6.0 | 5.0 | 8.0 | 11.0 |

Crashes: 0.

## BEAVER old public version (May 2025; dw + nw full dev sets)

`ok` = lenient scorer, `strict` = exact multiset. kg (dw only) = MIT data-dictionary descriptions + join keys documented in the release (`dw_join_keys`) -- NOT a Setting-0-clean signal.

### gpt-4.1

| set | raw ok | raw strict | prof ok | prof strict | kg ok | kg strict |
|---|---|---|---|---|---|---|
| dw | 3.3 | 3.3 | 4.1 | 4.1 | 4.1 | 4.1 |
| nw | 5.7 | 1.1 | 14.8 | 2.3 | - | - |

- dw kg vs prof (ok): +3 / -3, McNemar p=1
- matches where the gold result is empty (flagged): 7; crashes: 0

### gpt-6-sol

| set | raw ok | raw strict | prof ok | prof strict | kg ok | kg strict |
|---|---|---|---|---|---|---|
| dw | 7.4 | 7.4 | 5.0 | 4.1 | 4.1 | 4.1 |
| nw | 14.8 | 2.3 | 13.6 | 2.3 | - | - |

- dw kg vs prof (ok): +1 / -2, McNemar p=1
- matches where the gold result is empty (flagged): 7; crashes: 1
