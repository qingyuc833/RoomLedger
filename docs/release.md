# Release checklist

The release process is local until a maintainer explicitly approves publication. The CI workflow builds and checks artifacts. It has no upload step.

1. Confirm the package name, repository location, copyright attribution, license and version in `src/roomledger/__init__.py`. Review the changelog and reporting channel.
2. Use a clean checkout with an empty build output directory. Review the file list for secrets, machine-specific paths, databases and transcripts.
3. In a fresh virtual environment with Python 3.11 or newer, build both distributions and check the metadata.

```sh
python -m pip install build twine
python -m build
python -m twine check --strict dist/roomledger-0.1.0-py3-none-any.whl dist/roomledger-0.1.0.tar.gz
```

4. In another fresh environment, install the wheel and run from the project root with no source directory on PYTHONPATH.

```sh
python -m pip install --no-index --no-deps dist/roomledger-0.1.0-py3-none-any.whl
python -B -m unittest discover -s tests -v
python -B tools/verify.py --dist
python -B -m roomledger demo
python -B -m benchmarks.run
python -B -m benchmarks.compare
```

5. Inspect the source archive, exercise the offline examples, check for mismatches with [reported results](results.md), review changes to generated files and record checksums. The included path and credential checks are narrow smoke tests. Review the full contents before any public release.
6. Confirm the intended hosting account, project description and public links. Replace relative links for registry pages if necessary. Distribute only the verified version and files.
