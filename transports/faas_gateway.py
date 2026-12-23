"""Transport C — the scale-to-zero runtime.

No worker is running when nothing is happening. An event starts a function
instance; the instance is kept warm for a short window and then killed, so idle
cost really does fall to zero. The price is a cold start on every instance that
has to be created, and it is a measured process boot, not a constant.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess  # nosec B404 - spawns this repo's own handler
import sys
import threading
import time

from pipeline import steps, store, trace

QUEUE = "faas:q"
MAX_INSTANCES = int(os.environ.get("MAX_INSTANCES", "3"))
IDLE_TTL = float(os.environ.get("IDLE_TTL", "6"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def submit(track: str, step: str, path: str) -> None:
    trace.emit("enqueued", track=track, step=step, transport="faas")
    store.rds().rpush(QUEUE, json.dumps({"track": track, "step": step, "path": path}))


def submit_track(track: str, path: str) -> None:
    trace.emit("uploaded", track=track)
    for s in steps.FIRST_STEPS:
        submit(track, s, path)


class Instance:
    _n = 0

    def __init__(self):
        Instance._n += 1
        self.name = f"fn{Instance._n}"
        t0 = time.time()
        env = dict(os.environ, INSTANCE=self.name, PYTHONPATH=ROOT)
        # fixed argv: this interpreter and a file in this repository, no user input
        self.proc = subprocess.Popen(  # nosec B603
            [sys.executable, "-u", os.path.join(ROOT, "transports", "faas_handler.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env=env,
            text=True,
            bufsize=1,
        )
        self.proc.stdout.readline()  # blocks until the function is ready
        self.cold_s = time.time() - t0
        self.last_used = time.time()
        trace.emit("cold_start", worker=self.name, cold_s=round(self.cold_s, 4))

    def invoke(self, req: dict) -> dict:
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        self.last_used = time.time()
        return json.loads(line) if line else {"ok": False, "error": "instance died"}

    def kill(self):
        with contextlib.suppress(Exception):
            self.proc.kill()


class Runtime:
    def __init__(self):
        self.free: list[Instance] = []
        self.live = 0
        self.lock = threading.Lock()
        self.stop = threading.Event()

    def acquire(self) -> Instance | None:
        with self.lock:
            if self.free:
                return self.free.pop()
            if self.live >= MAX_INSTANCES:
                return None
            self.live += 1
        return Instance()

    def release(self, inst: Instance):
        with self.lock:
            self.free.append(inst)

    def reaper(self):
        while not self.stop.wait(0.5):
            now = time.time()
            with self.lock:
                keep, drop = [], []
                for i in self.free:
                    (drop if now - i.last_used > IDLE_TTL else keep).append(i)
                self.free = keep
                self.live -= len(drop)
            for i in drop:
                trace.emit("scaled_to_zero", worker=i.name)
                i.kill()

    def handle(self, req: dict, inst: Instance):
        dead = False
        try:
            out = inst.invoke(req)
            if out.get("ok"):
                for nxt in out.get("next", []):
                    submit(req["track"], nxt, req["path"])
            else:
                dead = "instance died" in str(out.get("error", ""))
                attempt = req.get("attempt", 0)
                if attempt < 3:
                    trace.emit("retry", track=req["track"], step=req["step"], attempt=attempt + 1)
                    req = dict(req, attempt=attempt + 1)
                    store.rds().rpush(QUEUE, json.dumps(req))
        finally:
            if dead:
                with self.lock:
                    self.live -= 1
                inst.kill()
            else:
                self.release(inst)


def main():
    rt = Runtime()
    threading.Thread(target=rt.reaper, daemon=True).start()
    r = store.rds()
    trace.emit("gateway_up", max_instances=MAX_INSTANCES)
    try:
        while True:
            item = r.blpop(QUEUE, timeout=1)
            if not item:
                continue
            req = json.loads(item[1])
            inst = None
            while inst is None:
                inst = rt.acquire()
                if inst is None:
                    time.sleep(0.02)
            threading.Thread(target=rt.handle, args=(req, inst), daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        rt.stop.set()
        for i in rt.free:
            i.kill()


if __name__ == "__main__":
    main()
