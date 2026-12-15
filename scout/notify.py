"""Telegram messages. Short, scannable, HTML formatted."""
from __future__ import annotations

import html
import os

import requests

from .common import log, repo_url
from .report import rng

ICON = {"Prototype": "🟢", "Watch": "🟡", "Kill": "🔴"}


def send(text: str, reply_to: int | None = None) -> None:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        log("telegram not configured, message follows:\n" + text)
        return
    payload = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if reply_to:
        payload["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=30)
    if not r.ok:
        log(f"telegram error {r.status_code}: {r.text[:300]}")


def e(s) -> str:
    return html.escape(str(s or ""))


def verdict_message(card: dict, v: dict, shadow: bool = False) -> str:
    head = f"{ICON.get(v['verdict'], '')} <b>#{card['id']} {e(card['title'])}</b>"
    if shadow:
        head += "\n<i>Physical product, shadow mode. Logged for the Phase 2 check.</i>"
    lines = [
        head,
        f"<b>{v['verdict']}</b> · {v['score']}/100 · {v['confidence']} confidence",
        "",
        e(v["one_liner"]),
        "",
        f"<b>Angle:</b> {e(v['best_angle'])}",
        f"<b>Build:</b> {rng(v['build_cost_gbp'], '£')} · <b>Upside:</b> {rng(v['monthly_upside_gbp'], '£')}/mo",
        f"<b>Your time:</b> {rng(v['weekly_hours'], suffix=' hrs/wk')}",
    ]
    if v["kill_hits"]:
        lines.append("<b>Killed by:</b> " + e(", ".join(h["rule_id"] for h in v["kill_hits"])))
    lines += ["", f'<a href="{repo_url(f"ideas/{card["id"]}/report.md")}">Full report</a>']
    if v["verdict"] == "Prototype" and not shadow:
        lines.append("Building a private demo now. I'll message when it's done.")
    return "\n".join(lines)
