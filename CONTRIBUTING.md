# Contributing

Bug reports and feature requests are welcome as GitHub issues. For a code change, open a pull request against `main`.

## Set up

You need [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```bash
uv run ontodesk                          # the app in a browser tab, at http://127.0.0.1:8000
uv run --extra desktop ontodesk-desktop  # the app in its own window
```

## Before you open a pull request

```bash
uvx ruff check src tests packaging  # code checks
uv run --extra test pytest -q       # tests
```

Both run automatically on every pull request.

## Where things are

[docs/DESIGN.md](docs/DESIGN.md) describes the layout of the repository and how the parts work together.

- A change to how Turtle text is edited belongs in `src/ontodesk/editing/` and needs a test in `tests/test_editing.py`.
  The rule that must keep holding: an edit changes only the text of the statement that was edited, and the
  result is parsed again and verified before it is kept.
- The page has no build step. Its scripts in `src/ontodesk/web/static/js/` share one scope, so a name may be
  declared at the top of one file only; `tests/test_web.py` checks this.
- To try the editor on your own ontology files, set `ONTODESK_TEST_CORPUS` to the files or folders before running the tests.

## Licence

By contributing you agree that your contribution is licensed under the Apache License 2.0.
