"""One wrapper for every Claude call: budget check, web tools, structured JSON, cost logging.

Returns the parsed JSON plus every URL the model actually saw through web search or fetch,
so the judge can drop claims whose source was never opened.
"""
from __future__ import annotations

import json

import anthropic

from . import ledger
from .common import log, settings

_client: anthropic.Anthropic | None = None

FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}  # server-side refusal fallback


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=3)
    return _client


class AgentError(Exception):
    pass


def web_tools(searches: int, fetches: int) -> list[dict]:
    # Basic versions on purpose: the newer ones filter results inside a code sandbox, so the
    # URLs never come back as result blocks and the source check would see nothing.
    tools = []
    if searches:
        tools.append({"type": "web_search_20250305", "name": "web_search", "max_uses": searches})
    if fetches:
        tools.append({"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": fetches})
    return tools


def _seen_urls(content) -> set[str]:
    urls: set[str] = set()
    for block in content:
        t = getattr(block, "type", "")
        if t == "web_search_tool_result":
            res = block.content
            if isinstance(res, list):  # errors come back as a single object
                for r in res:
                    u = getattr(r, "url", None)
                    if u:
                        urls.add(u)
        elif t == "web_fetch_tool_result":
            u = getattr(block.content, "url", None)
            if u:
                urls.add(u)
    return urls


def _final_json(content) -> dict:
    texts = [b.text for b in content if getattr(b, "type", "") == "text" and b.text.strip()]
    for candidate in reversed(texts):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    try:
        return json.loads("".join(texts))
    except json.JSONDecodeError as exc:
        raise AgentError(f"no valid JSON in reply: {''.join(texts)[:300]}") from exc


def run(
    role: str,
    system: str,
    user: list | str,
    schema: dict,
    idea_id: str,
    kind: str,
    searches: int = 0,
    fetches: int = 0,
    max_tokens: int = 16000,
    per_idea: bool = True,
) -> tuple[dict, set[str]]:
    """Call the model for `role` and return (json, urls_seen)."""
    cfg = settings()
    model = cfg["models"][role]
    effort = cfg["effort"][role]
    ledger.check(idea_id, per_idea=per_idea)

    messages: list = [{"role": "user", "content": user}]
    params: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    }
    tools = web_tools(searches, fetches)
    if tools:
        params["tools"] = tools
    if model in FALLBACK_MODELS:
        params["betas"] = ["server-side-fallback-2026-07-01"]
        params["fallbacks"] = "default"

    seen: set[str] = set()
    total = 0.0
    content_all: list = []
    for _ in range(6):  # first call plus up to 5 pause_turn resumes
        with client().beta.messages.stream(messages=messages, **params) as stream:
            resp = stream.get_final_message()
        cost = ledger.cost_of(model, resp.usage)
        total += cost
        ledger.record(idea_id, kind, model, cost, role)
        seen |= _seen_urls(resp.content)
        content_all.extend(resp.content)
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        if resp.stop_reason == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise AgentError(f"{role} declined (category {cat})")
        if resp.stop_reason == "max_tokens":
            raise AgentError(f"{role} ran out of output tokens")
        stu = getattr(resp.usage, "server_tool_use", None)
        log(f"{role}: ${total:.3f}, {len(seen)} sources seen, "
            f"{getattr(stu, 'web_search_requests', 0) or 0} searches")
        return _final_json(resp.content), seen
    raise AgentError(f"{role} still paused after 5 resumes")
