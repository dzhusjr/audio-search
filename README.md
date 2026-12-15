# Audio Search

Pet project: upload audio tracks, process them with local models, search them by
title, lyrics and meaning. The real goal is to build the same processing pipeline
three ways and measure what actually differs.

Benchmark results and what they mean for the project: **[docs/benchmark-report.md](docs/benchmark-report.md)**.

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
  the way CETL keeps its AI services separate from the workers
- `pipeline/store.py` — Postgres/Redis stand-ins: track state and the fan-in counter
  in Redis, the index in SQLite (Elasticsearch in the real thing)

## The three transports

| | module | how a step is started |
|---|---|---|
| A | `transports/celery_app.py` | Celery task per step, RabbitMQ broker, `acks_late` |
| B | `transports/log_worker.py` | append-only log, consumer group, offset moves on ack, partition per track |
| C | `transports/faas_gateway.py` | one process per invocation, kept warm briefly, then scaled to zero |

## Running it

```bash
make deps                      # or: docker compose --profile celery up
make tracks                    # generate the test library
make bench                     # 6 scenarios x 3 transports, writes bench/results/
make report                    # summary table
```

With Docker:

```bash
docker compose --profile celery up     # RabbitMQ + workers
docker compose --profile log up        # Redpanda + consumers
docker compose --profile faas up       # scale-to-zero runtime
```

`MODEL_SLOTS` sets the concurrency limit of the model service and `WORKERS` the number
of workers — those two knobs are what the benchmark varies, and the report explains why
the ratio between them matters more than either one alone.

## Status

Phase 1 (skeleton, Celery pipeline, search, local Kubernetes) is in progress; the
orchestration comparison that phase 2 was meant to produce is already done and written up.
