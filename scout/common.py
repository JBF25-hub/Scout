"""Shared paths, settings, JSON helpers and idea storage."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("SCOUT_ROOT", Path(__file__).resolve().parent.parent))
CONFIG = ROOT / "config" / "settings.yaml"
AGENTS = ROOT / "agents"
IDEAS = ROOT / "ideas"
INDEX = IDEAS / "index.json"
KNOWLEDGE = ROOT / "knowledge"
DATA = ROOT / "data"
WORK = Path(os.environ.get("SCOUT_WORK_DIR", ROOT / "work"))


def log(msg: str) -> None:
    print(f"[scout] {msg}", flush=True)


def settings() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def read_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=False) + "\n")


def prompt(name: str) -> str:
    return (AGENTS / f"{name}.md").read_text()


# ---- idea index -------------------------------------------------------------

def load_index() -> list[dict]:
    return read_json(INDEX, [])


def save_index(items: list[dict]) -> None:
    write_json(INDEX, items)


_issued: list[str] = []


def next_id() -> str:
    """Unique even when several runs work at once: based on the workflow run number if present."""
    run = os.environ.get("SCOUT_RUN_NUMBER")
    if run:
        base = os.environ.get("SCOUT_ID_PREFIX", "") + f"{int(run):03d}"
        idea_id = base if not _issued else f"{base}{chr(ord('a') + len(_issued) - 1)}"
    else:
        nums = [int(i["id"]) for i in load_index() if str(i.get("id", "")).isdigit()]
        idea_id = f"{(max(nums) + 1) if nums else 1:03d}"
    _issued.append(idea_id)
    return idea_id


def idea_dir(idea_id: str) -> Path:
    d = IDEAS / idea_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def upsert_index(entry: dict) -> None:
    items = load_index()
    for i, item in enumerate(items):
        if item["id"] == entry["id"]:
            items[i] = {**item, **entry}
            break
    else:
        items.append(entry)
    save_index(items)


def get_index(idea_id: str) -> dict | None:
    idea_id = idea_id.lstrip("#")
    idea_id = idea_id.zfill(3) if idea_id.isdigit() else idea_id
    return next((i for i in load_index() if i["id"] == idea_id), None)


def repo_url(path: str) -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    return f"https://github.com/{repo}/blob/main/{path}" if repo else path
