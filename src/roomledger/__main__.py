"""Run a demo or replay a trusted JSON-lines stream. No external services."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from dataclasses import asdict

from .ledger import Ledger
from .models import Claim, Message
from .updates import extract_updates


def run(db: Ledger, event: dict) -> dict:
    """Dispatch a single locally authorized event. Never expose this directly to a model."""
    data = dict(event)
    op = data.pop("op")
    if op == "record":
        names = data.pop("names", {})
        entries = data.pop("claims", None)
        dependencies = data.pop("derived_from", [])
        mentions = data.pop("mentions", [])
        message = Message(**data)
        claims = (
            extract_updates(message, names)
            if entries is None
            else [Claim(**entry) for entry in entries]
        )
        added = db.record(message, claims, mentions=mentions, derived_from=dependencies)
        return {"recorded": added, "claims_added": len(claims) if added else 0}
    if op == "recall":
        return asdict(db.recall(**data))
    if op == "forget_message":
        return {"sources_deleted": db.forget_message(**data)}
    if op == "forget_person":
        return {"sources_deleted": db.forget_person(**data)}
    if op == "context":
        chars = data.pop("max_chars", 4096)
        return {"context": json.loads(db.snapshot(**data).to_json(max_chars=chars))}
    raise ValueError("unknown operation")


def demo() -> None:
    names = {"a": "Alice", "b": "Bob", "c": "Carol"}
    rows = [
        ("a", "Bob lives in London."),
        ("c", "Bob lives in Tokyo."),
        ("b", "I live in Paris."),
        ("b", "I now live in Berlin."),
        ("b", "I no longer live in Berlin."),
    ]
    with Ledger() as db:
        for at, (speaker, text) in enumerate(rows, 1):
            msg = Message(f"msg-{at}", "club", speaker, text, at)
            db.record(msg, extract_updates(msg, names))
            finding = db.recall("club", "b", "city")
            refs = ", ".join(e.message_id for e in finding.evidence)
            print(f"{at}. {names[speaker]}: {text}")
            print(f"   {finding.status}  {finding.value or '-'}  [{refs}]")
            if at == 3:
                snapshot = db.snapshot("club", [("b", "city")])
                db.publish(snapshot, "bio", "Bob lives in Paris.")
            if at == 4:
                print("   Outdated summary removed:", db.cached("club", "bio") is None)
        print("In a separate chat:", db.recall("dm", "b", "city").status)
        print("Erased sources:", db.forget_person("club", "b"))
        print("Replayed write accepted:", db.record(msg, extract_updates(msg, names)))


def main() -> int:
    parser = argparse.ArgumentParser(prog="roomledger", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the built-in synthetic example")
    replay = sub.add_parser("replay", help="process trusted UTF-8 JSON lines in order")
    replay.add_argument("file", nargs="?", help="default: standard input")
    replay.add_argument("--db", default=":memory:", help="optional local SQLite database")
    args = parser.parse_args()
    if args.cmd == "demo":
        demo()
        return 0
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not args.file and hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8-sig")
    with (
        Ledger(args.db) as db,
        open(args.file, encoding="utf-8-sig") if args.file else nullcontext(sys.stdin) as stream,
    ):
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise TypeError("expected an object")
                print(json.dumps(run(db, event), ensure_ascii=False))
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                print(
                    f"line {number}: rejected ({type(exc).__name__})",
                    file=sys.stderr,
                )
                return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
