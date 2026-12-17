"""Verify local documentation, English fixtures, and optional distribution files."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tarfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/]+Users[\\/]|/(?:home|Users)/[^/\s]+/|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"
    r"|(?:ghp_|github_pat_|sk-)[a-zA-Z0-9_-]{24,})"
)
CJK = re.compile(
    f"[{chr(0x3400)}-{chr(0x9FFF)}{chr(0xF900)}-{chr(0xFAFF)}]" + r"|\\u[4-9][0-9a-f]{3}",
    re.IGNORECASE,
)


def check_text(name: str, data: bytes) -> None:
    text = data.decode("utf-8")
    if CJK.search(text):
        raise ValueError(f"Unexpected non-English text in {name}")
    if PRIVATE.search(text):
        raise ValueError(f"Possible key or local user path in {name}")


def check_docs() -> None:
    examples = 0
    for page in [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]:
        text = page.read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if "://" not in link and not (page.parent / link.split("#")[0]).exists():
                raise ValueError(f"{page.name} links to missing file {link}")
        for sample in re.findall(
            r"~~~python\n(.*?)~~~", text.replace(chr(96) * 3, "~~~"), re.DOTALL
        ):
            subprocess.run([sys.executable, "-B", "-c", sample], cwd=ROOT, check=True)
            examples += 1
    if examples < 6:
        raise RuntimeError("Some documented examples were missing")
    print(f"Checked local links and {examples} Python examples")


def check_artifact(name: str, data: bytes) -> None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name:
        raise ValueError(f"Unsafe archive member {name}")
    if any(
        p in {".git", "__pycache__", ".venv", "dist"} or p.startswith(".env") for p in path.parts
    ) or path.suffix in {".db", ".sqlite", ".pyc", ".key", ".pem"}:
        raise ValueError(f"Unexpected archive member {name}")
    check_text(name, data)


def check_packages() -> None:
    dist = ROOT / "dist"
    (wheel,) = dist.glob("roomledger-*.whl")
    (source,) = dist.glob("roomledger-*.tar.gz")
    with ZipFile(wheel) as archive:
        files = archive.namelist()
        for name in files:
            if not (name.startswith("roomledger/") or ".dist-info/" in name):
                raise ValueError(f"Unexpected wheel file {name}")
            check_artifact(name, archive.read(name))
        if "roomledger/py.typed" not in files or not any(
            n.endswith(".dist-info/licenses/LICENSE") for n in files
        ):
            raise ValueError("Wheel is missing license or type marker")
        meta = BytesParser().parsebytes(
            archive.read(next(n for n in files if n.endswith("/METADATA")))
        )
        if meta["License-Expression"] != "MIT" or meta["Requires-Dist"]:
            raise ValueError("License or runtime dependency mismatch")
        if source.name != f"roomledger-{meta['Version']}.tar.gz":
            raise ValueError("Source and wheel versions differ")
        print("Verified", wheel.name)
    with tarfile.open(source) as archive:
        members = set()
        for entry in archive:
            if entry.isdir():
                continue
            if not entry.isfile():
                raise ValueError(f"Unexpected source member {entry.name}")
            stream = archive.extractfile(entry)
            if stream is None:
                raise ValueError(entry.name)
            check_artifact(entry.name, stream.read())
            members.add(entry.name.split("/", 1)[1])
        required = {
            "README.md",
            "LICENSE",
            "SECURITY.md",
            "docs/results.md",
            "benchmarks/unseen.py",
            "tests/test_ledger.py",
            "examples/club.jsonl",
            "tools/check.py",
            "tools/verify.py",
            "src/roomledger/ledger.py",
        }
        if missing := required - members:
            raise ValueError(f"Missing files {sorted(missing)}")
        print("Verified", source.name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", action="store_true", help="inspect the wheel and sdist")
    args = parser.parse_args()
    files = [path for path in ROOT.iterdir() if path.is_file()]
    for directory in (".github", "src", "tests", "tools", "benchmarks", "docs", "examples"):
        files.extend(
            path
            for path in (ROOT / directory).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        )
    for path in files:
        if (
            path.suffix in {".py", ".md", ".jsonl", ".toml", ".yml", ".in", ".typed"}
            or path.name == "LICENSE"
        ):
            check_text(str(path.relative_to(ROOT)), path.read_bytes())
    check_docs()
    if args.dist:
        check_packages()


if __name__ == "__main__":
    main()
