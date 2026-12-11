# Notes for coding sessions

## Save GitHub Actions minutes

CI runs on every push and pull request, on Linux and Windows, and its minutes cost money. So:

- **Run the checks locally before pushing** (install with `pip install -e ".[dev,typing]"`, or mypy takes over half an
  hour on numpy 2.5): `ruff check src tests && mypy src && pytest -q -n auto --dist worksteal` (and
  `pytest tests/test_window_pages.py` after a change to the window). Push only what passes.
- **Batch work and push rarely**: commit as often as you like, but push a finished piece of work, or at the end of a
  session, not after every commit.
- **Don't push just to trigger CI, and don't re-run CI jobs.** If a check fails, reproduce and fix it locally.
