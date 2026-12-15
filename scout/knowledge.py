"""The learning memory: themes, gaps, patterns, graveyard, saturation.

Agents read a compact brief from here before they start. After every assessment the theme
agent proposes updates; this module merges them so counts and dates stay correct in code.
"""
from __future__ import annotations

import datetime as dt
import json

from . import llm
from .common import KNOWLEDGE, now, prompt, read_json, today, write_json

THEMES = KNOWLEDGE / "themes.json"
GAPS = KNOWLEDGE / "gaps.json"
PATTERNS = KNOWLEDGE / "patterns.json"
GRAVEYARD = KNOWLEDGE / "graveyard.json"
SATURATION = KNOWLEDGE / "saturation.json"

UPDATE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["theme", "theme_is_new", "gaps", "good", "bad", "ugly"],
    "properties": {
        "theme": {"type": "string"},
        "theme_is_new": {"type": "boolean"},
        "gaps": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["gap", "evidence_url"],
            "properties": {"gap": {"type": "string"}, "evidence_url": {"type": "string"}}}},
        "good": {"type": "array", "items": {"type": "string"}},
        "bad": {"type": "array", "items": {"type": "string"}},
        "ugly": {"type": "array", "items": {"type": "string"}},
    },
}


def theme_names() -> list[str]:
    return sorted(read_json(THEMES, {}).keys())


def direction(dates: list[str]) -> str:
    """Rising, flat or fading, comparing the last 30 days with the 30 before."""
    t = today()
    recent = sum(1 for d in dates if (t - dt.date.fromisoformat(d[:10])).days <= 30)
    prior = sum(1 for d in dates if 30 < (t - dt.date.fromisoformat(d[:10])).days <= 60)
    if recent > prior * 1.5 and recent >= 2:
        return "rising"
    if recent < prior * 0.67:
        return "fading"
    return "flat"


def graveyard_hit(card: dict) -> dict | None:
    """A killed idea on the same theme or the duplicate the intake flagged."""
    for g in read_json(GRAVEYARD, []):
        if card.get("duplicate_of") and g["id"] == card["duplicate_of"]:
            return g
        if card.get("theme") and g.get("theme") == card["theme"] and g.get("type") == card.get("type"):
            return g
    return None


def brief(card: dict) -> str:
    """Compact context for agents: the theme so far, open gaps, patterns, graveyard and saturation."""
    themes = read_json(THEMES, {})
    th = themes.get(card.get("theme", ""), {})
    sat = read_json(SATURATION, {}).get(card.get("theme", ""), {})
    patterns = read_json(PATTERNS, {"good": [], "bad": [], "ugly": []})
    gaps = [g for g in read_json(GAPS, []) if g.get("status", "open") == "open"][-15:]
    ghost = graveyard_hit(card)
    out = {
        "this_theme": {
            "name": card.get("theme"),
            "mentions": len(th.get("dates", [])),
            "direction": direction(th.get("dates", [])) if th else "new",
            "past_ideas": th.get("ideas", [])[-10:],
            "past_scores": th.get("scores", [])[-10:],
        },
        "social_pushes_last_30_days": sat.get("last_30", 0),
        "graveyard_match": ghost,
        "open_gaps": gaps,
        "patterns": {k: v[-12:] for k, v in patterns.items()},
    }
    return json.dumps(out, ensure_ascii=False, indent=1)


def _bump_saturation(theme: str, source: str) -> None:
    sat = read_json(SATURATION, {})
    s = sat.setdefault(theme, {"dates": []})
    if source != "scan":  # only social pushes count towards saturation
        s["dates"].append(now())
    t = today()
    s["last_30"] = sum(1 for d in s["dates"] if (t - dt.date.fromisoformat(d[:10])).days <= 30)
    write_json(SATURATION, sat)


def record_mention(card: dict) -> None:
    """Cheap path for duplicates: count the mention without a full assessment."""
    themes = read_json(THEMES, {})
    th = themes.setdefault(card["theme"], {"first_seen": now(), "dates": [], "ideas": [], "scores": []})
    th["dates"].append(now())
    th["last_seen"] = now()
    th["direction"] = direction(th["dates"])
    write_json(THEMES, themes)
    _bump_saturation(card["theme"], card.get("source", ""))


def update(card: dict, verdict: dict, research: dict) -> dict:
    """Ask the theme agent what we learned, then merge it into the files."""
    payload = {
        "card": card,
        "verdict": {k: verdict.get(k) for k in ("verdict", "score", "one_liner", "kill_hits", "best_angle")},
        "research_summaries": {k: v.get("summary") for k, v in research.items()},
        "gaps_from_research": research.get("researcher", {}).get("gaps", []),
        "known_themes": theme_names(),
        "existing_patterns": read_json(PATTERNS, {}),
    }
    upd, _ = llm.run("theme", prompt("theme"), json.dumps(payload, ensure_ascii=False),
                     UPDATE_SCHEMA, card["id"], "assess:theme", max_tokens=4000)

    theme = upd["theme"].strip() or card.get("theme") or "uncategorised"
    card["theme"] = theme
    themes = read_json(THEMES, {})
    th = themes.setdefault(theme, {"first_seen": now(), "dates": [], "ideas": [], "scores": []})
    th["dates"].append(now())
    th["last_seen"] = now()
    th["ideas"].append(card["id"])
    th["scores"].append(verdict.get("score"))
    th["direction"] = direction(th["dates"])
    th["types"] = sorted(set(th.get("types", []) + [card.get("type", "")]))
    write_json(THEMES, themes)
    _bump_saturation(theme, card.get("source", ""))

    gaps = read_json(GAPS, [])
    known = {g["gap"].lower() for g in gaps}
    for g in upd["gaps"]:
        if g["gap"].lower() not in known and g["evidence_url"].startswith("http"):
            gaps.append({**g, "theme": theme, "idea": card["id"], "added": now(), "status": "open"})
    write_json(GAPS, gaps)

    patterns = read_json(PATTERNS, {"good": [], "bad": [], "ugly": []})
    for k in ("good", "bad", "ugly"):
        for item in upd[k]:
            if item not in patterns[k]:
                patterns[k].append(item)
    write_json(PATTERNS, patterns)

    if verdict.get("verdict") == "Kill":
        add_to_graveyard(card, verdict.get("one_liner", ""), verdict.get("kill_hits", []))
    return upd


def add_to_graveyard(card: dict, reason: str, rules: list | None = None) -> None:
    gy = [g for g in read_json(GRAVEYARD, []) if g["id"] != card["id"]]
    gy.append({"id": card["id"], "title": card.get("title"), "theme": card.get("theme"),
               "type": card.get("type"), "reason": reason, "rules": rules or [], "killed": now()})
    write_json(GRAVEYARD, gy)


def remove_from_graveyard(idea_id: str) -> None:
    write_json(GRAVEYARD, [g for g in read_json(GRAVEYARD, []) if g["id"] != idea_id])
