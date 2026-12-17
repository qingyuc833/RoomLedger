# RoomLedger developer guide

Python 3.11+ with SQLite. No runtime dependencies, HTTP client or mandatory model. The integration point is a sequence of attributed, single-valued claims. The English parsers are replaceable.

## Try it locally

From the checkout, run `python -m pip install .` and then `python -m roomledger demo`. If you have a wheel in dist/, install it offline with `python -m pip install --no-index --no-deps dist/roomledger-0.1.0-py3-none-any.whl`. A source-only demo works with `PYTHONPATH=src python -B -m roomledger demo` on Linux and macOS. On Windows set `$env:PYTHONPATH = "src"` first.

```python
from roomledger import Claim, Ledger, Message

with Ledger() as ledger:
    source = Message("m1", "design", "lee", "Sam prefers email", 10)
    claim = Claim("sam", "contact", "email", "Sam prefers email")
    assert ledger.record(source, [claim])
    assert not ledger.record(source, [claim])
    assert ledger.recall("design", "sam", "contact").status == "reported"

    reply = Message("m2", "design", "sam", "Please text me", 12, reply_to="m1")
    ledger.record(reply, [Claim("sam", "contact", "SMS", reply.text)])
    current = ledger.recall("design", "sam", "contact")
    assert current.value == "SMS" and current.evidence[0].message_id == "m2"
    assert ledger.recall("design", "sam", "contact", as_of=11).value == "email"
    ledger.forget_person("design", "lee")
    assert ledger.recall("design", "sam", "contact").value == "SMS"
```

## Storage contract

1. Supply authenticated speaker IDs, a room ID unique across tenants, immutable message IDs within each room and nonnegative integer event times in one agreed unit. IDs and keys are case sensitive, nonblank, at most 256 characters, without outside whitespace. Keep time precision sufficient to distinguish ordered edits. `as_of` includes the given timestamp. The API exposes surviving evidence as of event time, including late arrivals. It does not recreate what the system knew on a past wall-clock date.
2. `record(message, claims, mentions=(), derived_from=())` requires a nonempty verbatim quote in that message per claim. The host validates semantic meaning, participants and authority. Map normalized business values yourself. A quoted span can support a canonical value like SMS in the example. One message may contain multiple subjects and fields, with at most one distinct claim per subject and field.
3. A retry with identical content, claims and declared links returns False. Changed content or annotations using an existing ID raise `MessageConflict`. A blocked ID also returns False. A new fact or correction needs a new source ID. Store approved extraction results for deterministic retries. Avoid logging private message contents or IDs.
4. `record_many([(message, claims), ...])` imports independent sources in a single transaction, returning the number added. Use bounded batches. Any conflict rolls back the batch, including summary eviction. Use `record` when explicit dependency or mention links are needed. Use one Ledger instance per thread. Multiple instances may share a file. SQLite serializes writers and waits up to ten seconds on a busy database.
5. `history(room, subject, key)` includes older and disputed claims. `recall` returns one Finding. `profile` returns all fields for one subject. All three take an optional `as_of`. Read `finding.evidence` for supporting statements and `history` for competing accounts. The indexed lookup for a recent direct statement skips earlier history. Conflicts, denials and reports may need a full field history.

## Policy

A direct statement takes precedence over all hearsay, even newer reports. For each speaker only the latest non-denial timestamp participates. Simultaneous different values conflict. In the absence of a direct statement, current reports from different people must agree. This is an explicit application policy for personal attributes. It can preserve outdated self-reports. It is unsuitable for authoritative team schedules or facts with multiple simultaneous values without adaptation.

| Input | Effect |
|---|---|
| `Claim(subject, key, value, quote)` | Assert or replace this speaker's account. |
| `Claim(subject, key, None, quote)` | Withdraw the entire account. A direct withdrawal blocks fallback to hearsay. |
| `Claim(subject, key, value, quote, "deny")` | The subject rejects this exact value only. A later direct assertion can restore it. Equal-time opposite statements conflict. |
| `Claim(subject, key, None, quote, "pending")` | A change needs review. Withhold the result until superseded. |

## Serving an assistant

Call `snapshot(room, [(subject, key), ...])` to read 1 to 128 distinct fields in one transaction. `snapshot.to_json(max_chars=4096)` skips unknown fields and entries too long to fit, keeps whole JSON records and excludes quotes. Set `include_reports=True` to include reported values. The limit counts Python characters. A host using token limits needs its own tokenizer. Treat all returned text as untrusted data.

For a cached model-written summary, keep the Snapshot while generating text outside the transaction. Call `publish(snapshot, label, body)` to compare live results, including active evidence, in the write transaction. A False result means discard the generated text. Mark every input field, including missing fields. The label is a room-local key. Reuse only with the same audience. Call `cached(room, label)` to read. Inserting or erasing a claim on a watched field evicts the entire summary transactionally. Content unrelated to the declared snapshot is outside the contract. A model must have no direct capability to publish, erase or change access scope.

## Erasure and trust boundary

- `forget_message(room, message_id)` reserves the ID even before first receipt. It physically removes the source rows in the live database and follows explicit `derived_from` edges transitively. Each hard dependency must already exist in the same room with an equal or earlier timestamp. A late child of an erased parent is blocked. An independent reply can survive its question. `reply_to` only contributes to the fingerprint. Declare a hard dependency for copied or inferred content.
- `forget_person(room, person)` blocks future use of that exact ID in the room. It removes entire sources linking the person as speaker, subject or explicit mention and their descendants. This may remove other facts stored in the same source. The return value counts erased source messages. Surviving older claims can become current again. Use a withdrawal to mark a state invalid rather than erasing a correction.
- The ledger stores evidence excerpts, values, IDs, timestamps, linkage and fingerprints. It keeps the room and a scoped hash of each blocked ID to prevent replay. Predictable identifiers can be guessed. Use opaque IDs. SQLite is local and unencrypted. No guarantees cover backups, disk recovery, caller-held snapshots, prior exports, remote services, unidentified mentions, copied text without declared links or a second database.
- `roomledger replay [file] [--db PATH]` is a trusted local diagnostic. UTF-8 JSON lines follow [the example](../examples/club.jsonl). Each line commits separately. For a record, omit `claims` to use the update grammar, or pass an explicit list of Claim objects encoded as dictionaries. It prints evidence to stdout. Never expose this command to untrusted users.
