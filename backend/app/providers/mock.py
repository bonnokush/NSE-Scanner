from __future__ import annotations

import asyncio
import contextlib
import random
from datetime import datetime, timedelta

from app.config import IST, now_ist
from app.engine.candle_builder import CandleAggregator, floor_minute_ist
from app.instruments.fundamentals import MarketCapLookup
from app.models import Candle, ProviderId, ProviderStatus
from app.providers.base import MarketDataProvider

CORE_NSE_SYMBOLS = [
    ("RELIANCE", 2520.0, 1_795_894.0, 0.10), ("TCS", 3980.0, 1_440_200.0, 0.10),
    ("HDFCBANK", 1685.0, 1_285_000.0, 0.10), ("INFY", 1840.0, 765_400.0, 0.10),
    ("ICICIBANK", 1295.0, 912_000.0, 0.10), ("SBIN", 825.0, 738_000.0, 0.10),
    ("ITC", 478.0, 598_000.0, 0.10), ("LT", 3610.0, 496_000.0, 0.10),
    ("AXISBANK", 1165.0, 360_000.0, 0.10), ("MARUTI", 11850.0, 372_000.0, 0.10),
    ("SUNPHARMA", 1790.0, 429_000.0, 0.10), ("WIPRO", 565.0, 296_000.0, 0.10),
    ("BAJFINANCE", 6890.0, 427_000.0, 0.10), ("TITAN", 3420.0, 304_000.0, 0.10),
    ("ADANIPORTS", 1340.0, 289_000.0, 0.10), ("COALINDIA", 432.0, 266_000.0, 0.10),
    ("TATACHEM", 1048.0, 17_810.0, 0.20), ("KPITTECH", 1425.0, 38_420.0, 0.20),
    ("CDSL", 1695.0, 35_210.0, 0.20), ("TRENT", 6410.0, 228_000.0, 0.10),
    ("BEL", 298.0, 218_000.0, 0.10), ("HAL", 4390.0, 293_000.0, 0.10),
    ("DIXON", 14920.0, 89_500.0, 0.10), ("PERSISTENT", 5840.0, 90_800.0, 0.10),
    ("POLYCAB", 6720.0, 101_000.0, 0.10), ("MCX", 5980.0, 30_500.0, 0.20),
    ("BSE", 4610.0, 62_400.0, 0.20), ("IRCTC", 815.0, 65_200.0, 0.10),
    ("SUZLON", 64.5, 87_900.0, 0.05), ("NHPC", 84.2, 84_600.0, 0.10),
    ("ZOMATO", 268.0, 241_000.0, 0.10), ("PAYTM", 895.0, 56_900.0, 0.05),
]


def _build_mock_universe(total: int = 2248) -> list[tuple[str, float, float, float]]:
    rng = random.Random(42)
    universe = list(CORE_NSE_SYMBOLS)
    prefixes = ["INDO", "BHARAT", "SHRI", "MAHA", "SURYA", "ZEN", "APEX", "NAV", "KAVERI", "DECCAN", "ORIENT", "PRIME"]
    suffixes = ["IND", "TECH", "CHEM", "PHARMA", "AUTO", "FIN", "STEEL", "POWER", "TEXT", "AGRO", "INFRA", "CAST"]
    idx = 1
    seen = {s for s, _, _, _ in universe}
    while len(universe) < total:
        p = prefixes[idx % len(prefixes)]
        s = suffixes[(idx // len(prefixes)) % len(suffixes)]
        sym = f"{p}{s}{idx}"
        if sym not in seen:
            seen.add(sym)
            px = round(rng.uniform(45.0, 4200.0), 2)
            # Mix small-cap (<10,000 Cr) and mid/large-cap (>=10,000 Cr) + 5%/10%/20% bands
            mcap_cr = round(rng.uniform(11_000.0, 65_000.0), 2) if idx % 3 == 0 else round(rng.uniform(850.0, 9_500.0), 2)
            band = rng.choice([0.05, 0.10, 0.20])
            universe.append((sym, px, mcap_cr, band))
        idx += 1
    return universe


class MockProvider(MarketDataProvider):
    """Built-in NSE EQ live simulator that works 24/7 with no credentials."""

    provider_id = ProviderId.MOCK

    def __init__(self, aggregator: CandleAggregator, market_caps: MarketCapLookup | None = None) -> None:
        super().__init__(aggregator)
        self._market_caps = market_caps or MarketCapLookup()
        self._universe = _build_mock_universe(2248)
        self._connected = False
        self._task: asyncio.Task[None] | None = None
        self._rng = random.Random()
        self._prices: dict[str, float] = {sym: px for sym, px, _, _ in self._universe}
        self._red_targets: set[str] = {"TATACHEM", "KPITTECH", "CDSL"}

    async def connect(self) -> None:
        await self.disconnect()
        self._aggregator.reset()
        self._aggregator.enforce_market_hours = False
        self._seed_metadata()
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

    def _seed_metadata(self) -> None:
        caps: dict[str, float] = {}
        for sym, px, mcap_cr, band in self._universe:
            caps[sym] = mcap_cr
            self._aggregator.update_circuit(
                sym,
                prev_close=px,
                lower_circuit=round(px * (1.0 - band), 2),
                upper_circuit=round(px * (1.0 + band), 2),
            )
        self._market_caps.set_many(caps)

    def _seed_initial_bars(self) -> None:
        now = now_ist()
        cur_min = floor_minute_ist(now)
        for offset in (4, 3, 2, 1):
            bar_min = cur_min - timedelta(minutes=offset)
            for sym, _base_px, _mcap, _band in self._universe:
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
        eligible = [sym for sym, _px, mcap, band in self._universe[:180] if mcap >= 10_000.0 and band >= 0.10]
        while self._connected:
            await asyncio.sleep(2.0)
            ts = now_ist()
            cur_minute = floor_minute_ist(ts)
            if cur_minute > last_minute:
                if eligible:
                    self._red_targets = set(self._rng.sample(eligible, k=min(len(eligible), self._rng.randint(2, 5))))
                last_minute = cur_minute

            active_batch = list(self._red_targets) + [
                sym for sym, _px, _m, _b in self._rng.sample(self._universe, k=180)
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
