# Contributing

Thanks for helping. Bug reports, prints that didn't fit, parts that came out wrong and pull requests are all welcome.

## Reporting a problem

Open an issue with:

- what you did and what you expected, and `cxscale doctor --json` (it says what CXscale found: Python, LDraw,
  Blender, your printer);
- for a part that came out wrong: its LDraw number, the scale and the clearance, and `cxscale part <id> --json`;
- for a print that didn't fit: the printer, nozzle, filament, scale and clearance, and which joint (stud, tube, pin
  hole, axle hole, clip, ball socket). A photo helps.

## Working on the code

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests && mypy src && pytest -q        # no Blender or LDraw needed, a minute or two
```

`pytest -m real` builds real parts with the LDraw library and Blender (`LDRAW_DIR` and `BLENDER` say where they
are); `pytest -m "real and smoke"` is a few minutes of it. [docs/development.md](docs/development.md) explains the
layout and the part pipeline.

Before a pull request:

- `ruff check src tests`, `mypy src` and `pytest -q` pass (CI runs them on Windows, macOS and Linux);
- a change to how parts are built has a test, and `pytest -m "real and smoke"` still passes;
- a change people will notice has a line in [CHANGELOG.md](CHANGELOG.md) under **Unreleased**;
- the window's text stays plain and short, and its colours keep WCAG AA contrast in light and dark
  (`tests/test_colours.py` checks the theme).

By sending a pull request you agree to license your work under the project's licence,
[AGPL-3.0-or-later](LICENSE).

## Part data

Part shapes come from the [LDraw.org Parts Library](https://library.ldraw.org) (CC BY 4.0). A part that is wrong in
LDraw itself is best fixed there; CXscale's own corrections for a part (a stated hole, a ball seat, a gear) go in
`src/cxscale/data/fit_overrides.json`, each with a `why`.
