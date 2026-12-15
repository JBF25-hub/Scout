"""Researcher, sceptic and builder-economist. Each must cite a source for every claim."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from . import knowledge, llm
from .common import idea_dir, prompt, settings, write_json

FINDINGS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "findings", "numbers", "gaps"],
    "properties": {
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["claim", "source_url", "strength"],
            "properties": {
                "claim": {"type": "string"},
                "source_url": {"type": "string"},
                "strength": {"type": "string", "enum": ["strong", "medium", "weak"]},
            }}},
        "numbers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "low", "high", "unit", "confidence", "source_url"],
            "properties": {
                "name": {"type": "string"},
                "low": {"type": "number"},
                "high": {"type": "number"},
                "unit": {"type": "string"},
                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                "source_url": {"type": "string"},
            }}},
        "gaps": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["gap", "evidence_url"],
            "properties": {"gap": {"type": "string"}, "evidence_url": {"type": "string"}}}},
    },
}


def _ask(role: str, card: dict, extra: dict | None = None) -> tuple[dict, set[str]]:
    w = settings()["web"]
    system = prompt(role) + "\n\n" + prompt("_shared")
    body = {"idea_card": card, "memory": json.loads(knowledge.brief(card))}
    if extra:
        body.update(extra)
    return llm.run(role, system, json.dumps(body, ensure_ascii=False, indent=1), FINDINGS_SCHEMA,
                   card["id"], f"assess:{role}", searches=w[f"{role}_searches"],
                   fetches=w[f"{role}_fetches"])


def research(card: dict) -> tuple[dict, set[str]]:
    """Researcher first, then sceptic and economist in parallel with its findings."""
    out: dict = {}
    seen: set[str] = set()
    res, urls = _ask("researcher", card)
    out["researcher"], seen = res, seen | urls
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {r: pool.submit(_ask, r, card, {"researcher_findings": res})
                   for r in ("sceptic", "economist")}
        for role, fut in futures.items():
            data, urls = fut.result()
            out[role] = data
            seen |= urls
    write_json(idea_dir(card["id"]) / "research.json", out)
    return out, seen
