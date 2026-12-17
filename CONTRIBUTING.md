# Contributing

RoomLedger accepts small changes with reproducible examples. Write public material, including fixtures and sample dialogue, in English. Use invented people and messages. Keep real transcripts, credentials, database files and service logs out of issues and pull requests.

## Development

Use CPython 3.11 or later with SQLite. From a checkout, run the suite directly without installing packages.

```sh
python -B tools/check.py
```

For a focused test after installing with `python -m pip install -e .`, use `python -B -m unittest discover -s tests -p test_changes.py -v`. The core and test suite use the standard library.

## Changes to memory policy

- Include the smallest dialogue that demonstrates the problem and its expected finding, including the source IDs.
- Cover late arrival, exact retries and deletion if a change affects storage. For identity changes, add a second room and a namesake.
- For extraction changes, add both a statement that should be accepted and a similar one that should be skipped.
- Keep regression data public and synthetic. Explain a changed label independently of the parser output. Record changes in counts and important mistakes in [results](docs/results.md).
- Check that the example still works using an installed wheel. Document incompatible changes to serialized data or the database schema before proposing them.

Read the [security policy](SECURITY.md) before reporting privacy concerns.
