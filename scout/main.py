"""Scout entry point.

python -m scout.main assess --payload event.json   # one idea from Telegram
python -m scout.main assess --text "..."            # one idea by hand
python -m scout.main command --payload event.json   # /go /kill /list /budget /status
python -m scout.main scan                            # weekly niche scan
python -m scout.main digest                          # weekly digest
python -m scout.main demo-start <id> | demo-done <id>
python -m scout.main phase2                          # physical-product go/no-go
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import sys
import traceback

from . import agents, intake, judge, knowledge, ledger, llm, notify, report
from .common import (DATA, KNOWLEDGE, WORK, get_index, idea_dir, load_index, log, next_id, now,
                     prompt, read_json, repo_url, settings, today, upsert_index,
                     write_json)
from .notify import e, send

DECISIONS = DATA / "decisions.csv"


def _flag(name: str, value: str) -> None:
    """Tell the workflow to fire a follow-up event (demo or phase2)."""
    WORK.mkdir(parents=True, exist_ok=True)
    with (WORK / "followups.txt").open("a") as f:
        f.write(f"{name} {value}\n")


def _shadow(card: dict) -> bool:
    return not settings()["types"].get(card["type"], {}).get("enabled", True)


def _recent(idea: dict) -> bool:
    if not idea or not idea.get("assessed"):
        return False
    days = (today() - dt.date.fromisoformat(idea["assessed"][:10])).days
    return days <= settings()["dedupe_days"]


# ---- assess -----------------------------------------------------------------

def assess(message: dict) -> str | None:
    if not settings()["enabled"]:
        log("disabled in settings")
        return None
    idea_id = next_id()
    reply_to = message.get("message_id")
    upsert_index({"id": idea_id, "status": "assessing", "received": now(),
                  "source": message.get("source", "telegram"), "reply_to": reply_to})
    try:
        card = intake.build_card(idea_id, message)
        upsert_index({"id": idea_id, "title": card["title"], "type": card["type"], "theme": card["theme"]})

        if not card["usable"]:
            upsert_index({"id": idea_id, "status": "needs_input"})
            send(f"#{idea_id}: I couldn't read enough from that. Send a screenshot of the reel "
                 "or paste the caption and I'll try again.", reply_to)
            return idea_id

        dup = get_index(card["duplicate_of"]) if card.get("duplicate_of") else None
        if dup and _recent(dup):
            knowledge.record_mention(card)
            upsert_index({"id": idea_id, "status": "duplicate", "duplicate_of": dup["id"]})
            send(f"#{idea_id} is the same idea as <b>#{dup['id']} {e(dup.get('title'))}</b> "
                 f"({dup.get('verdict')}, {dup.get('score')}/100). Counted as another mention, "
                 f"no new spend.\n<a href=\"{repo_url(f'ideas/{dup['id']}/report.md')}\">Report</a>",
                 reply_to)
            return idea_id

        shadow = _shadow(card)
        research, seen = agents.research(card)
        v = judge.judge(card, research, seen)
        knowledge.update(card, v, research)
        write_json(idea_dir(idea_id) / "card.json", card)  # theme may have been normalised
        report.write(card, research, v, shadow)
        spend = ledger.idea_spend(idea_id, "assess")
        upsert_index({"id": idea_id, "status": "shadow" if shadow else "assessed", "assessed": now(),
                      "verdict": v["verdict"], "score": v["score"], "theme": card["theme"],
                      "title": card["title"], "type": card["type"], "cost_usd": round(spend, 3),
                      "one_liner": v["one_liner"], "shadow": shadow})
        send(notify.verdict_message(card, v, shadow) + f"\n<i>Cost ${spend:.2f}</i>", reply_to)

        if v["verdict"] == "Prototype" and not shadow:
            _flag("demo", idea_id)
        if shadow:
            n = sum(1 for i in load_index() if i.get("shadow"))
            target = settings()["types"]["physical-product"]["shadow_target"]
            if n == target:
                _flag("phase2", "run")
        if ledger.over_warning():
            b = settings()["budget"]
            send(f"⚠️ Spend this month ${ledger.month_spend():.2f} of ${b['monthly_cap_usd']}.")
        return idea_id
    except ledger.CapReached as exc:
        upsert_index({"id": idea_id, "status": "paused_budget"})
        send(f"#{idea_id} paused: {e(exc)} Raise the cap in config/settings.yaml or wait for next month.",
             reply_to)
    except Exception as exc:  # report, then fail the run so it shows red in GitHub
        upsert_index({"id": idea_id, "status": "failed", "error": str(exc)[:300]})
        send(f"#{idea_id} failed: {e(str(exc)[:300])}", reply_to)
        traceback.print_exc()
        raise
    return idea_id


# ---- commands from Telegram ------------------------------------------------

def _log_decision(idea_id: str, decision: str) -> None:
    new = not DECISIONS.exists()
    DECISIONS.parent.mkdir(parents=True, exist_ok=True)
    idea = get_index(idea_id) or {}
    with DECISIONS.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "idea_id", "decision", "verdict", "score", "type", "theme"])
        w.writerow([now(), idea_id, decision, idea.get("verdict"), idea.get("score"),
                    idea.get("type"), idea.get("theme")])


def command(msg: dict) -> None:
    text = (msg.get("text") or "").strip()
    parts = text.split()
    cmd = parts[0].split("@")[0].lower() if parts else ""
    arg = parts[1].lstrip("#") if len(parts) > 1 else None
    arg = arg.zfill(3) if arg and arg.isdigit() else arg
    b = settings()["budget"]

    if cmd in ("/go", "/kill"):
        idea = get_index(arg) if arg else None
        if not idea:
            send(f"No idea #{arg or '?'}. Try /list.")
            return
        _log_decision(idea["id"], cmd[1:])
        card = read_json(idea_dir(idea["id"]) / "card.json", {"id": idea["id"]})
        if cmd == "/kill":
            upsert_index({"id": idea["id"], "decision": "kill", "status": "killed"})
            knowledge.add_to_graveyard(card, "You killed it", ["you"])
            send(f"🔴 #{idea['id']} killed and added to the graveyard.")
        else:
            upsert_index({"id": idea["id"], "decision": "go"})
            knowledge.remove_from_graveyard(idea["id"])
            if not (idea_dir(idea["id"]) / "demo" / "RESULT.md").exists():
                _flag("demo", idea["id"])
                send(f"🟢 #{idea['id']} approved. Building the private demo first.")
            else:
                send(f"🟢 #{idea['id']} approved. Next step is in the report. "
                     "Anything public or paid still comes to you first.")
        return

    if cmd == "/list":
        items = [i for i in load_index() if i.get("verdict")][-12:]
        if not items:
            send("Nothing assessed yet.")
            return
        rows = [f"{notify.ICON.get(i['verdict'], '')} #{i['id']} {e(i.get('title'))} · {i['score']}"
                + (" · shadow" if i.get("shadow") else "") for i in reversed(items)]
        send("<b>Latest ideas</b>\n" + "\n".join(rows))
        return

    if cmd == "/budget":
        spent = ledger.month_spend()
        n = sum(1 for i in load_index() if (i.get("assessed") or "").startswith(today().strftime("%Y-%m")))
        send(f"<b>This month</b>\n${spent:.2f} of ${b['monthly_cap_usd']} · {n} ideas assessed")
        return

    if cmd == "/status":
        busy = [i for i in load_index() if i.get("status") in ("assessing", "demo")]
        lines = [f"#{i['id']} {e(i.get('title') or '…')} · {i['status']}" for i in busy] or ["Nothing running."]
        send("<b>Status</b>\n" + "\n".join(lines) + f"\nSpend ${ledger.month_spend():.2f} of ${b['monthly_cap_usd']}")
        return

    if cmd == "/ask":
        ask(text, msg.get("message_id"))
        return

    send("Send me a reel link, screenshot or note to assess it.\n"
         "/ask 014 your question, or reply to a verdict with a question\n"
         "/list latest ideas\n/status what's running\n/budget spend\n/go 014 take it further\n/kill 014 drop it")


ASK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["answer"],
              "properties": {"answer": {"type": "string"}}}


def ask(text: str, reply_to: int | None = None) -> None:
    """/ask [id] question: answer a follow-up about an assessed idea, from its report."""
    rest = text.split(None, 1)[1].strip() if len(text.split(None, 1)) > 1 else ""
    first = rest.split(None, 1)[0].lstrip("#") if rest else ""
    if first.isdigit():
        idea_id = first.zfill(3)
        question = rest.split(None, 1)[1] if len(rest.split(None, 1)) > 1 else ""
    else:  # no id: use the latest idea with a verdict
        done = [i for i in load_index() if i.get("verdict")]
        idea_id, question = (done[-1]["id"] if done else None), rest
    folder = idea_dir(idea_id) if idea_id else None
    if not folder or not (folder / "report.md").exists():
        send(f"No finished report for #{idea_id or '?'}. Try /list.", reply_to)
        return
    if not question.strip():
        send(f"What would you like to know about #{idea_id}? e.g. /ask {idea_id} what would make this work?",
             reply_to)
        return

    chat_file = folder / "chat.md"
    history = chat_file.read_text()[-6000:] if chat_file.exists() else ""
    research = read_json(folder / "research.json", {})
    body = ("REPORT\n" + (folder / "report.md").read_text()
            + "\n\nRESEARCH\n" + json.dumps(research, ensure_ascii=False)[:30000]
            + ("\n\nEARLIER QUESTIONS\n" + history if history else "")
            + "\n\nQUESTION\n" + question.strip())
    w = settings()["web"]
    try:
        out, _ = llm.run("ask", prompt("ask"), body, ASK_SCHEMA, idea_id, f"ask:{idea_id}",
                         searches=w["ask_searches"], fetches=w["ask_fetches"], max_tokens=6000,
                         per_idea=False)
    except ledger.CapReached as exc:
        send(f"⏸ {e(str(exc))}", reply_to)
        return
    except Exception as exc:  # noqa: BLE001
        send(f"Couldn't answer that: {e(str(exc)[:200])}", reply_to)
        raise
    answer = out["answer"].strip()
    with chat_file.open("a") as f:
        f.write(f"\n## {now()[:16].replace('T', ' ')} Q: {question.strip()}\n\n{answer}\n")
    send(f"<b>#{idea_id}</b>\n{e(answer)[:3900]}", reply_to)


# ---- weekly scan -------------------------------------------------------------

SCAN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["ideas"],
    "properties": {"ideas": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["title", "pitch", "evidence_urls"],
        "properties": {"title": {"type": "string"}, "pitch": {"type": "string"},
                       "evidence_urls": {"type": "array", "items": {"type": "string"}}}}}},
}


def scan() -> None:
    w = settings()["web"]
    body = {
        "open_gaps": read_json(KNOWLEDGE / "gaps.json", [])[-25:],
        "themes": read_json(KNOWLEDGE / "themes.json", {}),
        "graveyard": [g["title"] for g in read_json(KNOWLEDGE / "graveyard.json", [])][-40:],
        "physical_enabled": settings()["types"]["physical-product"]["enabled"],
    }
    out, seen = llm.run("scan", prompt("niche-scan") + "\n\n" + prompt("_shared"),
                        json.dumps(body, ensure_ascii=False), SCAN_SCHEMA, "scan", "scan",
                        searches=w["scan_searches"], fetches=w["scan_fetches"], per_idea=False)
    seen_n = {judge.norm(u) for u in seen}
    picked = [i for i in out["ideas"] if any(judge.norm(u) in seen_n for u in i["evidence_urls"])][:3]
    send(f"🔎 Weekly scan found {len(picked)} ideas worth assessing. Verdicts follow.")
    for idea in picked:
        assess({"text": f"{idea['title']}\n\n{idea['pitch']}\n\nEvidence: " + " ".join(idea["evidence_urls"]),
                "source": "scan"})


# ---- weekly digest (no LLM) -----------------------------------------------------

def digest() -> None:
    themes = read_json(KNOWLEDGE / "themes.json", {})
    sat = read_json(KNOWLEDGE / "saturation.json", {})
    gaps = [g for g in read_json(KNOWLEDGE / "gaps.json", []) if g.get("status", "open") == "open"]
    rising = sorted(((k, v) for k, v in themes.items() if knowledge.direction(v["dates"]) == "rising"),
                    key=lambda kv: -len(kv[1]["dates"]))[:5]
    saturated = sorted(((k, v.get("last_30", 0)) for k, v in sat.items() if v.get("last_30", 0) >= 5),
                       key=lambda kv: -kv[1])[:5]
    top = sorted((i for i in load_index() if i.get("score") is not None and i.get("status") != "killed"),
                 key=lambda i: -i["score"])[:5]
    L = [f"<b>Scout weekly · {today():%d %b}</b>", ""]
    L.append("<b>Rising themes</b>")
    L += [f"• {e(k)} ({len(v['dates'])} mentions)" for k, v in rising] or ["• none yet"]
    L += ["", "<b>Open gaps</b>"]
    L += [f"• {e(g['gap'])}" for g in gaps[-5:]] or ["• none yet"]
    L += ["", "<b>Getting crowded</b>"]
    L += [f"• {e(k)} ({n} pushes in 30 days)" for k, n in saturated] or ["• nothing yet"]
    L += ["", "<b>Top 5</b>"]
    L += [f"{notify.ICON.get(i['verdict'], '')} #{i['id']} {e(i['title'])} · {i['score']}" for i in top] or ["none yet"]
    L += ["", f"Spend this month ${ledger.month_spend():.2f} of ${settings()['budget']['monthly_cap_usd']}"]
    send("\n".join(L))


# ---- demo hooks ------------------------------------------------------------

def demo_start(idea_id: str) -> None:
    b = settings()["budget"]
    try:
        ledger.check(idea_id, estimate=b["demo_estimate_usd"], per_idea=False)
    except ledger.CapReached as exc:
        send(f"Demo for #{idea_id} skipped: {e(exc)}")
        sys.exit(1)
    ledger.record(idea_id, "demo", "claude-code-action", b["demo_estimate_usd"], "estimate")
    upsert_index({"id": idea_id, "status": "demo"})


def demo_done(idea_id: str) -> None:
    result = idea_dir(idea_id) / "demo" / "RESULT.md"
    idea = get_index(idea_id) or {}
    upsert_index({"id": idea_id, "status": "demo_done" if result.exists() else "demo_failed"})
    if not result.exists():
        send(f"#{idea_id} demo didn't finish. The run log is in GitHub Actions.")
        return
    first = next((l.strip("# ").strip() for l in result.read_text().splitlines() if l.strip()), "")
    send(f"🛠 <b>#{idea_id} demo ready</b>: {e(idea.get('title'))}\n{e(first)}\n"
         f"<a href=\"{repo_url(f'ideas/{idea_id}/demo/RESULT.md')}\">Results</a>\n"
         f"Reply /go {idea_id} to take it further or /kill {idea_id} to drop it.")


# ---- Phase 2: physical compatibility check -------------------------------------

PHASE2_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["checks", "recommendation", "summary", "data_source_needed"],
    "properties": {
        "checks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["check", "passed", "evidence"],
            "properties": {"check": {"type": "string"}, "passed": {"type": "boolean"},
                           "evidence": {"type": "string"}}}},
        "recommendation": {"type": "string", "enum": ["go", "no-go", "go with a paid data source"]},
        "summary": {"type": "string"},
        "data_source_needed": {"type": "string"},
    },
}


def phase2() -> None:
    shadow = [i for i in load_index() if i.get("shadow")]
    digital = [i for i in load_index() if i.get("score") is not None and not i.get("shadow")][-15:]
    packs = []
    for i in shadow:
        d = idea_dir(i["id"])
        packs.append({"index": i, "verdict": read_json(d / "verdict.json", {}),
                      "research": read_json(d / "research.json", {})})
    costs = [i.get("cost_usd", 0) for i in shadow]
    body = {"shadow_ideas": packs, "digital_for_comparison": digital,
            "cost_per_assessment_usd": costs, "cost_cap_usd": settings()["budget"]["per_idea_cap_usd"]}
    out, _ = llm.run("phase2", prompt("phase2"), json.dumps(body, ensure_ascii=False), PHASE2_SCHEMA,
                     "phase2", "phase2", per_idea=False, max_tokens=8000)
    L = ["# Phase 2: physical products go/no-go", "", f"**Recommendation: {out['recommendation']}**", "",
         out["summary"], "", "| Check | Result | Evidence |", "|---|---|---|"]
    L += [f"| {c['check']} | {'pass' if c['passed'] else 'fail'} | {c['evidence']} |" for c in out["checks"]]
    if out["data_source_needed"]:
        L += ["", f"**Data source needed:** {out['data_source_needed']}"]
    L += ["", "To switch physical ideas on, set `types.physical-product.enabled: true` in config/settings.yaml."]
    (KNOWLEDGE / "phase2-report.md").write_text("\n".join(L) + "\n")
    send(f"📦 <b>Phase 2 report ready</b>: {e(out['recommendation'])}\n{e(out['summary'][:600])}\n"
         f"<a href=\"{repo_url('knowledge/phase2-report.md')}\">Full report</a>\n"
         "Physical ideas stay in shadow mode until you say go.")


# ---- CLI ---------------------------------------------------------------------

def _payload(path: str) -> dict:
    data = json.loads(open(path).read())
    return data.get("client_payload", data)


def cli() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("action")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--payload")
    ap.add_argument("--text")
    a = ap.parse_args()
    if a.action == "assess":
        msg = _payload(a.payload) if a.payload else {"text": a.text or "", "source": "manual"}
        assess(msg)
    elif a.action == "command":
        command(_payload(a.payload))
    elif a.action == "scan":
        scan()
    elif a.action == "digest":
        digest()
    elif a.action == "demo-start":
        demo_start(a.arg)
    elif a.action == "demo-done":
        demo_done(a.arg)
    elif a.action == "phase2":
        phase2()
    else:
        sys.exit(f"unknown action {a.action}")


if __name__ == "__main__":
    cli()
