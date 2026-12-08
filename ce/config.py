import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "out"
FONTS = ROOT / "assets" / "fonts"
IST = timezone(timedelta(hours=5, minutes=30))

with open(ROOT / "config.yaml", encoding="utf-8") as f:
    CFG = yaml.safe_load(f)


def env(name: str, required: bool = True, default: str = "") -> str:
    val = os.environ.get(name, default)
    if required and not val:
        raise RuntimeError(f"Missing environment variable / GitHub secret: {name}")
    return val


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat(timespec="seconds")


def campaigns() -> dict:
    return {k: v for k, v in CFG["campaigns"].items() if v.get("enabled", True)}


OUT.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)
