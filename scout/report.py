"""Full markdown report, readable in the GitHub phone app."""
from __future__ import annotations

from .common import idea_dir, settings

LABELS = {
    "demand_evidence": "Demand evidence",
    "competition_gap": "Competition gap",
    "claude_advantage": "AI advantage",
    "unit_economics": "Unit economics",
    "residual_scalability": "Residual and scale",
    "build_cost_time": "Build cost and time",
    "risk_platform": "Risk and platform",
}


def rng(r: dict, prefix: str = "", suffix: str = "") -> str:
    lo, hi = r["low"], r["high"]
    f = (lambda x: f"{x:,.0f}" if x >= 10 else f"{x:g}")
    return f"{prefix}{f(lo)}{suffix}" if lo == hi else f"{prefix}{f(lo)} to {prefix}{f(hi)}{suffix}"


def write(card: dict, research: dict, v: dict, shadow: bool = False) -> str:
    rubric = settings()["rubric"]
    ev = {e["id"]: e for e in v["evidence"]}
    L = []
    L.append(f"# #{card['id']} {card['title']}")
    L.append("")
    tag = " (shadow mode)" if shadow else ""
    L.append(f"**{v['verdict']}{tag}** · **{v['score']}/100** · confidence {v['confidence']} · {card['type']}")
    L.append("")
    L.append(f"> {v['one_liner']}")
    L.append("")
    L.append("| | |")
    L.append("|---|---|")
    L.append(f"| Build cost | {rng(v['build_cost_gbp'], '£')} |")
    L.append(f"| Monthly upside | {rng(v['monthly_upside_gbp'], '£')} |")
    L.append(f"| Your time | {rng(v['weekly_hours'], suffix=' hrs/week')} |")
    L.append(f"| First sale | {rng(v['months_to_first_sale'], suffix=' months')} |")
    L.append(f"| Theme | {card.get('theme', '')} |")
    L.append("")
    L.append(f"**Best angle:** {v['best_angle']}")
    L.append("")
    L.append(f"**Next step:** {v['next_step']}")
    L.append("")
    L.append(f"**What would change my mind:** {v['what_would_change_my_mind']}")
    L.append("")
    if v["kill_hits"]:
        L.append("## Kill rules hit")
        for h in v["kill_hits"]:
            L.append(f"- **{h['rule_id']}**: {h['reason']}")
        L.append("")
    L.append("## Scores")
    L.append("| Criterion | Weight | Score | Why | Sources |")
    L.append("|---|---|---|---|---|")
    for k, w in rubric.items():
        s = v["scores"][k]
        refs = " ".join(f"[{e}]({ev[e]['source_url']})" for e in s["evidence_ids"] if e in ev)
        L.append(f"| {LABELS.get(k, k)} | {w} | {s['score']}/10 | {s['why']} | {refs} |")
    L.append("")
    L.append("## The claim")
    L.append(f"- **Model:** {card['claimed_model']}")
    L.append(f"- **Claimed earnings:** {card['claimed_earnings']}")
    L.append(f"- **What AI does:** {card['what_ai_does']}")
    L.append(f"- **Who pays:** {card['who_pays']}")
    L.append(f"- **Selling a course:** {'yes' if card['selling_a_course'] else 'no'}")
    if card.get("link"):
        L.append(f"- **Source:** {card['link']} ({card.get('creator') or 'unknown'}, {card.get('views') or '?'} views)")
    L.append("")
    for role, title in (("researcher", "Market research"), ("sceptic", "Sceptic"), ("economist", "Build and economics")):
        if role in research:
            L.append(f"## {title}")
            L.append(research[role]["summary"])
            L.append("")
    L.append("## Evidence")
    for e in v["evidence"]:
        if e.get("kind") == "number":
            L.append(f"- **{e['id']}** {e['name']}: {e['low']:g} to {e['high']:g} {e['unit']} "
                     f"({e['confidence']}) [source]({e['source_url']})")
        else:
            L.append(f"- **{e['id']}** {e['claim']} ({e['strength']}) [source]({e['source_url']})")
    L.append("")
    L.append(f"_{v['unsourced_dropped']} unsourced claims were dropped before judging._")
    text = "\n".join(L) + "\n"
    (idea_dir(card["id"]) / "report.md").write_text(text)
    return text
