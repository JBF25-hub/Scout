"""Offline tests: no API calls. Run with `pytest -q`."""
from __future__ import annotations

import importlib
import json
import shutil
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent


@pytest.fixture()
def scout(tmp_path, monkeypatch):
    """A fresh copy of the repo state in a temp folder, with modules reloaded against it."""
    for d in ("config", "agents"):
        shutil.copytree(SRC / d, tmp_path / d)
    for d in ("ideas", "knowledge", "data"):
        (tmp_path / d).mkdir()
    monkeypatch.setenv("SCOUT_ROOT", str(tmp_path))
    monkeypatch.setenv("SCOUT_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SCOUT_RUN_NUMBER", raising=False)
    import scout.common
    importlib.reload(scout.common)
    mods = {}
    for name in ("ledger", "llm", "knowledge", "intake", "agents", "judge", "report", "notify", "main", "merge"):
        mods[name] = importlib.reload(importlib.import_module(f"scout.{name}"))
    mods["common"] = scout.common
    return mods


# ---- ledger -----------------------------------------------------------------

def test_ledger_blocks_monthly_cap(scout):
    led = scout["ledger"]
    led.record("001", "assess:x", "m", 39.9)
    with pytest.raises(led.CapReached):
        led.check("002")


def test_ledger_blocks_per_idea_cap(scout):
    led = scout["ledger"]
    led.record("001", "assess:researcher", "m", 2.4)
    with pytest.raises(led.CapReached):
        led.check("001")
    led.check("002")  # other ideas unaffected


# ---- judge rules --------------------------------------------------------------

def _raw(score=8, hours=2, kill=False):
    rubric = scout_rubric()
    return {
        "kill_checks": [{"rule_id": "course_seller", "hit": kill, "reason": "x"}],
        "scores": {k: {"score": score, "why": "w", "evidence_ids": ["E1"]} for k in rubric},
        "one_liner": "o", "best_angle": "a",
        "build_cost_gbp": {"low": 50, "high": 200}, "monthly_upside_gbp": {"low": 100, "high": 600},
        "weekly_hours": {"low": hours, "high": hours + 1}, "months_to_first_sale": {"low": 1, "high": 2},
        "confidence": "medium", "what_would_change_my_mind": "m", "next_step": "n",
    }


def scout_rubric():
    import yaml
    return yaml.safe_load((SRC / "config/settings.yaml").read_text())["rubric"]


EVID = [{"id": "E1", "claim": "c", "source_url": "https://a.com/x", "strength": "strong"}]


def test_kill_rule_forces_kill(scout):
    v = scout["judge"].apply_rules(_raw(score=9, kill=True), EVID, {})
    assert v["verdict"] == "Kill"


def test_high_score_is_prototype(scout):
    v = scout["judge"].apply_rules(_raw(score=8), EVID, {})
    assert v["score"] == 80 and v["verdict"] == "Prototype"


def test_unsourced_scores_are_capped(scout):
    raw = _raw(score=9)
    v = scout["judge"].apply_rules(raw, [], {})  # E1 not in verified evidence
    assert all(s["score"] == 3 for s in v["scores"].values())
    assert v["verdict"] == "Kill"


def test_too_many_hours_kills(scout):
    v = scout["judge"].apply_rules(_raw(score=9, hours=8), EVID, {})
    assert v["verdict"] == "Kill" and v["kill_hits"][0]["rule_id"] == "your_time"


def test_unseen_sources_dropped(scout):
    research = {"researcher": {
        "findings": [{"claim": "real", "source_url": "https://www.etsy.com/listing/1/", "strength": "strong"},
                     {"claim": "made up", "source_url": "https://fake.com/a", "strength": "strong"}],
        "numbers": [], "summary": "", "gaps": []}}
    ev, dropped = scout["judge"].verified_evidence(research, {"https://etsy.com/listing/1"})
    assert [e["claim"] for e in ev] == ["real"] and dropped == 1


# ---- knowledge -------------------------------------------------------------

def test_graveyard_and_mentions(scout):
    k = scout["knowledge"]
    card = {"id": "001", "title": "t", "theme": "ai clip channels", "type": "ai-digital", "source": "telegram"}
    k.add_to_graveyard(card, "saturated")
    assert k.graveyard_hit({"theme": "ai clip channels", "type": "ai-digital"})["id"] == "001"
    k.record_mention(card)
    k.record_mention(card)
    themes = json.loads((scout["common"].KNOWLEDGE / "themes.json").read_text())
    assert len(themes["ai clip channels"]["dates"]) == 2
    sat = json.loads((scout["common"].KNOWLEDGE / "saturation.json").read_text())
    assert sat["ai clip channels"]["last_30"] == 2


def test_merge_union(scout):
    m = scout["merge"]
    a = [{"id": "001", "status": "assessing"}, {"id": "002", "x": 1}]
    b = [{"id": "001", "status": "assessed", "score": 50}, {"id": "003"}]
    out = m.merge_json(a, b)
    assert [i["id"] for i in out] == ["001", "002", "003"] and out[0]["score"] == 50
    assert m.merge_json({"t": {"dates": ["a"]}}, {"t": {"dates": ["b"]}}) == {"t": {"dates": ["a", "b"]}}
    csv_out = m.merge_csv("h\n1\n3\n", "h\n2\n3\n")
    assert csv_out == "h\n1\n2\n3\n"


# ---- end to end with a fake model -------------------------------------------------

