from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timedelta

from app.config import IST, MARKET_CLOSE_TIME, MARKET_OPEN_TIME
from app.models import Candle, CircuitInfo


def floor_minute_ist(dt: datetime) -> datetime:
    ist_dt = dt.astimezone(IST)
    return ist_dt.replace(second=0, microsecond=0)


def is_in_session_minute(minute_start: datetime) -> bool:
    t = minute_start.astimezone(IST).time()
    return MARKET_OPEN_TIME <= t < MARKET_CLOSE_TIME


class CandleAggregator:
    """Thread-safe in-memory 1-minute OHLCV candle builder per symbol."""

    def __init__(self, max_bars_per_symbol: int = 12, enforce_market_hours: bool = True) -> None:
        self._lock = threading.RLock()
        self._max_bars = max_bars_per_symbol
        self._enforce_market_hours = enforce_market_hours
        self._bars: dict[str, deque[Candle]] = {}
        self._ltp: dict[str, float] = {}
        self._bar_start_cum_vol: dict[str, int] = {}
        self._last_cum_vol: dict[str, int] = {}
        self._circuits: dict[str, CircuitInfo] = {}
        self._last_tick_at: datetime | None = None

    @property
    def enforce_market_hours(self) -> bool:
        return self._enforce_market_hours

    @enforce_market_hours.setter
    def enforce_market_hours(self, value: bool) -> None:
        with self._lock:
            self._enforce_market_hours = value

    def reset(self) -> None:
        with self._lock:
            self._bars.clear()
            self._ltp.clear()
            self._bar_start_cum_vol.clear()
            self._last_cum_vol.clear()
            self._circuits.clear()
            self._last_tick_at = None

    def update_circuit(
        self,
        symbol: str,
        prev_close: float,
        lower_circuit: float,
        upper_circuit: float,
    ) -> None:
        if prev_close <= 0 or lower_circuit <= 0 or upper_circuit <= 0:
            return
        lower_pct = round(((prev_close - lower_circuit) / prev_close) * 100.0, 2)
        upper_pct = round(((upper_circuit - prev_close) / prev_close) * 100.0, 2)
        with self._lock:
            self._circuits[symbol] = CircuitInfo(
                prev_close=prev_close,
                lower_circuit=lower_circuit,
                upper_circuit=upper_circuit,
                lower_pct=lower_pct,
                upper_pct=upper_pct,
            )

    def get_circuit(self, symbol: str) -> CircuitInfo | None:
        with self._lock:
            return self._circuits.get(symbol)

    def last_tick_at(self) -> datetime | None:
        with self._lock:
            return self._last_tick_at

    def tracked_symbol_count(self) -> int:
        with self._lock:
            return len(self._bars)

    def get_ltp(self, symbol: str) -> float | None:
        with self._lock:
            return self._ltp.get(symbol)

    def on_tick(
        self,
        symbol: str,
        ltp: float,
        timestamp: datetime,
        cum_volume: int | None = None,
        tick_volume: int | None = None,
    ) -> None:
        if ltp <= 0:
            return
        ist_ts = timestamp.astimezone(IST)
        minute_start = floor_minute_ist(ist_ts)
        if self._enforce_market_hours and not is_in_session_minute(minute_start):
            return

        with self._lock:
            self._ltp[symbol] = ltp
            if self._last_tick_at is None or ist_ts > self._last_tick_at:
                self._last_tick_at = ist_ts

            bars = self._bars.get(symbol)
            if bars is None:
                bars = deque(maxlen=self._max_bars)
                self._bars[symbol] = bars

            if not bars:
                # First tick of the session/connection for this symbol.
                # If only cumulative day volume is provided, mark the initial partial bar
                # so morning/pre-open backlog volume does not pollute the first minute.
                partial = cum_volume is not None and tick_volume is None
                init_vol = max(0, int(tick_volume or 0))
                if cum_volume is not None:
                    self._bar_start_cum_vol[symbol] = int(cum_volume)
                    self._last_cum_vol[symbol] = int(cum_volume)
                bars.append(
                    Candle(
                        minute_start=minute_start,
                        open=ltp,
                        high=ltp,
                        low=ltp,
                        close=ltp,
                        volume=init_vol,
                        partial=partial,
                    )
                )
                return

            current = bars[-1]
            if minute_start > current.minute_start:
                # Roll over into a new 1-minute candle.
                if cum_volume is not None:
                    prev_cum = self._last_cum_vol.get(symbol, int(cum_volume))
                    self._bar_start_cum_vol[symbol] = prev_cum
                    new_vol = max(0, int(cum_volume) - prev_cum)
                    self._last_cum_vol[symbol] = int(cum_volume)
                else:
                    new_vol = max(0, int(tick_volume or 0))

                bars.append(
                    Candle(
                        minute_start=minute_start,
                        open=ltp,
                        high=ltp,
                        low=ltp,
                        close=ltp,
                        volume=new_vol,
                        partial=False,
                    )
                )
                return

            if minute_start < current.minute_start:
                # Out-of-order stale tick; ignore safely.
                return

            # Same minute: update OHLCV in place.
            current.high = max(current.high, ltp)
            current.low = min(current.low, ltp)
            current.close = ltp

            if tick_volume is not None:
                current.volume += max(0, int(tick_volume))
            elif cum_volume is not None:
                start_cum = self._bar_start_cum_vol.get(symbol, int(cum_volume))
                current.volume = max(0, int(cum_volume) - start_cum)
                self._last_cum_vol[symbol] = int(cum_volume)

    def upsert_bar(self, symbol: str, candle: Candle, ltp: float | None = None) -> None:
        """Directly insert or update a 1-minute OHLCV bar (e.g., Upstox V3 full mode or Mock)."""
        minute_start = floor_minute_ist(candle.minute_start)
        if self._enforce_market_hours and not is_in_session_minute(minute_start):
            return

        normalized = candle.model_copy(update={"minute_start": minute_start})
        with self._lock:
            self._ltp[symbol] = float(ltp if ltp is not None else normalized.close)
            now_ref = minute_start + timedelta(seconds=59)
            if self._last_tick_at is None or now_ref > self._last_tick_at:
                self._last_tick_at = now_ref

            bars = self._bars.get(symbol)
            if bars is None:
                bars = deque(maxlen=self._max_bars)
                self._bars[symbol] = bars

            for idx, existing in enumerate(bars):
                if existing.minute_start == minute_start:
                    bars[idx] = normalized
                    return

            if not bars or minute_start > bars[-1].minute_start:
                bars.append(normalized)
            else:
                # Insert sorted and trim to max_bars
                ordered = sorted([*bars, normalized], key=lambda c: c.minute_start)[-self._max_bars :]
                bars.clear()
                bars.extend(ordered)

    def snapshot_completed_bars(self, current_minute_start: datetime) -> dict[str, tuple[float, list[Candle]]]:
        """Return {symbol: (ltp, completed_bars_ascending)} for bars strictly before current_minute_start."""
        cutoff = floor_minute_ist(current_minute_start)
        result: dict[str, tuple[float, list[Candle]]] = {}
        with self._lock:
            for symbol, bars in self._bars.items():
                completed = [b for b in bars if b.minute_start < cutoff]
                if completed:
                    ltp = self._ltp.get(symbol, completed[-1].close)
                    result[symbol] = (ltp, completed)
        return result
