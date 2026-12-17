# Extracting evidence from English messages

The ledger can store structured claims directly. Two optional parsers turn short English messages into candidates. Neither writes to the database. Validate the speaker and the room roster before accepting candidates.

| Function | Input | What it does |
|---|---|---|
| `roomledger.extract.extract` | Message and optional roster | Recognizes fixed English patterns and vocabulary. Skips an ambiguous field. |
| `roomledger.updates.extract_updates` | Message, roster and optional vocabulary | Adds corrections, targeted denials, pending changes and conversational phrasing. Used by the replay CLI. |
| `roomledger.extract.extract_with_model` | Message, caller-supplied callback and optional roster | Parses a JSON response and validates candidate structure, attribution and quoted evidence. |

## Reading changes

```python
from roomledger import Ledger, Message
from roomledger.updates import extract_updates

members = {"sam": "Sam", "jo": "Jo"}
with Ledger() as db:
    for at, (speaker, text) in enumerate(
        [
            ("jo", "Sam lives in Toronto."),
            ("sam", "I used to live in Toronto, but now I live in Chicago."),
            ("sam", "I don't live in Toronto."),
        ],
        start=1,
    ):
        m = Message(str(at), "club", speaker, text, at)
        db.record(m, extract_updates(m, members))
    result = db.recall("club", "sam", "city")
    assert (result.status, result.value) == ("confirmed", "Chicago")
    assert result.evidence[0].message_id == "2"
```

Pass only the members of this room, keyed by trusted user ID. A first-person statement uses the speaker ID. A third-person statement needs a roster name at the beginning of the sentence. The parser checks a name boundary, prefers the longest match and skips case-insensitive ties. Without a roster, named third parties are ignored.

The parsers recognize city, job and drink preference statements. A sentence such as "I live in Paris" can replace the same speaker's old city. "I no longer live in Paris" denies only that literal value. A different city remains valid. For a complete withdrawal, supply a reviewed `Claim` with a value of `None` and the original evidence.

## Domain vocabulary

An unrecognized value can leave the previous state in place. If the parser recognizes a possible change but cannot safely identify the replacement, it can withhold a value with status `pending`. Supply a reviewed vocabulary for domain-specific terms.

```python
from roomledger import Ledger, Message
from roomledger.updates import extract_updates

with Ledger() as db:
    words = {"drink": ["kombucha"]}
    for i, text in enumerate(["I like tea.", "I now like kombucha.", "I don't like tea."]):
        m = Message(str(i), "room", "person", text, i)
        db.record(m, extract_updates(m, vocabulary=words))
    assert db.recall("room", "person", "drink").value == "kombucha"
```

Quotes and forwarded messages are skipped conservatively. The update parser handles common contractions and ignores clauses longer than 512 characters. Use `conversational=False` to disable some informal phrasings. Values preserve their original spelling. Normalize aliases and capitalization consistently before storage if required by your domain.

## Optional model callback

Supply a synchronous `complete(system: str, user: str) -> str`. This example is a local stub and requires no credentials.

```python
from roomledger import Message
from roomledger.extract import extract_with_model


def local_stub(system, user):
    return '{"claims":[{"subject":"b","key":"city","value":"Prague","quote":"Blair settled in Prague"}]}'


msg = Message("m3", "club", "a", "Blair settled in Prague.", 3)
candidates = extract_with_model(msg, local_stub, {"b": "Blair"})
assert candidates[0].value == "Prague"
```

The callback receives the current text, speaker ID and selected member IDs and labels. The library does not send history or manage keys. The caller selects the model, authorizes data transfer and manages timeouts, retries, cost and errors.

The response must be a JSON object with a single `claims` array of up to 32 items, at most 65,536 characters total. Use an empty array to abstain. Provide exactly one candidate per subject and key. Copy the whole sentence without terminal punctuation and use a verbatim value from its predicate. Malformed output or an unsupported claim rejects the batch with `ValueError`. Callback exceptions propagate.

The checks catch some mistakes but cannot prove meaning or intent. Review ambiguous language and model output. Retrying a message should reuse the original accepted claims. Use `mentions` to identify additional people and `derived_from` to track dependent sources. See the [storage contract](guide.md).
