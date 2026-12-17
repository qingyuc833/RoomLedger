"""Offline latency probe with an isolated local database and warm cache."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from roomledger import Claim, Ledger, Message


def probe(db, count):
    def entry(i):
        msg = Message(str(i), "bench", "alice", f"stage {i}", i)
        return msg, [Claim("alice", "stage", str(i), msg.text)]

    start = perf_counter_ns()
    for idx in range(0, count, 250):
        n = db.record_many(entry(i) for i in range(idx, min(idx + 250, count)))
        if n != min(250, count - idx):
            raise AssertionError(n)
    elapsed = (perf_counter_ns() - start) / 1e9
    latencies = []
    for i in range(1050):
        cutoff = (i * 7919) % count
        t = perf_counter_ns()
        result = db.recall("bench", "alice", "stage", as_of=cutoff)
        us = (perf_counter_ns() - t) / 1e3
        if result.value != str(cutoff):
            raise AssertionError(result)
        if i >= 50:
            latencies.append(us)
    return {
        "rows": count,
        "batch": 250,
        "write_ms": round(elapsed * 1000, 2),
        "queries": len(latencies),
        "p50_us": median(latencies),
        "p95_us": sorted(latencies)[949],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=10000)
    args = parser.parse_args()
    if args.count <= 0:
        parser.error("count must be positive")
    with TemporaryDirectory() as folder, Ledger(Path(folder) / "temp.sqlite") as db:
        print(json.dumps(probe(db, args.count), indent=2))


if __name__ == "__main__":
    main()
