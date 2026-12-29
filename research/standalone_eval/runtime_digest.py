"""Reproduce the trial fingerprint without reading private evaluation files."""
from hashlib import sha256
from pathlib import Path

import rei0


def runtime_digest():
    root = Path(rei0.__file__).resolve().parent
    digest = sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode() + b"\0" + sha256(path.read_bytes()).digest())
    return digest.hexdigest()
