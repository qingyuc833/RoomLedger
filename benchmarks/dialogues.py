"""One independent English dialogue per current-value query."""

import hashlib
import json
from typing import NamedTuple

from roomledger import Ledger, Message


class Case(NamedTuple):
    group: str
    subject: str
    key: str
    gold: str | None
    turns: tuple[tuple[str, str], ...]


def case(group, subject, key, gold, *turns):
    return Case(group, subject, key, gold, turns)


def score(label, names, cases, extractor):
    """Give the extractor only the speaker, roster and message. Score exact values."""
    digest = hashlib.sha256(
        json.dumps([names, cases], sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    totals = {"correct": 0, "abstained": 0, "missed": 0, "wrong_assertion": 0}
    errors = []
    groups = {}
    for number, item in enumerate(cases, 1):
        with Ledger() as db:
            for at, (speaker, text) in enumerate(item.turns, 1):
                msg = Message(str(at), "club", speaker, text, at)
                db.record(msg, extractor(msg, dict(names)))
            result = db.recall("club", item.subject, item.key)
        if result.value is None:
            outcome = "abstained" if item.gold is None else "missed"
        else:
            outcome = "correct" if result.value == item.gold else "wrong_assertion"
        totals[outcome] += 1
        groups.setdefault(item.group, dict.fromkeys(totals, 0))[outcome] += 1
        if outcome in ("missed", "wrong_assertion"):
            errors.append(
                dict(
                    case=number,
                    **item._asdict(),
                    actual=result.value,
                    status=result.status,
                    outcome=outcome,
                )
            )
    return {
        "version": f"{label}-en-v1",
        "corpus_sha256": digest,
        "cases": len(cases),
        "should_abstain": sum(c.gold is None for c in cases),
        "totals": totals,
        "groups": groups,
        "errors": errors,
    }
