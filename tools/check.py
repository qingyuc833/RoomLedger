"""Run from the checkout with Python 3.11+. No installation or network needed."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = dict(os.environ, PYTHONPATH=str(root / "src"), PYTHONIOENCODING="utf-8")
for args in (
    ("unittest", "discover", "-s", "tests", "-q"),
    ("benchmarks.run",),
    ("benchmarks.compare",),
    ("benchmarks.perf",),
    ("roomledger", "demo"),
):
    subprocess.run([sys.executable, "-B", "-m", *args], cwd=root, env=env, check=True)

subprocess.run([sys.executable, "-B", "tools/verify.py"], cwd=root, env=env, check=True)
