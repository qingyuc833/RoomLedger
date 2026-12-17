"""Compare identical text inputs and print raw counts. No model calls."""

import argparse
import json
from pathlib import Path

from roomledger.extract import extract
from roomledger.updates import extract_updates

from . import challenge, holdout, ingestion, unseen


def before_conversational(message, names):
    return extract_updates(message, names, conversational=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="save results and synthetic mismatches")
    args = parser.parse_args()
    report = {}
    for extractor in (extract, before_conversational, extract_updates):
        name = extractor.__name__
        print(name)
        scores = report[name] = {}
        data = scores["templates"] = ingestion.evaluate(1729, 12, extractor)
        for group in ("full/all", "observable/all"):
            metric = data["metrics"][group]
            print("  ", group, f"{metric['exact']}/{metric['n']}", dict(metric))
        for suite in (challenge, holdout, unseen):
            label = suite.__name__.split(".")[-1]
            rows = scores[label] = suite.evaluate(extractor)
            totals = rows["totals"]
            total = totals["correct"] + totals["abstained"]
            print("  ", label, f"{total}/{rows['cases']}", totals)
    if args.json:
        args.json.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
