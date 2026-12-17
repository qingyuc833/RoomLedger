"""Offline text-to-state test with known room, roster and query subject/key."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from roomledger import Ledger, Message
from roomledger.extract import extract

from .cases import TRACES, Drop, Trial, materialize

# Independent, pre-labeled exceptions to the full-information key. In name-collision
# variants the only surviving evidence on these traces is third-party speech
# identifying one of two people by an ambiguous display name. Never guess its ID.
AMBIGUOUS_ONLY = {
    "one-report",
    "two-reporters",
    "private-self-group-hearsay",
    "reporter-correction",
    "reports-disagree",
    "reports-in-reverse",
    "new-dissent",
    "reporter-recants",
    "reporter-tie",
    "independent-report",
    "remove-conflict",
    "deleted-self-with-report",
}


def ingest(case: Trial, extractor=extract) -> tuple[str, str | None]:
    with Ledger() as db:
        for event in case.events:
            if isinstance(event, Drop):
                db.forget_message(event.room, event.id)
            else:
                # Deliberately keep subject, key, value and support out of ingestion.
                msg = Message(event.id, event.room, event.speaker, event.text, event.at)
                db.record(msg, extractor(msg, case.rosters[msg.room]))
        result = db.recall("group", case.subject, case.key, as_of=case.as_of)
        return result.status, result.value


def evaluate(seed: int, variants: int, extractor=extract) -> dict:
    counts = {}
    errors = []
    start = perf_counter()
    for trace in TRACES:
        for i in range(variants):
            case = materialize(trace, seed, i)
            actual = ingest(case, extractor)
            roster = case.rosters["group"]
            ambiguous = list(roster.values()).count(roster[case.subject]) > 1
            group = "namesake" if ambiguous else "unique"
            hidden = ambiguous and trace.name in AMBIGUOUS_ONLY
            visible_key = ("unknown", None) if hidden else case.expected
            for target, gold in (("full", case.expected), ("observable", visible_key)):
                for split in ("all", group):
                    row = counts.setdefault(f"{target}/{split}", Counter())
                    row["n"] += 1
                    row["exact"] += actual == gold
                    row["false_assertion"] += actual[1] is not None and gold[1] is None
                    row["wrong_value"] += (
                        actual[1] is not None and gold[1] is not None and actual[1] != gold[1]
                    )
                    row["miss"] += actual[1] is None and gold[1] is not None
                    row["status_only"] += actual[1] == gold[1] and actual[0] != gold[0]
            if actual != case.expected or actual != visible_key:
                errors.append(
                    {
                        "case": case.name,
                        "actual": actual,
                        "full": case.expected,
                        "observable": visible_key,
                        "ambiguous_only": hidden,
                    }
                )
    return {
        "seed": seed,
        "variants_per_trace": variants,
        "metrics": counts,
        "errors": errors,
        "elapsed_ms": round((perf_counter() - start) * 1000, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--variants", type=int, default=12)
    parser.add_argument("--json", type=Path, help="Write scores and each mismatch to a file")
    args = parser.parse_args()
    if args.variants < 1:
        parser.error("--variants must be positive")
    result = evaluate(args.seed, args.variants)
    print(f"Text ingestion, seed {args.seed}, {args.variants} variants, {result['elapsed_ms']} ms")
    columns = ("n", "exact", "false_assertion", "wrong_value", "miss", "status_only")
    print(f"{'gold/split':21}", *(f"{k:>15}" for k in columns))
    for name, row in result["metrics"].items():
        if sum(row[k] for k in columns[1:]) != row["n"]:
            raise AssertionError(f"unclassified result in {name}")
        print(f"{name:21}", *(f"{row[k]:15}" for k in columns))
    if args.json:
        args.json.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
