import json
import subprocess
import sys
import unittest
from pathlib import Path


class CliTest(unittest.TestCase):
    def test_demo(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "roomledger", "demo"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("conflict", proc.stdout)
        self.assertIn("Replayed write accepted: False", proc.stdout)

    def test_replay(self):
        fixture = Path(__file__).resolve().parents[1] / "examples" / "club.jsonl"
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "roomledger", "replay", str(fixture)],
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(rows[1]["value"], "Seattle")
        self.assertEqual(rows[3]["context"][0]["value"], "Boston")
        self.assertEqual(rows[4]["status"], "unknown")
        self.assertEqual(rows[-2]["recorded"], False)
        self.assertEqual(rows[-1]["status"], "unknown")

    def test_malformed_stops_before_next_operation(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "roomledger", "replay"],
            check=False,
            input='{"op":"oops","text":"sensitive"}\n{"op":"forget_person"}\n',
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("line 1", proc.stderr)
        self.assertNotIn("sensitive", proc.stderr)
        self.assertEqual(proc.stdout, "")
