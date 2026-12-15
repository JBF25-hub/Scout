"""The judge: checks sources, applies kill rules, scores the rubric, decides the verdict.

The model scores each criterion. Code does the maths and the verdict, so thresholds are fixed
and the model cannot talk its way past them.
"""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from . import llm
from .common import idea_dir, prompt, settings, write_json

UNSOURCED_CAP = 3  # a criterion that cites no verified evidence cannot score above this

RANGE = {"type": "object", "additionalProperties": False, "required": ["low", "high"],
         "properties": {"low": {"type": "number"}, "high": {"type": "number"}}}


def _schema(rubric: dict, kill_ids: list[str]) -> dict:
    crit = {"type": "object", "additionalProperties": False,
            "required": ["score", "why", "evidence_ids"],
            "properties": {"score": {"type": "integer", "description": "0 to 10"},
                           "why": {"type": "string"},
                           "evidence_ids": {"type": "array", "items": {"type": "string"}}}}
    return {
        "type": "object", "additionalProperties": False,
        "required": ["kill_checks", "scores", "one_liner", "best_angle", "build_cost_gbp",
                     "monthly_upside_gbp", "weekly_hours", "months_to_first_sale", "confidence",
                     "what_would_change_my_mind", "next_step"],
        "properties": {
            "kill_checks": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["rule_id", "hit", "reason"],
                "properties": {"rule_id": {"type": "string", "enum": kill_ids},
                               "hit": {"type": "boolean"}, "reason": {"type": "string"}}}},
            "scores": {"type": "object", "additionalProperties": False,
                       "required": list(rubric), "properties": {k: crit for k in rubric}},
            "one_liner": {"type": "string"},
            "best_angle": {"type": "string"},
            "build_cost_gbp": RANGE,
            "monthly_upside_gbp": RANGE,
            "weekly_hours": RANGE,
            "months_to_first_sale": RANGE,
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "what_would_change_my_mind": {"type": "string"},
            "next_step": {"type": "string"},
        },
    }


def norm(url: str) -> str:
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}"


def verified_evidence(research: dict, seen: set[str]) -> tuple[list[dict], int]:
    """Keep only claims and numbers whose source the agents actually opened or found."""
    seen_n = {norm(u) for u in seen}
    evidence, dropped, n = [], 0, 0
    for role, data in research.items():
        for f in data.get("findings", []):
            if norm(f["source_url"]) in seen_n:
                n += 1
                evidence.append({"id": f"E{n}", "from": role, **f})
            else:
                dropped += 1
        for x in data.get("numbers", []):
            if norm(x["source_url"]) in seen_n:
                n += 1
                evidence.append({"id": f"E{n}", "from": role, "kind": "number", **x})
            else:
                dropped += 1
    return evidence, dropped


def weighted(scores: dict, rubric: dict) -> int:
    return round(sum(scores[k]["score"] / 10 * w for k, w in rubric.items()))


def decide(score: int, demand: int, kill_hits: list) -> str:
    v = settings()["verdict"]
    if kill_hits:
        return "Kill"
    if score >= v["prototype_min_score"] and demand >= v["prototype_min_demand"]:
        return "Prototype"
    if score >= v["watch_min_score"]:
        return "Watch"
    return "Kill"


def apply_rules(raw: dict, evidence: list[dict], card: dict) -> dict:
    """Pure function: enforce sourcing, kill rules and thresholds on the judge's raw output."""
    cfg = settings()
    rubric = cfg["rubric"]
    valid = {e["id"] for e in evidence}
    scores = {}
    for k in rubric:
        s = dict(raw["scores"][k])
        s["score"] = max(0, min(10, int(s["score"])))  # the API cannot enforce 0-10, so code does
        cited = [e for e in s["evidence_ids"] if e in valid]
        s["evidence_ids"] = cited
        if not cited and s["score"] > UNSOURCED_CAP:
            s["why"] += f" (capped at {UNSOURCED_CAP}: no verified source)"
            s["score"] = UNSOURCED_CAP
        scores[k] = s

    kill_hits = [{"rule_id": c["rule_id"], "reason": c["reason"]} for c in raw["kill_checks"] if c["hit"]]
    if raw["weekly_hours"]["low"] > cfg["verdict"]["max_weekly_hours"]:
        kill_hits.append({"rule_id": "your_time",
                          "reason": f"Needs at least {raw['weekly_hours']['low']:g} hrs/week of your time."})
    score = weighted(scores, rubric)
    verdict = decide(score, scores["demand_evidence"]["score"], kill_hits)
    return {**raw, "scores": scores, "kill_hits": kill_hits, "score": score, "verdict": verdict}


def judge(card: dict, research: dict, seen: set[str]) -> dict:
    cfg = settings()
    evidence, dropped = verified_evidence(research, seen)
    rules = cfg["kill_rules"]
    body = {
        "idea_card": card,
        "kill_rules": rules,
        "rubric_weights": cfg["rubric"],
        "evidence": evidence,
        "agent_summaries": {k: v["summary"] for k, v in research.items()},
        "unsourced_claims_dropped": dropped,
    }
    raw, _ = llm.run("judge", prompt("judge"), json.dumps(body, ensure_ascii=False, indent=1),
                     _schema(cfg["rubric"], [r["id"] for r in rules]), card["id"], "assess:judge")
    result = apply_rules(raw, evidence, card)
    result.update({"evidence": evidence, "unsourced_dropped": dropped})
    write_json(idea_dir(card["id"]) / "verdict.json", result)
    return result
