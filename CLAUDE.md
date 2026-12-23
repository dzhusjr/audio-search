# Context for agents working in this repository

Read this before changing anything. It is the context half of the harness that
`docs/harness.md` describes.

## What this is

Upload audio, process it with local models, search it by title, lyrics and
meaning. The second purpose is the measurement: the same pipeline runs under
four orchestrators so the differences between them can be shown with numbers
rather than argued about.

## The one invariant

`pipeline/steps.py` holds the processing logic and nothing else does. Every
transport calls `run_step()`. If a change puts step logic inside a transport,
the comparison in `docs/benchmark-report.md` stops being fair and the numbers
stop meaning anything. Add the behaviour to the shared step instead.

The graph is fixed too:

```
upload ─┬─> stt ──> emb ─┐
        └─> genre ───────┴─> idx
```

Every step is idempotent: a redelivered task must not redo the model call or
double the index row. There are tests for exactly this; keep them passing.

## Commands

```bash
make test          # the suite — run it before saying anything works
make bench         # the full benchmark, three runs per case
make aggregate     # median + range from the runs
make page          # regenerate the replay data, then bench/build_page.py
pre-commit run --all-files
```

Tests need Redis. They start one themselves on port 6411 if nothing is there.

## Conventions

- Line length 100, ruff for both lint and format, settings in `pyproject.toml`.
- Comments explain *why*, not what the line does. No comment is better than one
  that restates the code.
- New behaviour arrives with a test that fails without it.
- Ukrainian in the documents under `docs/`, English in code and commit messages.

## Do not

- Do not edit `bench/results/*.json` or `docs/playground.html` by hand. They are
  outputs of `make bench` and `make page`; a hook refuses the edit.
- Do not quote a benchmark number that is not in `bench/results/summary.json`.
  One run is a number, not a measurement — the median and the range are.
- Do not add a dependency without running `pip-audit -r requirements.txt`.
- Do not widen a lint rule to make an error go away; fix the code or justify the
  ignore in `pyproject.toml` with a comment.
