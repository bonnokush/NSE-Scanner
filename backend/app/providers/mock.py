from __future__ import annotations

import asyncio
import contextlib
import random
from datetime import datetime, timedelta

from app.config import IST, now_ist
from app.engine.candle_builder import CandleAggregator, floor_minute_ist
from app.models import Candle, ProviderId, ProviderStatus
from app.providers.base import MarketDataProvider

CORE_NSE_SYMBOLS = [
    ("RELIANCE", 2520.0), ("TCS", 3980.0), ("HDFCBANK", 1685.0), ("INFY", 1840.0),
    ("ICICIBANK", 1295.0), ("SBIN", 825.0), ("ITC", 478.0), ("LT", 3610.0),
    ("AXISBANK", 1165.0), ("MARUTI", 11850.0), ("SUNPHARMA", 1790.0), ("WIPRO", 565.0),
    ("BAJFINANCE", 6890.0), ("TITAN", 3420.0), ("ADANIPORTS", 1340.0), ("COALINDIA", 432.0),
    ("TATACHEM", 1048.0), ("KPITTECH", 1425.0), ("CDSL", 1695.0), ("TRENT", 6410.0),
    ("BEL", 298.0), ("HAL", 4390.0), ("DIXON", 14920.0), ("PERSISTENT", 5840.0),
    ("POLYCAB", 6720.0), ("MCX", 5980.0), ("BSE", 4610.0), ("IRCTC", 815.0),
    ("SUZLON", 64.5), ("NHPC", 84.2), ("ZOMATO", 268.0), ("PAYTM", 895.0),
]


def _build_mock_universe(total: int = 2248) -> list[tuple[str, float]]:
    rng = random.Random(42)
    universe = list(CORE_NSE_SYMBOLS)
    prefixes = ["INDO", "BHARAT", "SHRI", "MAHA", "SURYA", "ZEN", "APEX", "NAV", "KAVERI", "DECCAN", "ORIENT", "PRIME"]
    suffixes = ["IND", "TECH", "CHEM", "PHARMA", "AUTO", "FIN", "STEEL", "POWER", "TEXT", "AGRO", "INFRA", "CAST"]
    idx = 1
    seen = {s for s, _ in universe}
    while len(universe) < total:
        p = prefixes[idx % len(prefixes)]
        s = suffixes[(idx // len(prefixes)) % len(suffixes)]
        sym = f"{p}{s}{idx}"
        if sym not in seen:
            seen.add(sym)
            universe.append((sym, round(rng.uniform(45.0, 4200.0), 2)))
        idx += 1
    return universe


class MockProvider(MarketDataProvider):
    """Built-in NSE EQ live simulator that works 24/7 with no credentials."""

    provider_id = ProviderId.MOCK

    def __init__(self, aggregator: CandleAggregator) -> None:
        super().__init__(aggregator)
        self._universe = _build_mock_universe(2248)
        self._connected = False
        self._task: asyncio.Task[None] | None = None
        self._rng = random.Random()
        self._prices: dict[str, float] = {sym: px for sym, px in self._universe}
        self._red_targets: set[str] = {"TATACHEM", "KPITTECH", "CDSL"}

    async def connect(self) -> None:
        await self.disconnect()
        self._aggregator.reset()
        # Allow mock simulation outside NSE market hours so the app is testable 24/7
        self._aggregator.enforce_market_hours = False
        self._seed_initial_bars()
        self._connected = True
        self._task = asyncio.create_task(self._run_loop())

    async def disconnect(self) -> None:
        self._connected = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def _seed_initial_bars(self) -> None:
        now = now_ist()
        cur_min = floor_minute_ist(now)
        # Seed last 4 completed minutes so matches appear immediately upon launch
        for offset in (4, 3, 2, 1):
            bar_min = cur_min - timedelta(minutes=offset)
            for sym, base_px in self._universe:
                px = self._prices[sym]
                if sym in self._red_targets and offset <= 3:
                    o = round(px, 2)
                    c = round(max(1.0, o * (1.0 - self._rng.uniform(0.0012, 0.0035))), 2)
                    vol = self._rng.randint(8_000, 68_000)
                else:
                    is_red = self._rng.random() < 0.45
                    delta = self._rng.uniform(0.0005, 0.004)
                    o = round(px, 2)
                    c = round(max(1.0, o * (1.0 - delta if is_red else 1.0 + delta)), 2)
                    # Mix <100k and >=100k volumes
                    vol = self._rng.randint(12_000, 220_000)

                hi = round(max(o, c) * (1.0 + self._rng.uniform(0.0002, 0.0015)), 2)
                lo = round(min(o, c) * (1.0 - self._rng.uniform(0.0002, 0.0015)), 2)
                self._prices[sym] = c
                self._aggregator.upsert_bar(
                    sym,
                    Candle(
                        minute_start=bar_min,
                        open=o,
                        high=hi,
                        low=lo,
                        close=c,
                        volume=vol,
                        partial=False,
                    ),
                    ltp=c,
                )

    async def _run_loop(self) -> None:
        last_minute = floor_minute_ist(now_ist())
        while self._connected:
            await asyncio.sleep(2.0)
            ts = now_ist()
            cur_minute = floor_minute_ist(ts)
            if cur_minute > last_minute:
                # Rotate a small random subset of symbols into clean 3-red-candle targets
                candidates = [sym for sym, _ in self._universe[:120]]
                self._red_targets = set(self._rng.sample(candidates, k=self._rng.randint(2, 5)))
                last_minute = cur_minute

            # Emit ticks for a slice of symbols plus current red targets
            active_batch = list(self._red_targets) + [
                sym for sym, _ in self._rng.sample(self._universe, k=180)
            ]
            for sym in active_batch:
                prev = self._prices[sym]
                if sym in self._red_targets:
                    nxt = round(max(1.0, prev * (1.0 - self._rng.uniform(0.0002, 0.0010))), 2)
                    tvol = self._rng.randint(400, 3_500)
                else:
                    move = self._rng.uniform(-0.0018, 0.0018)
                    nxt = round(max(1.0, prev * (1.0 + move)), 2)
                    tvol = self._rng.randint(800, 14_000)
                self._prices[sym] = nxt
                self._aggregator.on_tick(sym, nxt, ts, tick_volume=tvol)

    def status(self) -> ProviderStatus:
        return ProviderStatus(
            provider=self.provider_id,
            connected=self._connected,
            universe_total=len(self._universe),
            universe_subscribed=len(self._universe) if self._connected else 0,
            universe_cap_note="Simulated NSE EQ stream (runs 24/7 for testing)",
            last_tick_at=self._aggregator.last_tick_at(),
            warmup_minutes_remaining=0,
        )
