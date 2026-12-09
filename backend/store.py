"""Tiny JSON-file store. One folder per collection, one file per record.

Everything the app saves lives under the data/ folder next to the app, so a
backup is just a copy of that folder.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("EALAB_DATA", Path(__file__).resolve().parent.parent / "data"))
_lock = threading.RLock()


def _dir(collection: str) -> Path:
    d = DATA_DIR / collection
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_id(prefix: str) -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"


def save(collection: str, record: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        record.setdefault("created", time.strftime("%Y-%m-%d %H:%M:%S"))
        record["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        path = _dir(collection) / f"{record['id']}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, default=str), encoding="utf-8")
        os.replace(tmp, path)
        return record


def load(collection: str, rid: str) -> dict[str, Any] | None:
    path = _dir(collection) / f"{rid}.json"
    if not path.exists():
        return None
    with _lock:
        return json.loads(path.read_text(encoding="utf-8"))


def delete(collection: str, rid: str) -> bool:
    path = _dir(collection) / f"{rid}.json"
    with _lock:
        if path.exists():
            path.unlink()
            return True
    return False


def list_all(collection: str) -> list[dict[str, Any]]:
    out = []
    for p in sorted(_dir(collection).glob("*.json"), reverse=True):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def update(collection: str, rid: str, **fields) -> dict[str, Any] | None:
    with _lock:
        rec = load(collection, rid)
        if rec is None:
            return None
        rec.update(fields)
        return save(collection, rec)
