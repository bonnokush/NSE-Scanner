from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

import httpx

from app.config import CACHE_DIR, IST


class MarketCapLookup:
    """Fetches and daily-caches NSE equity Market Cap (in INR Crores) via pure httpx."""

    def __init__(self, cache_path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._cache_path = cache_path or (CACHE_DIR / "market_caps.json")
        self._cache_date: str | None = None
        self._caps_cr: dict[str, float] = {}
        self._load_cache()

    def _today_str(self) -> str:
        return datetime.now(tz=IST).date().isoformat()

    def _load_cache(self) -> None:
        today = self._today_str()
        if not self._cache_path.exists():
            self._cache_date = today
            return
        try:
            payload = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if payload.get("date") == today and isinstance(payload.get("caps_cr"), dict):
                self._cache_date = today
                self._caps_cr = {str(k): float(v) for k, v in payload["caps_cr"].items()}
            else:
                self._cache_date = today
                self._caps_cr = {}
        except Exception:
            self._cache_date = today
            self._caps_cr = {}

    def _save_cache(self) -> None:
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._cache_path.write_text(
                json.dumps({"date": self._today_str(), "caps_cr": self._caps_cr}),
                encoding="utf-8",
            )
        except Exception:
            pass

    def reset(self) -> None:
        with self._lock:
            self._caps_cr.clear()
            self._cache_date = self._today_str()

    def set_many(self, values: dict[str, float]) -> None:
        with self._lock:
            for sym, val in values.items():
                self._caps_cr[sym] = float(val)

    def get(self, symbol: str) -> float | None:
        with self._lock:
            if self._cache_date != self._today_str():
                self._caps_cr.clear()
                self._cache_date = self._today_str()
            return self._caps_cr.get(symbol)

    def ensure_symbols(self, symbols: list[str]) -> None:
        """Batch-fetch missing NSE market caps (in Crores) for candidate symbols only."""
        with self._lock:
            if self._cache_date != self._today_str():
                self._caps_cr.clear()
                self._cache_date = self._today_str()
            missing = [s for s in dict.fromkeys(symbols) if s not in self._caps_cr]
        if not missing:
            return

        fetched: dict[str, float] = {}
        try:
            with httpx.Client(
                headers={"User-Agent": "Mozilla/5.0"},
                follow_redirects=True,
                timeout=12.0,
            ) as client:
                client.get("https://fc.yahoo.com")
                crumb_resp = client.get("https://query1.finance.yahoo.com/v1/test/getcrumb")
                crumb = crumb_resp.text.strip()
                if not crumb:
                    return
                for i in range(0, len(missing), 45):
                    chunk = missing[i : i + 45]
                    yf_syms = ",".join(f"{s}.NS" for s in chunk)
                    resp = client.get(
                        "https://query1.finance.yahoo.com/v7/finance/quote",
                        params={"symbols": yf_syms, "crumb": crumb},
                    )
                    if resp.status_code != 200:
                        continue
                    results = (resp.json().get("quoteResponse") or {}).get("result") or []
                    for item in results:
                        raw_sym = str(item.get("symbol") or "")
                        clean_sym = raw_sym[:-3] if raw_sym.endswith(".NS") else raw_sym
                        mcap_inr = item.get("marketCap")
                        if clean_sym and mcap_inr is not None and float(mcap_inr) > 0:
                            fetched[clean_sym] = round(float(mcap_inr) / 1e7, 2)
        except Exception:
            return

        if fetched:
            with self._lock:
                self._caps_cr.update(fetched)
                self._save_cache()
