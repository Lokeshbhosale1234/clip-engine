"""JSON state in data/state.json, committed back by the workflows.

Clip status flow: pending -> approved -> posted | rejected | failed
"""
import json
import uuid

from .config import DATA, now_iso

STATE_FILE = DATA / "state.json"
DEFAULT = {"telegram_offset": 0, "paused": False, "seen_sources": [], "clips": [], "posts": []}


def load() -> dict:
    if STATE_FILE.exists():
        s = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        for k, v in DEFAULT.items():
            s.setdefault(k, json.loads(json.dumps(v)))
        return s
    return json.loads(json.dumps(DEFAULT))


def save(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_FILE)


def new_clip(campaign: str, source: dict, moment: dict) -> dict:
    return {
        "id": uuid.uuid4().hex[:8], "created_at": now_iso(), "status": "pending",
        "campaign": campaign, "source": source, "moment": moment,
        "telegram_message_id": None, "file_message_id": None,
        "links": {}, "posted_at": None, "errors": [],
    }


def find(state: dict, cid: str):
    return next((c for c in state["clips"] if c["id"] == cid), None)
