from __future__ import annotations

import json
import sys
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN_TIME = time(9, 15, 0)
MARKET_CLOSE_TIME = time(15, 30, 0)

IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    _BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    _USER_DATA_DIR = Path.home() / ".nse-scanner"
    _USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    BASE_DIR = _USER_DATA_DIR
    CACHE_DIR = _USER_DATA_DIR / "cache"
    CREDS_FILE = _USER_DATA_DIR / "local_creds.json"
    FRONTEND_DIST_DIR = _BUNDLE_DIR / "frontend" / "dist"
else:
    BASE_DIR = Path(__file__).resolve().parents[2]
    CACHE_DIR = BASE_DIR / "backend" / ".cache"
    CREDS_FILE = BASE_DIR / ".local_creds.json"
    FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

VOLUME_THRESHOLD = 100_000
REQUIRED_RED_CANDLES = 3
MIN_MARKET_CAP_CR = 10_000.0
MIN_CIRCUIT_PCT = 9.75  # 10% circuit band with NSE ₹0.05 tick-rounding tolerance


def now_ist() -> datetime:
    return datetime.now(tz=IST)


def is_nse_market_open(dt: datetime | None = None) -> bool:
    current = (dt or now_ist()).astimezone(IST)
    if current.weekday() >= 5:  # Saturday / Sunday
        return False
    t = current.time()
    return MARKET_OPEN_TIME <= t < MARKET_CLOSE_TIME


def load_saved_credentials() -> dict[str, Any]:
    if not CREDS_FILE.exists():
        return {}
    try:
        return json.loads(CREDS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_credentials(data: dict[str, Any]) -> None:
    CREDS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def clear_saved_credentials(provider: str | None = None) -> None:
    if not CREDS_FILE.exists():
        return
    if provider is None:
        CREDS_FILE.unlink(missing_ok=True)
        return
    existing = load_saved_credentials()
    existing.pop(provider, None)
    if existing:
        save_credentials(existing)
    else:
        CREDS_FILE.unlink(missing_ok=True)
