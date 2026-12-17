# RoomLedger

**Evidence-backed memory for group conversations.** A small Python library that keeps track of who said what about whom, what changed, and which statements still support the answer.

Python 3.11+ | SQLite | No runtime dependencies outside the standard library | MIT

Two people disagree about where Blair lives. Blair corrects them and later moves away. What should a bot say?

| Message in the group | Finding for Blair's city | Value |
|---|---|---|
| Alex says "Blair lives in Seattle." | `reported` | Seattle |
| Casey says "Blair lives in Denver." | `conflict` | withheld |
| Blair says "I live in Boston." | `confirmed` | Boston |
| Blair says "I no longer live in Boston." | `withdrawn` | withheld |
| Someone asks in a different room | `unknown` | withheld |

A finding includes the supporting message IDs, speakers, quotes and event times. Here, **confirmed means the subject said it**. The library cannot verify whether a statement is true.

## Try it in a minute

From the repository root, install in a Python virtual environment.

```sh
python -m pip install .
python -m roomledger demo
python -m roomledger replay examples/club.jsonl
```

To try the project without installing anything or contacting a package index, run `python -B tools/check.py` from the checkout. It runs the tests, local benchmarks and demo. The examples use synthetic English dialogue.

## Keep evidence with each answer

```python
from roomledger import Ledger, Message
from roomledger.updates import extract_updates

names = {"a": "Alex", "b": "Blair", "c": "Casey"}
events = [
    Message("m1", "club", "a", "Blair lives in Seattle.", 1),
    Message("m2", "club", "c", "Blair lives in Denver.", 2),
    Message("m3", "club", "b", "I live in Boston.", 3),
    Message("m4", "club", "b", "I no longer live in Boston.", 4),
]

with Ledger() as db:
    db.record_many((m, extract_updates(m, names)) for m in events)
    assert db.recall("club", "b", "city", as_of=2).status == "conflict"

    then = db.recall("club", "b", "city", as_of=3)
    assert then.value == "Boston"
    assert then.evidence[0].message_id == "m3"

    assert db.recall("club", "b", "city").status == "withdrawn"
    assert db.recall("private", "b", "city").status == "unknown"
```

Use `Ledger("chat.sqlite")` to persist across sessions. The built-in English parser covers a limited set of city, occupation and drink preference statements. Applications can supply structured claims for other single-valued fields.

## Stop a late summary from restoring deleted information

A background task may finish after a correction or deletion. Capture the fields that the task reads and publish its result only if the evidence still matches.

```python
from roomledger import Claim, Ledger, Message

with Ledger() as db:
    m = Message("m1", "club", "sam", "Email me first.", 1)
    db.record(m, [Claim("sam", "contact", "email", m.text)])
    snapshot = db.snapshot("club", [("sam", "contact")])
    assert db.publish(snapshot, "bio", "Sam prefers email.")

    db.forget_message("club", "m1")
    assert db.cached("club", "bio") is None
    assert not db.publish(snapshot, "bio", "Sam prefers email.")
    assert not db.record(m, [Claim("sam", "contact", "email", m.text)])
```

SQLite checks the snapshot and writes the summary in one transaction. It also evicts published summaries when a watched field changes. The host must declare all relevant inputs and enforce access control.

## How it works

```mermaid
flowchart LR
    A[Trusted room and speaker IDs] --> B[Message]
    B --> C[English parser or your extractor]
    C --> D[Claims with verbatim evidence]
    D --> E[(SQLite)]
    E --> F[Resolve by subject and event time]
    F --> G[Finding with evidence]
    F --> H[Snapshot]
    H --> I[Checked summary write]
    E -. Changed evidence .-> I
```

- **Conflicts.** Direct statements take precedence. Without one, current reports from different speakers must agree. A suspected update without a reliable value can return `pending`.
- **Retries.** Repeated deliveries do not increase a claim's weight. Reusing an ID with changed inputs raises `MessageConflict`.
- **Forgetting.** Deleting a source removes explicitly linked descendants and blocks replay. An independent older statement can become visible again. Use a withdrawal when an old value should stop applying.

## Evaluation and limits

The English regression suite includes 36 structured histories with 12 variations each and 150 short hand-authored dialogues. The engine matched the reference policy in all 432 structured trials. The update parser returned the expected value or correctly withheld an answer in 146 of 150 dialogues. These small public fixtures exercise known behavior. They do not establish real-world accuracy or a lead over another product.

The host supplies the room, subject and field for every query. Missed updates can leave stale values. SQLite stores evidence in plaintext. The deletion contract covers tracked sources and dependencies within the database. Review the [security policy](SECURITY.md) before using personal data.

[Developer guide](docs/guide.md) | [Extraction](docs/extraction.md) | [Evaluation results](docs/results.md) | [Methodology](docs/benchmark.md) | [Contributing](CONTRIBUTING.md) | [Release checklist](docs/release.md) | [Changelog](CHANGELOG.md) | [MIT license](LICENSE)
