"""Resolve git conflicts between runs that finished at the same time.

Every shared file is a union of records, so merging is safe: CSVs union their rows, JSON lists
union by id (or by text), JSON objects merge key by key.
"""
from __future__ import annotations

import csv
import io
import json
import subprocess
import sys


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout


def _key(item):
    if isinstance(item, dict):
        for k in ("id", "gap", "title"):
            if k in item:
                return (k, str(item[k]).lower())
    return ("raw", json.dumps(item, sort_keys=True))


def merge_json(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge_json(a[k], v) if k in a else v
        return out
    if isinstance(a, list) and isinstance(b, list):
        if all(isinstance(x, dict) for x in a + b):
            seen: dict = {}
            for item in a + b:
                k = _key(item)
                seen[k] = merge_json(seen[k], item) if k in seen else item
            return list(seen.values())
        if all(isinstance(x, str) for x in a + b):
            return list(dict.fromkeys(a + b))
        return a + [x for x in b if x not in a]
    return b


def merge_csv(a: str, b: str) -> str:
    ra, rb = list(csv.reader(io.StringIO(a))), list(csv.reader(io.StringIO(b)))
    header = ra[0] if ra else (rb[0] if rb else [])
    rows = list(dict.fromkeys(tuple(r) for r in ra[1:] + rb[1:] if r))
    rows.sort(key=lambda r: r[0])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def resolve() -> int:
    files = [f for f in _git("diff", "--name-only", "--diff-filter=U").splitlines() if f]
    for f in files:
        a, b = _git("show", f":2:{f}"), _git("show", f":3:{f}")
        if f.endswith(".json"):
            ja = json.loads(a) if a.strip() else None
            jb = json.loads(b) if b.strip() else None
            data = merge_json(ja, jb) if ja is not None and jb is not None else (jb if jb is not None else ja)
            merged = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        elif f.endswith(".csv"):
            merged = merge_csv(a, b)
        else:
            merged = b or a  # per-idea files never overlap; keep the incoming copy
        with open(f, "w") as fh:
            fh.write(merged)
        _git("add", f)
        print(f"[merge] resolved {f}")
    return len(files)


if __name__ == "__main__":
    sys.exit(0 if resolve() >= 0 else 1)
