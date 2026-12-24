# Contributing

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
ruff check . && ruff format --check . && mypy && pytest
```

- Report a missed copy with the smallest file that shows it. Use only a person from `datadye new`.
- A new form of copy needs a sample in `tests/test_find.py` made by another encoder than datadye's own code, and
  a fault in `tests/test_faults.py` that proves the test notices when the rule is gone.
- A file that cannot be read must be reported. Never leave it out in silence.
- There are no runtime dependencies, and it should stay that way.
