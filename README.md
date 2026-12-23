# Audio Search

Pet project: upload audio tracks, process them with local models, search them by
title, lyrics and meaning. The real goal is to build the same processing pipeline
several ways and measure what actually differs.

Benchmark results and what they mean for the project: **[docs/benchmark-report.md](docs/benchmark-report.md)**.

Two pages come with it, both standalone HTML you can open from disk:

- `docs/architecture.html` — the setup the measurements landed on, with the sizing rule.
- `docs/playground.html` — replays the recorded runs event by event; regenerate it with
  `make page && PYTHONPATH=. python bench/build_page.py` after a new benchmark.

## The pipeline

```
upload ─┬─> stt ──> emb ─┐
        └─> genre ───────┴─> idx     (idx waits for both branches)
```

`pipeline/steps.py` holds that logic and nothing else does. Every transport calls
`run_step()`; that is what makes the comparison fair, because only the way the step
gets invoked changes.

- `pipeline/audio.py` — WAV I/O and a log-mel front end, numpy only
- `modelsvc/` — the models behind one HTTP service with a hard concurrency limit,
  so they can live on their own machine and scale separately from the queue
- `pipeline/store.py` — Postgres/Redis stand-ins: track state and the fan-in counter
  in Redis, the index in SQLite (Elasticsearch in the real thing)

## The service

`api/` sits in front of the pipeline: upload, status, search, playback.

| | |
|---|---|
| `POST /tracks` | stores the bytes under their hash, records the track, queues the work |
| `GET /tracks/{id}` | per-step status: queued → processing → ready |
| `GET /search?q=&genre=` | keyword over title, artist and lyrics; meaning over the embedding |
| `GET /tracks/{id}/link` | a short-lived signed URL the player can use |

Callers identify themselves with an `X-User` header — a stand-in for real auth —
and every read is scoped to the caller, so tracks stay private to their owner.
Uploads are rate-limited per owner in Redis. `make api` runs it.

## The orchestrators

| | module | how a step is started |
|---|---|---|
| A | `transports/celery_app.py` | Celery task per step, RabbitMQ broker, `acks_late` |
| B | `transports/log_worker.py` | append-only log, consumer group, offset moves on ack, partition per track |
| C | `transports/faas_gateway.py` | one process per invocation, kept warm briefly, then scaled to zero |
| D | `transports/dagster_job.py` | the DAG is declared; one Dagster run per track, pulled by run workers |
| E | `transports/temporal_wf.py` | activities under a durable workflow; retries and fan-in are policy, not code |

## Running it

```bash
make deps                      # or: docker compose --profile celery up
make tracks                    # generate the test library
make bench                     # the scenario suite x every transport, 3 runs each
make aggregate                 # median + observed range per case
make test                      # the test suite
```

With Docker:

```bash
docker compose --profile celery up     # RabbitMQ + workers
docker compose --profile log up        # Redpanda + consumers
docker compose --profile faas up       # scale-to-zero runtime
docker compose --profile dagster up    # Dagster run workers
docker compose --profile temporal up   # Temporal server + worker
```

`MODEL_SLOTS` sets the concurrency limit of the model service and `WORKERS` the number
of workers — those two knobs are what the benchmark varies, and the report explains why
the ratio between them matters more than either one alone.

Every case runs three times and the report quotes the median with the range: on a 2-core box a
single run is a number, not a measurement, and the first version of this benchmark drew two
conclusions from outliers that repeats later overturned (`docs/benchmark-report.md` says which).

Temporal is implemented but absent from `bench/results/`: the machine those numbers were
produced on could not reach the server binary, so the row is left empty rather than guessed.

## Harness

`CLAUDE.md` is the context an agent gets, `.claude/hooks/` are the checks that
stop it (generated files cannot be hand-edited; written Python is linted
immediately), and `docs/decisions.md` is the memory that survives the session.
`docs/harness.md` explains the three together. CI runs the same checks for
people: lint, tests, `bandit`, `pip-audit`, and a verification that the
committed summary really is the summary of the committed runs.

## Status

Phase 1 (skeleton, Celery pipeline, search, local Kubernetes) is in progress; the
orchestration comparison that phase 2 was meant to produce is already done and written up.
