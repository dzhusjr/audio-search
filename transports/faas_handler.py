"""Transport C — the function itself. One process per instance; it reads an
invocation per line on stdin and answers on stdout. Importing numpy, building
the mel filterbank and opening the HTTP client all happen before the first
invocation can be served: that is the cold start, measured rather than assumed.
"""

from __future__ import annotations

import json
import os
import sys
import time

t_boot = time.time()
import numpy as np  # noqa: E402

from pipeline import steps, trace  # noqa: E402
from pipeline.audio import log_mel  # noqa: E402

log_mel(np.zeros(16_000, dtype=np.float32))  # warm the FFT plan and the filterbank
steps.client()

name = os.environ.get("INSTANCE", "fn")
trace.emit("cold_start_done", worker=name, boot_s=round(time.time() - t_boot, 4))
sys.stdout.write(json.dumps({"ready": True, "boot_s": round(time.time() - t_boot, 4)}) + "\n")
sys.stdout.flush()

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    try:
        nxt = steps.run_step(req["track"], req["step"], req["path"], worker=name)
        out = {"ok": True, "next": nxt}
    except Exception as exc:
        trace.emit("failed", track=req.get("track"), step=req.get("step"), error=type(exc).__name__)
        out = {"ok": False, "error": str(exc)}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
