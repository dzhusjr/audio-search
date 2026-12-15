"""Transport E — Temporal.

The step functions are activities; the DAG is ordinary Python inside a workflow.
What Temporal adds over the other four is durable execution: the workflow's
position is persisted by the server, so a worker that dies mid-track resumes from
the last completed activity instead of redoing the track, and retries are a policy
rather than code.

Needs a Temporal server. It is in `docker-compose.yml` under the `temporal`
profile:

    docker compose --profile temporal up -d
    python -m transports.temporal_wf worker tw0        # one per worker
    python bench/run.py --only temporal --cases 0

The benchmark in `bench/results/` does not include Temporal: the sandbox these
numbers were produced in could not reach the server binary, so rather than guess,
the row is left empty until it is run on a machine that has it.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.worker import Worker

with workflow.unsafe.imports_passed_through():
    from pipeline import steps, trace

TASK_QUEUE = "audio-steps"
ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "127.0.0.1:7233")


@activity.defn(name="run_step")
async def run_step_activity(track: str, step: str, path: str) -> None:
    name = os.environ.get("WORKER_NAME", "tw")
    await asyncio.get_running_loop().run_in_executor(
        None, steps.run_step, track, step, path, name)


@workflow.defn(name="ProcessTrack")
class ProcessTrack:
    @workflow.run
    async def run(self, track: str, path: str) -> None:
        opts = dict(
            task_queue=TASK_QUEUE,
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=RetryPolicy(maximum_attempts=3,
                                     initial_interval=timedelta(seconds=1)),
        )
        act = workflow.execute_activity

        async def chain():                      # stt -> emb
            await act("run_step", args=[track, "stt", path], **opts)
            await act("run_step", args=[track, "emb", path], **opts)

        # the fan-in is just an await on both branches — no counter needed
        await asyncio.gather(chain(), act("run_step", args=[track, "genre", path], **opts))
        await act("run_step", args=[track, "idx", path], **opts)


async def submit(track: str, path: str) -> None:
    client = await Client.connect(ADDRESS)
    trace.emit("uploaded", track=track)
    trace.emit("enqueued", track=track, step="stt", transport="temporal")
    await client.start_workflow(ProcessTrack.run, args=[track, path],
                                id=f"track-{track}", task_queue=TASK_QUEUE)


async def work(name: str) -> None:
    os.environ["WORKER_NAME"] = name
    client = await Client.connect(ADDRESS)
    trace.emit("consumer_up", worker=name)
    async with Worker(client, task_queue=TASK_QUEUE, workflows=[ProcessTrack],
                      activities=[run_step_activity], max_concurrent_activities=1):
        while True:
            await asyncio.sleep(1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "worker"
    if cmd == "worker":
        asyncio.run(work(sys.argv[2] if len(sys.argv) > 2 else "tw0"))
    else:
        asyncio.run(submit(sys.argv[2], sys.argv[3]))
