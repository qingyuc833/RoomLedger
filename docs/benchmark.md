# English regression methodology

The suite evaluates three different tasks. A pass on a stored fact and a pass on a text parser answer different questions. All conversations are synthetic. The corpus is public and has been used during development.

## Reproduction

From an installed checkout, run these commands with Python 3.11 or later.

```sh
python -B -m benchmarks.run --seed 1729 --variants 12 --json structured.json
python -B -m benchmarks.compare --json extraction.json
python -B -m benchmarks.perf
```

Without installing the package, first set `$env:PYTHONPATH = "src"` in PowerShell or `export PYTHONPATH=src` in a POSIX shell. The JSON outputs include individual mismatches. The scripts overwrite the specified output files. For a single offline check without report files run `python -B tools/check.py`.

## 1. State resolution

[The trace definitions](../benchmarks/cases.py) specify 36 event histories and expected findings before the engine runs. Each history has 12 variations across two English phrasings, three fields and two roster conditions. The generator varies speaker IDs, names and values, inserts eight distractors, and deliberately reuses some message IDs across rooms. These 432 trials share 36 distinct event patterns.

The query gives the target room, subject ID, field and optional inclusive event-time cutoff. The engine receives correctly attributed claims. Every baseline gets equivalent room scoping, retry suppression, deletion barriers and time filtering. The expected classes are 192 confirmed, 96 reported, 84 unknown and 60 conflicts.

[The runner](../benchmarks/run.py) compares the following strategies.

- **Latest** chooses the newest event across speakers. Equal-time contradictions withhold a value.
- **Self first** prefers the subject's statements, otherwise taking the latest report.
- **Consensus** keeps the latest account per speaker and requires reports to agree when direct evidence is absent. This reference uses Python lists and grouping without importing the ledger.
- **BM25 top three plus consensus** ranks the surviving raw text, takes the first three records and gives their correct structured annotations to the same consensus rule. Only this variant gets a truncated candidate set.
- **RoomLedger** handles the entire sequence through its public record, erase and recall APIs.

Exact matches require both status and value. A false assertion gives a value where none was expected. A wrong value gives an incorrect answer to an answerable query. The runner exits unsuccessfully if RoomLedger or the policy-matched reference misses a case.

The separate raw-text retrieval check uses lowercase English words, digits and simple inflection rules, BM25 with k1 of 1.2 and b of 0.75, and recency for tie-breaking. The query includes the subject ID, display name and question. Documents include the speaker's ID and name. Hit rate measures whether at least one acceptable source appears in the first one or three results. It does not measure conflict resolution.

## 2. Text ingestion with a roster

[The ingestion test](../benchmarks/ingestion.py) feeds each extractor the original English text, message metadata and current room roster. It withholds the underlying claim, target field and gold evidence until scoring.

The **full** key uses the generator's identities, even for ambiguous display names. The **observable** key changes 72 cases across 12 patterns to require `unknown` because the only available report names two indistinguishable people. The other 360 labels are unchanged. Both keys score status and literal value. A miss omits an expected value. A status-only error returns the right value with the wrong status.

## 3. Hand-authored dialogues

The [challenge](../benchmarks/challenge.py), [holdout](../benchmarks/holdout.py) and [unseen](../benchmarks/unseen.py) modules contain 54, 48 and 48 examples. The filenames identify fixture groups only. All groups are visible regression cases. None is a blind evaluation.

Each dialogue starts with an empty ledger. The [scorer](../benchmarks/dialogues.py) compares the current value literally. Withholding a value scores as correct only when the expected value is absent. The reason for withholding is not graded in this task. Reports include a digest of each roster and its cases.

## Performance probe

[The probe](../benchmarks/perf.py) imports one field's 10,000 versions into a temporary SQLite file in batches of 250. It warms the index with 50 reads, times 1,000 event-time lookups and verifies every value. It excludes model calls and extraction. It does not measure heavy contention, cold starts, full histories or long chains of denials.

See [the results](results.md) for counts, limitations and known failures.
