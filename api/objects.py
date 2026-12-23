"""Content-addressed object store.

The key is the hash of the bytes, so uploading the same file twice stores it
once and a repeated folder import cannot create a second copy. Local disk here;
the same interface is what MinIO or S3 would sit behind.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import BinaryIO

CHUNK = 1 << 20


def root() -> Path:
    return Path(os.environ.get("OBJECT_STORE", "data/objects"))


def put(stream: BinaryIO, suffix: str = ".wav") -> tuple[str, Path]:
    """Streams to a temp file while hashing, then moves it into place."""
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / f".incoming-{os.getpid()}-{os.urandom(4).hex()}"
    digest = hashlib.sha256()
    size = 0
    with open(tmp, "wb") as out:
        while chunk := stream.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
            out.write(chunk)
    key = digest.hexdigest()
    final = base / key[:2] / f"{key}{suffix}"
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        tmp.unlink(missing_ok=True)  # already stored: the bytes are identical
    else:
        shutil.move(str(tmp), str(final))
    return key, final


def path_for(key: str, suffix: str = ".wav") -> Path:
    return root() / key[:2] / f"{key}{suffix}"


def size_of(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0
