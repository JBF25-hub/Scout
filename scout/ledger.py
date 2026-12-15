"""Spend log. Every paid call is checked against the monthly and per-idea caps first."""
from __future__ import annotations

import csv
import threading

from .common import DATA, now, settings, today

LEDGER = DATA / "ledger.csv"
_LOCK = threading.Lock()
FIELDS = ["timestamp", "idea_id", "kind", "model", "amount_usd", "note"]


class CapReached(Exception):
    pass


def rows() -> list[dict]:
    if not LEDGER.exists():
        return []
    with LEDGER.open() as f:
        return list(csv.DictReader(f))


def month_spend(prefix: str | None = None) -> float:
    prefix = prefix or today().strftime("%Y-%m")
    return sum(float(r["amount_usd"]) for r in rows() if r["timestamp"].startswith(prefix))


def idea_spend(idea_id: str, kind_prefix: str = "") -> float:
    return sum(
        float(r["amount_usd"]) for r in rows()
        if r["idea_id"] == idea_id and r["kind"].startswith(kind_prefix)
    )


def check(idea_id: str | None, estimate: float | None = None, per_idea: bool = True) -> None:
    b = settings()["budget"]
    est = b["call_reserve_usd"] if estimate is None else estimate
    spent = month_spend()
    if spent + est > b["monthly_cap_usd"]:
        raise CapReached(f"Monthly cap ${b['monthly_cap_usd']:.2f} reached (spent ${spent:.2f}).")
    if idea_id and per_idea:
        s = idea_spend(idea_id, "assess")
        if s + est > b["per_idea_cap_usd"]:
            raise CapReached(f"Idea #{idea_id} cap ${b['per_idea_cap_usd']:.2f} reached (spent ${s:.2f}).")


def cost_of(model: str, usage) -> float:
    """Cost in USD from an API usage object."""
    p = settings()["prices"]
    price = p.get(model) or p["claude-opus-5-5"]
    get = (lambda k: getattr(usage, k, 0) or 0)
    inp = get("input_tokens")
    cw = get("cache_creation_input_tokens")
    cr = get("cache_read_input_tokens")
    out = get("output_tokens")
    tokens = (inp + cw * 1.25 + cr * 0.1) * price["input"] + out * price["output"]
    searches = 0
    stu = getattr(usage, "server_tool_use", None)
    if stu is not None:
        searches = getattr(stu, "web_search_requests", 0) or 0
    return tokens / 1_000_000 + searches * p["web_search_per_call"]


def record(idea_id: str, kind: str, model: str, amount: float, note: str = "") -> None:
    with _LOCK:
        _write(idea_id, kind, model, amount, note)


def _write(idea_id: str, kind: str, model: str, amount: float, note: str) -> None:
    new = not LEDGER.exists()
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({"timestamp": now(), "idea_id": idea_id, "kind": kind, "model": model,
                    "amount_usd": f"{amount:.4f}", "note": note})


def over_warning() -> bool:
    b = settings()["budget"]
    return month_spend() >= b["monthly_cap_usd"] * b["warn_at"]