def _fake_run(role, system, user, schema, idea_id, kind, **kw):
    url = "https://www.reddit.com/r/smallbusiness/abc"
    if role == "intake":
        return ({"title": "AI menu translation for takeaways", "type": "ai-digital",
                 "summary": "s", "claimed_model": "m", "claimed_earnings": "£3k/mo",
                 "what_ai_does": "translates", "who_pays": "takeaway owners",
                 "selling_a_course": False, "keywords": ["menu"], "theme": "menu translation",
                 "duplicate_of": None, "usable": True}, set())
    if role in ("researcher", "sceptic", "economist"):
        return ({"summary": f"{role} summary", "findings": [
            {"claim": f"{role} claim", "source_url": url, "strength": "strong"},
            {"claim": "invented", "source_url": "https://nowhere.example/x", "strength": "strong"}],
            "numbers": [], "gaps": [{"gap": "no UK tool", "evidence_url": url}]}, {url})
    if role == "judge":
        raw = _raw(score=8)
        return raw, set()
    if role == "theme":
        return ({"theme": "menu translation", "theme_is_new": True,
                 "gaps": [{"gap": "no UK tool", "evidence_url": url}],
                 "good": ["trade forums show demand"], "bad": [], "ugly": []}, set())
    raise AssertionError(role)


def test_assess_end_to_end(scout, monkeypatch):
    sent = []
    monkeypatch.setattr(scout["llm"], "run", _fake_run)
    monkeypatch.setattr(scout["main"], "send", lambda t, r=None: sent.append(t))
    monkeypatch.setattr(scout["notify"], "send", lambda t, r=None: sent.append(t))
    idea_id = scout["main"].assess({"text": "a note about menu translation", "source": "telegram"})
    c = scout["common"]
    entry = c.get_index(idea_id)
    assert entry["verdict"] == "Prototype" and entry["score"] == 80
    report = (c.IDEAS / idea_id / "report.md").read_text()
    assert "1 unsourced" not in report and "3 unsourced claims were dropped" in report
    assert "Prototype" in sent[-1]
    assert (c.WORK / "followups.txt").read_text().strip() == f"demo {idea_id}"
    gaps = json.loads((c.KNOWLEDGE / "gaps.json").read_text())
    assert gaps[0]["gap"] == "no UK tool"

    # Same idea again: flagged as duplicate, no new research
    def dup_run(role, *a, **kw):
        if role != "intake":
            raise AssertionError("should not research a duplicate")
        card, s = _fake_run(role, *a, **kw)
        return {**card, "duplicate_of": idea_id}, s
    monkeypatch.setattr(scout["llm"], "run", dup_run)
    second = scout["main"].assess({"text": "same again", "source": "telegram"})
    assert c.get_index(second)["status"] == "duplicate"
    themes = json.loads((c.KNOWLEDGE / "themes.json").read_text())
    assert len(themes["menu translation"]["dates"]) == 2


def test_physical_runs_in_shadow(scout, monkeypatch):
    def phys(role, *a, **kw):
        out, s = _fake_run(role, *a, **kw)
        if role == "intake":
            out = {**out, "type": "physical-product", "theme": "dog cooling mats"}
        return out, s
    sent = []
    monkeypatch.setattr(scout["llm"], "run", phys)
    monkeypatch.setattr(scout["main"], "send", lambda t, r=None: sent.append(t))
    idea_id = scout["main"].assess({"text": "dog cooling mats", "source": "telegram"})
    entry = scout["common"].get_index(idea_id)
    assert entry["shadow"] is True and "shadow mode" in sent[-1]
    assert not (scout["common"].WORK / "followups.txt").exists()  # no demo in shadow mode


def test_commands(scout, monkeypatch):
    sent = []
    monkeypatch.setattr(scout["main"], "send", lambda t, r=None: sent.append(t))
    c = scout["common"]
    c.upsert_index({"id": "007", "title": "Thing", "verdict": "Watch", "score": 55, "type": "service"})
    scout["main"].command({"text": "/kill 7"})
    assert c.get_index("007")["status"] == "killed"
    assert scout["knowledge"].graveyard_hit({"duplicate_of": "007"})
    scout["main"].command({"text": "/list"})
    assert "#007" in sent[-1]
    scout["main"].command({"text": "/budget"})
    assert "$0.00 of $14" in sent[-1]


def test_ask(scout, monkeypatch):
    sent, calls = [], []
    monkeypatch.setattr(scout["main"], "send", lambda t, r=None: sent.append(t))

    def fake(role, system, user, schema, idea_id, kind, **kw):
        calls.append((role, idea_id, user))
        return {"answer": "Price is the problem <see E2>."}, set()
    monkeypatch.setattr(scout["llm"], "run", fake)
    c = scout["common"]
    c.upsert_index({"id": "005", "title": "Blueprint", "verdict": "Kill", "score": 36})
    c.idea_dir("005").mkdir(parents=True, exist_ok=True)
    (c.idea_dir("005") / "report.md").write_text("# #005 Blueprint\nKill")

    scout["main"].command({"text": "/ask 5 what would make this work?", "message_id": 9})
    assert calls[-1][:2] == ("ask", "005") and "what would make this work?" in calls[-1][2]
    assert "&lt;see E2&gt;" in sent[-1]  # escaped for Telegram HTML
    scout["main"].command({"text": "/ask why so low?"})  # no id: latest verdict
    assert calls[-1][1] == "005" and "Q: what would make this work?" in calls[-1][2]  # history passed
    scout["main"].command({"text": "/ask 9 anything"})
    assert "No finished report" in sent[-1]
