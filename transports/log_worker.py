"""Transport B — log with offsets and consumer groups.

Kafka semantics without a JVM: one stream per partition, a consumer group, an
explicit ack that moves the offset, and partition-by-key so every message of a
track lands in the same partition. That buys per-track ordering and costs
head-of-line blocking — the trade-off worth showing — and lets the whole log be
replayed without re-uploading anything.

The compose file runs real Redpanda; this module is what the local bench drives,
and both speak the same model: append, read by group, ack, replay from offset 0.
"""

from __future__ import annotations

import contextlib
import os
import signal
import sys
import time

from pipeline import steps, store, trace

GROUP = "cg"
PARTS = int(os.environ.get("PARTITIONS", "3"))


def stream(p: int) -> str:
    return f"steps:p{p}"


def ensure_groups(parts: int = PARTS, start: str = "0") -> None:
    r = store.rds()
    for p in range(parts):
        try:
            r.xgroup_create(stream(p), GROUP, id=start, mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise


def submit(track: str, step: str, path: str, parts: int = PARTS) -> None:
    p = int(track.split("-")[-1]) % parts
    trace.emit("enqueued", track=track, step=step, transport="log", partition=p)
    store.rds().xadd(stream(p), {"track": track, "step": step, "path": path})


def submit_track(track: str, path: str, parts: int = PARTS) -> None:
    trace.emit("uploaded", track=track)
    for s in steps.FIRST_STEPS:
        submit(track, s, path, parts)


def replay(parts: int = PARTS) -> None:
    """Rewind every partition to offset 0 — reprocess history, no re-upload."""
    r = store.rds()
    for p in range(parts):
        with contextlib.suppress(Exception):
            r.xgroup_setid(stream(p), GROUP, id="0")
    trace.emit("replay", partitions=parts)


OWN_TTL = 4


def consume(partition: int, name: str) -> None:
    """Owns its home partition, and adopts any partition whose owner stopped
    renewing — that is what a consumer-group rebalance does."""
    r = store.rds()
    running = {"on": True}
    signal.signal(signal.SIGTERM, lambda *_: running.update(on=False))
    trace.emit("consumer_up", worker=name, partition=partition)
    owned: set[int] = set()
    last_claim = 0.0

    def refresh_ownership():
        """Renew what we hold, and claim our own partition if it is free."""
        for p in list(owned):
            if r.get(f"own:p{p}") == name:
                r.expire(f"own:p{p}", OWN_TTL)
            else:
                owned.discard(p)
        if partition not in owned and r.set(f"own:p{partition}", name, nx=True, ex=OWN_TTL):
            owned.add(partition)

    def adopt_orphan():
        """Only when idle: pick up a partition whose owner stopped renewing."""
        for p in range(PARTS):
            if p in owned:
                continue
            if r.xlen(stream(p)) and r.set(f"own:p{p}", name, nx=True, ex=OWN_TTL):
                owned.add(p)
                trace.emit("rebalance", worker=name, partition=p)
                return True
        return False

    while running["on"]:
        refresh_ownership()
        if not owned:
            time.sleep(0.2)
            continue
        streams = {stream(p): ">" for p in sorted(owned)}
        try:
            resp = r.xreadgroup(GROUP, name, streams, count=1, block=500)
        except Exception:
            time.sleep(0.2)
            continue
        if not resp or not resp[0][1]:
            # nothing new: take over whatever a dead consumer left half-done
            if time.time() - last_claim > 1.0:
                last_claim = time.time()
                adopt_orphan()
                resp = []
                for p in sorted(owned):
                    try:
                        claimed = r.xautoclaim(stream(p), GROUP, name, min_idle_time=3000, count=5)
                    except Exception:  # nosec B112 - skip a partition we cannot claim
                        continue
                    if claimed and claimed[1]:
                        trace.emit("claimed", worker=name, partition=p, n=len(claimed[1]))
                        resp = [(stream(p), claimed[1])]
                        break
            if not resp:
                continue
        sname, entries = resp[0]
        int(sname.split("p")[-1])
        for msg_id, fields in entries:
            track, step, path = fields["track"], fields["step"], fields["path"]
            try:
                for nxt in steps.run_step(track, step, path, worker=name):
                    submit(track, nxt, path)
                r.xack(sname, GROUP, msg_id)  # the offset moves only now
            except Exception as exc:
                # no per-message delay in a log: the message stays pending and
                # the partition is what pays for it
                trace.emit("failed", track=track, step=step, error=type(exc).__name__)
                time.sleep(0.5)
        refresh_ownership()
    for p in owned:
        if r.get(f"own:p{p}") == name:
            r.delete(f"own:p{p}")
    trace.emit("consumer_down", worker=name, partition=partition)


if __name__ == "__main__":
    consume(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else f"c{sys.argv[1]}")
