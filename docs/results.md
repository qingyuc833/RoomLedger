# RoomLedger 0.1.0 evaluation

English-only regression suite, run locally on Windows x64. These results measure the library under a defined policy. They do not compare it to deployed assistants, other memory libraries or an external leaderboard.

## Structured inputs

With correct attribution, the ledger and a small Python reference both matched every expected state. The advantage over a simpler self-first strategy came from three disagreement patterns with 12 variations each.

| Method | Status and value / 432 | Value only | False assertions | Wrong values |
|---|---:|---:|---:|---:|
| Latest | 324 | 336 | 48 | 36 |
| Self first | 396 | 396 | 36 | 0 |
| Consensus reference | 432 | 432 | 0 | 0 |
| BM25 top three plus annotated consensus | 399 | 401 | 16 | 2 |
| RoomLedger | 432 | 432 | 0 | 0 |

The BM25 variant sees three candidates. Others see all eligible records. For 288 answerable questions the raw retrieval stage found an acceptable source at rank one in 167 cases and in the top three in 273 cases. A retrieved source alone does not resolve disagreement.

## English message ingestion

The two scoring keys differ on 72 cases where a shared display name gives no reliable way to identify the intended person. We report both. The full key retains the hidden identity. The observable key requires the system to withhold an answer in those cases.

| Parser and key | Exact / 432 | False assertions | Wrong values | Misses | Status only |
|---|---:|---:|---:|---:|---:|
| Fixed grammar, full | 283 | 4 | 11 | 104 | 30 |
| Fixed grammar, observable | 355 | 4 | 11 | 56 | 6 |
| Update parser, full | 354 | 0 | 0 | 53 | 25 |
| Update parser, observable | 426 | 0 | 0 | 5 | 1 |

The six remaining observable errors all involve an unfamiliar occupation. In these cases the update parser returns `pending` because it cannot classify "pilot" with enough confidence. The query already supplies the subject and key.

## Hand-authored English dialogues

The table counts correct values plus correct abstentions. During development we reviewed errors and revised the parser. Treat every number below as a regression result.

| Parser | Challenge / 54 | Holdout / 48 | Unseen / 48 | Total / 150 |
|---|---:|---:|---:|---:|
| Fixed grammar | 29 | 36 | 28 | 93 |
| Updates without conversational phrasing | 51 | 48 | 41 | 140 |
| Updates with conversational phrasing | 51 | 48 | 47 | 146 |

The final parser returned 90 correct values and correctly withheld a value 56 times. It missed three occupations and made one stale assertion. In the latter example, "I like tea" followed by "I now like kombucha" still produces tea because the second sentence does not identify the new term as a beverage. An application vocabulary can resolve this case. [Extraction examples](extraction.md)

## Engineering checks

The tests cover reordered messages, repeated deliveries, concurrent use of separate SQLite connections, atomic batch failures, deletions with shared descendants, snapshot invalidation and late summary publication. A seeded state-machine test compares 4,050 historical queries to a separate oracle over 450 operations.

A local CPython 3.14.5 run imported 10,000 versions in 367 ms. Warm direct lookups took about 28 microseconds at the median and 41 microseconds at the 95th percentile. The figures describe a single machine and a narrow indexed lookup. See [methodology and reproduction commands](benchmark.md).

No hosted model was used. Model validation tests use local callbacks. Further evaluation needs independently collected or generated examples kept separate from development, plus an agreed access policy, workload and answer model.
