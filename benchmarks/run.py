"""Score a state-resolution policy, with raw-text retrieval as a separate diagnostic."""

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from time import perf_counter

from .cases import TRACES, Document, Drop, Trial, materialize


def snapshot(case: Trial) -> list[Document]:
    """All baselines get identical scope filtering, deduplication and tombstones."""
    docs = {}
    dead = set()
    for event in case.events:
        if event.room != "group":
            continue
        if isinstance(event, Drop):
            dead.add(event.id)
            docs.pop(event.id, None)
        elif event.id not in dead and docs.setdefault(event.id, event) != event:
            raise ValueError(f"Conflicting duplicate in {case.name}")
    return [d for d in docs.values() if case.as_of is None or d.at <= case.as_of]


def tokens(text: str) -> list[str]:
    stems = {"lives": "live", "likes": "like", "prefers": "prefer", "works": "work"}
    return [stems.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower())]


def bm25(case: Trial, docs: list[Document]) -> list[Document]:
    """Rank raw room messages with known speaker labels. No claims or gold IDs."""
    if not docs:
        return []
    query = set(tokens(f"{case.subject} {case.query}"))
    bags = []
    frequency = Counter()
    for doc in docs:
        bag = Counter(tokens(f"{doc.speaker} {doc.speaker_name} {doc.text}"))
        bags.append(bag)
        frequency.update(bag.keys())
    n = len(bags)
    avg_len = sum(bag.total() for bag in bags) / n
    k1, b = 1.2, 0.75
    weights = {
        term: math.log1p((n - frequency[term] + 0.5) / (frequency[term] + 0.5))
        for term in sorted(query)
    }
    scores = {}
    for doc, bag in zip(docs, bags):
        norm = k1 * (1 - b + b * bag.total() / avg_len)
        scores[doc.id] = sum(
            weight * (k1 + 1) * bag[t] / (bag[t] + norm) for t, weight in weights.items()
        )
    return sorted(docs, key=lambda d: (scores[d.id], d.at), reverse=True)


def newest(rows: list[Document]) -> list[Document]:
    latest = max(d.at for d in rows)
    return [d for d in rows if d.at == latest]


def decide(rows: list[Document]) -> tuple[str, str | None]:
    if not rows:
        return "unknown", None
    if len({d.value for d in rows}) > 1:
        return "conflict", None
    direct = any(d.speaker == d.subject for d in rows)
    return ("confirmed" if direct else "reported"), rows[0].value


def structured(case: Trial, docs: list[Document], rule: str) -> tuple[str, str | None]:
    rows = [d for d in docs if d.subject == case.subject and d.key == case.key]
    if not rows:
        return "unknown", None
    if rule == "latest":
        return decide(newest(rows))
    direct = [d for d in rows if d.speaker == d.subject]
    if direct or rule == "self_latest":
        return decide(newest(direct or rows))
    if rule != "consensus":
        raise ValueError(rule)
    # Strong, policy-matched reference implemented entirely without the package.
    by_speaker = sorted(rows, key=lambda d: d.speaker)
    last_claims = []
    for _, group in groupby(by_speaker, key=lambda d: d.speaker):
        last_claims.extend(newest(list(group)))
    return decide(last_claims)


def engine(case: Trial) -> tuple[str, str | None]:
    from roomledger import Claim, Ledger, Message

    db = Ledger()
    try:
        for e in case.events:
            if isinstance(e, Drop):
                db.forget_message(e.room, e.id)
            else:
                message = Message(e.id, e.room, e.speaker, e.text, e.at)
                db.record(message, [Claim(e.subject, e.key, e.value, e.text)])
        finding = db.recall("group", case.subject, case.key, as_of=case.as_of)
        return finding.status, finding.value
    finally:
        db.close()


def evaluate(seed: int, variants: int, baseline_only: bool = False) -> dict:
    predicted = defaultdict(Counter)
    by_family = defaultdict(Counter)
    family_sizes = Counter()
    classes = Counter()
    hits = Counter()
    errors = []
    seconds = Counter()
    trial_count = 0
    support_count = 0

    def score(name, case, result):
        bucket = predicted[name]
        if result == case.expected:
            bucket["exact"] += 1
            by_family[case.family][name] += 1
        if result[1] == case.expected[1]:
            bucket["value_match"] += 1
        if result[1] is not None and case.expected[1] is None:
            bucket["false_assertion"] += 1
        if result[1] is not None and case.expected[1] is not None and result[1] != case.expected[1]:
            bucket["wrong_value"] += 1
        if result != case.expected:
            errors.append(
                {
                    "method": name,
                    "case": case.name,
                    "expected": case.expected,
                    "actual": result,
                }
            )

    for trace in TRACES:
        for variant in range(variants):
            case = materialize(trace, seed, variant)
            trial_count += 1
            classes[case.expected[0]] += 1
            family_sizes[case.family] += 1
            start = perf_counter()
            docs = snapshot(case)
            seconds["snapshot"] += perf_counter() - start
            start = perf_counter()
            ranked = bm25(case, docs)
            seconds["bm25"] += perf_counter() - start
            if case.support:
                support_count += 1
                if not set(case.support).issubset(d.id for d in docs):
                    raise ValueError(f"Missing support in {case.name}")
                for k in (1, 3):
                    if set(case.support).intersection(d.id for d in ranked[:k]):
                        hits[f"hit@{k}"] += 1
            for name in ("latest", "self_latest", "consensus", "bm25@3+consensus"):
                start = perf_counter()
                if name == "bm25@3+consensus":
                    result = structured(case, ranked[:3], "consensus")
                else:
                    result = structured(case, docs, name)
                seconds[name] += perf_counter() - start
                score(name, case, result)
            if not baseline_only:
                start = perf_counter()
                result = engine(case)
                seconds["roomledger"] += perf_counter() - start
                score("roomledger", case, result)

    return {
        "seed": seed,
        "variants_per_trace": variants,
        "traces": len(TRACES),
        "trials": trial_count,
        "expected": dict(classes),
        "metrics": predicted,
        "family_sizes": family_sizes,
        "exact_by_family": by_family,
        "raw_retrieval": {"answerable": support_count, **hits},
        "elapsed_ms": {k: round(v * 1000, 3) for k, v in seconds.items()},
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--variants", type=int, default=12)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--json", type=Path, help="Write metrics and each mismatch to a file")
    args = parser.parse_args()
    if args.variants < 1:
        parser.error("--variants must be positive")
    report = evaluate(args.seed, args.variants, args.baseline_only)
    trials = report["trials"]
    print(
        f"{report['traces']} traces x {args.variants} variants = {trials} trials; seed {args.seed}"
    )
    print("Expected:", report["expected"])
    print("Raw retrieval:", report["raw_retrieval"])
    print(f"{'method':20} {'exact':>6} {'value':>6} {'false+':>7} {'wrong':>6}")
    for name, metric in report["metrics"].items():
        print(
            f"{name:20} {metric['exact']:6} {metric['value_match']:6}"
            f" {metric['false_assertion']:7} {metric['wrong_value']:6}"
        )
    print("Elapsed ms (separate stages, not comparable):", report["elapsed_ms"])
    print(f"{'exact by family':20}", *(f"{name:>17}" for name in report["metrics"]))
    for family, total in report["family_sizes"].items():
        counts = report["exact_by_family"][family]
        print(
            f"{family:20}",
            *(f"{counts[name]:13}/{total:<3}" for name in report["metrics"]),
        )
    if args.json:
        args.json.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    failed = [e for e in report["errors"] if e["method"] in ("roomledger", "consensus")]
    for error in failed[:5]:
        print(error)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
