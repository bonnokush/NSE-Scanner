from __future__ import annotations

import csv
import gzip
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx

from app.config import CACHE_DIR, IST

ANGEL_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
SHOONYA_MASTER_URL = "https://api.shoonya.com/NSE_symbols.txt.zip"
UPSTOX_MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"


@dataclass(frozen=True)
class NseInstrument:
    symbol: str       # Clean NSE symbol, e.g., RELIANCE
    token: str        # Broker-specific token or instrument_key
    trading_symbol: str


def _is_fresh_today(path: Path) -> bool:
    if not path.exists():
        return False
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=IST).date()
    today = datetime.now(tz=IST).date()
    return mtime == today


async def load_angel_one_nse_eq() -> list[NseInstrument]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / "angel_one_nse_eq.json"
    if _is_fresh_today(cache_file):
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.get(ANGEL_MASTER_URL)
            resp.raise_for_status()
            rows = resp.json()

        raw = []
        for item in rows:
            if item.get("exch_seg") != "NSE":
                continue
            tsym = str(item.get("symbol", ""))
            if not tsym.endswith("-EQ"):
                continue
            token = str(item.get("token", "")).strip()
            if not token:
                continue
            clean_sym = tsym[:-3]
            raw.append({"symbol": clean_sym, "token": token, "trading_symbol": tsym})
        cache_file.write_text(json.dumps(raw), encoding="utf-8")

    return [NseInstrument(**r) for r in raw]


async def load_shoonya_nse_eq() -> list[NseInstrument]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / "shoonya_nse_eq.json"
    if _is_fresh_today(cache_file):
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.get(SHOONYA_MASTER_URL)
            resp.raise_for_status()

        raw = []
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            first_name = zf.namelist()[0]
            text = zf.read(first_name).decode("utf-8", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            for row in reader:
                exch = (row.get("Exchange") or "").strip()
                inst = (row.get("Instrument") or "").strip()
                tsym = (row.get("TradingSymbol") or "").strip()
                sym = (row.get("Symbol") or "").strip()
                token = (row.get("Token") or "").strip()
                if exch != "NSE" or not token:
                    continue
                if inst == "EQ" or tsym.endswith("-EQ"):
                    clean_sym = sym or (tsym[:-3] if tsym.endswith("-EQ") else tsym)
                    raw.append({"symbol": clean_sym, "token": token, "trading_symbol": tsym})
        cache_file.write_text(json.dumps(raw), encoding="utf-8")

    return [NseInstrument(**r) for r in raw]


async def load_upstox_nse_eq() -> list[NseInstrument]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / "upstox_nse_eq.json"
    if _is_fresh_today(cache_file):
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.get(UPSTOX_MASTER_URL)
            resp.raise_for_status()
            data = json.loads(gzip.decompress(resp.content).decode("utf-8"))

        raw = []
        for item in data:
            if item.get("segment") != "NSE_EQ":
                continue
            if item.get("instrument_type") != "EQ":
                continue
            key = str(item.get("instrument_key", "")).strip()
            tsym = str(item.get("trading_symbol", "")).strip()
            if not key or not tsym:
                continue
            raw.append({"symbol": tsym, "token": key, "trading_symbol": tsym})
        cache_file.write_text(json.dumps(raw), encoding="utf-8")

    return [NseInstrument(**r) for r in raw]
