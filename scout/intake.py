"""Turn whatever you sent (reel link, screenshot, note) into an idea card."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import requests

from . import knowledge, llm
from .common import WORK, idea_dir, load_index, log, prompt, settings, write_json

URL_RE = re.compile(r"https?://\S+")
IDEA_TYPES = ["ai-digital", "digital-product", "service", "physical-product"]

CARD_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "type", "summary", "claimed_model", "claimed_earnings", "what_ai_does",
                 "who_pays", "selling_a_course", "keywords", "theme", "duplicate_of", "usable"],
    "properties": {
        "title": {"type": "string"},
        "type": {"type": "string", "enum": IDEA_TYPES},
        "summary": {"type": "string"},
        "claimed_model": {"type": "string"},
        "claimed_earnings": {"type": "string"},
        "what_ai_does": {"type": "string"},
        "who_pays": {"type": "string"},
        "selling_a_course": {"type": "boolean"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "theme": {"type": "string"},
        "duplicate_of": {"type": ["string", "null"]},
        "usable": {"type": "boolean"},
    },
}


# ---- media ------------------------------------------------------------------

def _ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import static_ffmpeg.run as sr  # bundled fallback
    return sr.get_or_fetch_platform_executables_else_raise()[0]


def download(url: str, work: Path) -> tuple[Path | None, dict]:
    """Fetch the video and its metadata with yt-dlp. Returns (video or None, info)."""
    cmd = ["yt-dlp", "--no-playlist", "--write-info-json", "-f", "mp4/best[height<=720]/best",
           "--max-filesize", "200M", "-o", str(work / "video.%(ext)s"), url]
    cookies = os.environ.get("YTDLP_COOKIES_FILE")
    if cookies and Path(cookies).exists():
        cmd[1:1] = ["--cookies", cookies]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    info_files = list(work.glob("video*.info.json"))
    info = json.loads(info_files[0].read_text()) if info_files else {}
    videos = [p for p in work.glob("video.*") if p.suffix in {".mp4", ".webm", ".mkv", ".mov"}]
    if res.returncode != 0 or not videos:
        log(f"download failed: {res.stderr[-400:]}")
        return None, info
    return videos[0], info


_UA = "Mozilla/5.0"  # a bare UA gets the server-rendered page with the caption
_META_RE = re.compile(r'<meta\s+(?:property|name)="(og:title|og:description|og:image|description)"\s+content="([^"]*)"')


def page_preview(url: str, work: Path) -> tuple[dict, Path | None]:
    """Fallback when the video can't be downloaded: the public caption and cover image."""
    import html
    try:
        r = requests.get(url, headers={"User-Agent": _UA, "Accept-Language": "en-GB,en;q=0.9"}, timeout=20)
        r.raise_for_status()
    except requests.RequestException as e:
        log(f"preview failed: {e}")
        return {}, None
    meta: dict[str, str] = {}
    for k, v in _META_RE.findall(r.text):
        meta.setdefault(k, html.unescape(v))
    info = {"description": meta.get("og:description") or meta.get("description") or "",
            "uploader": (meta.get("og:title") or "").split(" on Instagram")[0] or None}
    cover = None
    if meta.get("og:image"):
        try:
            img = requests.get(meta["og:image"], headers={"User-Agent": _UA}, timeout=20)
            if img.ok and img.headers.get("content-type", "").startswith("image/"):
                cover = work / "cover.jpg"
                cover.write_bytes(img.content)
        except requests.RequestException:
            pass
    return info, cover


def transcribe(video: Path) -> str:
    from faster_whisper import WhisperModel

    import numpy as np

    # Decode with ffmpeg ourselves: faster-whisper's own decoder breaks on some PyAV versions.
    raw = subprocess.run([_ffmpeg(), "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
                          "-ar", "16000", "-f", "s16le", "-"], capture_output=True, timeout=300).stdout
    if not raw:
        return ""
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    model = WhisperModel(settings()["transcribe_model"], device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio, vad_filter=True)
    return " ".join(s.text.strip() for s in segments)[:12000]


def frames(video: Path, work: Path, n: int = 4) -> list[Path]:
    out = work / "frames"
    out.mkdir(exist_ok=True)
    subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-i", str(video), "-vf",
                    "fps=1/4,scale=640:-2", "-frames:v", str(n), str(out / "f%02d.jpg")], check=False)
    return sorted(out.glob("f*.jpg"))[:n]


def telegram_photo(file_id: str, work: Path) -> Path | None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    meta = requests.get(f"https://api.telegram.org/bot{token}/getFile",
                        params={"file_id": file_id}, timeout=30).json()
    path = meta.get("result", {}).get("file_path")
    if not path:
        return None
    data = requests.get(f"https://api.telegram.org/file/bot{token}/{path}", timeout=60).content
    dest = work / f"photo{Path(path).suffix or '.jpg'}"
    dest.write_bytes(data)
    return dest


def _image_block(p: Path) -> dict:
    media = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.standard_b64encode(p.read_bytes()).decode()}}


# ---- card -------------------------------------------------------------------

def build_card(idea_id: str, message: dict) -> dict:
    """message: {text, photo_file_id?, source?}. Writes ideas/<id>/card.json."""
    work = WORK / idea_id
    work.mkdir(parents=True, exist_ok=True)
    text = (message.get("text") or "").strip()
    url = (URL_RE.search(text) or [None])[0] if text else None
    images: list[Path] = []
    transcript, info = "", {}

    if url:
        video, info = download(url, work)
        if video:
            try:
                transcript = transcribe(video)
            except Exception as e:  # never lose the idea over a transcription problem
                log(f"transcribe failed: {e}")
            try:
                images = frames(video, work)
            except Exception as e:
                log(f"frames failed: {e}")
        if not info.get("description"):
            preview, cover = page_preview(url, work)
            info = {**preview, **{k: v for k, v in info.items() if v}}
            if cover and not images:
                images = [cover]
    if message.get("photo_file_id"):
        p = telegram_photo(message["photo_file_id"], work)
        if p:
            images.append(p)

    material = {
        "your_note": text,
        "link": url,
        "caption": (info.get("description") or "")[:4000],
        "creator": info.get("uploader") or info.get("channel"),
        "views": info.get("view_count"),
        "likes": info.get("like_count"),
        "posted": info.get("upload_date"),
        "transcript": transcript,
        "video_downloaded": bool(transcript),
    }
    past = [{"id": i["id"], "title": i.get("title"), "theme": i.get("theme"), "verdict": i.get("verdict")}
            for i in load_index()[-150:]]
    content = [_image_block(p) for p in images[:5]]
    content.append({"type": "text", "text":
                    "MATERIAL\n" + json.dumps(material, ensure_ascii=False, indent=1)
                    + "\n\nPAST IDEAS (for duplicate_of)\n" + json.dumps(past, ensure_ascii=False)
                    + "\n\nKNOWN THEMES\n" + json.dumps(knowledge.theme_names(), ensure_ascii=False)})

    card, _ = llm.run("intake", prompt("intake"), content, CARD_SCHEMA, idea_id, "assess:intake",
                      max_tokens=4000)
    card.update({"id": idea_id, "source": message.get("source", "telegram"), "link": url,
                 "creator": material["creator"], "views": material["views"],
                 "video_downloaded": material["video_downloaded"]})
    if card.get("duplicate_of"):
        card["duplicate_of"] = str(card["duplicate_of"]).lstrip("#").zfill(3)
    write_json(idea_dir(idea_id) / "card.json", card)
    (idea_dir(idea_id) / "material.json").write_text(json.dumps(material, ensure_ascii=False, indent=1))
    return card
