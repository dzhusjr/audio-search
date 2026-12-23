"""Transport A — Celery + broker (RabbitMQ in compose, Redis in the local bench).

Task per step. The next step is published by the task that unblocks it, so the
DAG lives in the code, not in the broker. acks_late means a worker that dies
mid-task gets its message redelivered instead of losing the track.
"""

from __future__ import annotations

import os

from celery import Celery

from pipeline import steps, trace

BROKER = os.environ.get("CELERY_BROKER", "amqp://guest:guest@127.0.0.1:5672//")

app = Celery("audio_search", broker=BROKER, backend=None)
app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    task_default_queue="steps",
    worker_send_task_events=False,
    # Redis brokers only redeliver after this window; RabbitMQ redelivers the
    # moment the connection drops, which is one real argument for RabbitMQ.
    broker_transport_options={"visibility_timeout": 15},
    broker_heartbeat=10,
)


@app.task(name="steps.run", bind=True, max_retries=3, default_retry_delay=1)
def run(self, track: str, step: str, path: str):
    worker = os.environ.get("WORKER_NAME", "celery")
    try:
        for nxt in steps.run_step(track, step, path, worker=worker):
            submit(track, nxt, path)
    except Exception as exc:  # a real retry path, with backoff, per message
        trace.emit("retry", track=track, step=step, error=type(exc).__name__)
        raise self.retry(exc=exc) from exc


def submit(track: str, step: str, path: str) -> None:
    trace.emit("enqueued", track=track, step=step, transport="celery")
    run.apply_async(args=[track, step, path], queue="steps")


def submit_track(track: str, path: str) -> None:
    trace.emit("uploaded", track=track)
    for s in steps.FIRST_STEPS:
        submit(track, s, path)
