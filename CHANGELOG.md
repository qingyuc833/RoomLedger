# Changelog

## 0.1.0 (unreleased)

First public release candidate.

- Store room-scoped statements with separate speaker and subject IDs, verbatim evidence and event time.
- Distinguish direct accounts, reports, conflicts, pending changes, withdrawals and missing evidence.
- Reject changed retries and delayed writes that would reintroduce erased sources.
- Invalidate tracked summaries on relevant changes and reject stale publication attempts.
- Include an English offline parser, a model callback interface, synthetic benchmarks and a local JSON Lines replay command.

The initial storage format is SQLite schema version 1. Runtime dependencies are limited to the Python standard library.
