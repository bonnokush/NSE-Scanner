from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from app.config import (
    IST,
    MIN_CIRCUIT_PCT,
    MIN_MARKET_CAP_CR,
    REQUIRED_RED_CANDLES,
    VOLUME_THRESHOLD,
)
from app.engine.candle_builder import CandleAggregator, floor_minute_ist
from app.instruments.fundamentals import MarketCapLookup
from app.models import Candle, StockMatch


def matches_three_red_under_volume(
    candles: list[Candle],
    expected_latest_minute: datetime | None = None,
    volume_limit: int = VOLUME_THRESHOLD,
) -> list[Candle] | None:
    """
    Evaluate the fixed candle logic against a stock's completed 1-minute candles:
      1. 1-minute candles only.
      2. Exactly the last 3 consecutive completed 1-minute candles.
      3. All 3 must be red (close < open) and complete (not partial startup bars).
      4. Each candle's volume must be strictly below 100,000.
      5. No RSI, VWAP, or additional technical indicators.
    """
    if len(candles) < REQUIRED_RED_CANDLES:
        return None

    c1, c2, c3 = candles[-3], candles[-2], candles[-1]

    if expected_latest_minute is not None:
        if c3.minute_start != floor_minute_ist(expected_latest_minute):
            return None

    one_min = timedelta(minutes=1)
    if c2.minute_start - c1.minute_start != one_min:
        return None
    if c3.minute_start - c2.minute_start != one_min:
        return None

    for candle in (c1, c2, c3):
        if candle.partial:
            return None
        if not (candle.close < candle.open):
            return None
        if not (candle.volume < volume_limit):
            return None

    return [c1, c2, c3]


class ScannerEngine:
    """Runs the 3-red-candle + Market Cap >= 10,000 Cr + Circuit >= 10% scan."""

    def __init__(
        self,
        aggregator: CandleAggregator,
        market_caps: MarketCapLookup | None = None,
    ) -> None:
        self._aggregator = aggregator
        self._market_caps = market_caps or MarketCapLookup()
        self._previous_matched_symbols: set[str] = set()

    def reset_history(self) -> None:
        self._previous_matched_symbols.clear()

    def scan(
        self,
        scan_time: datetime,
        require_latest_minute: bool = True,
        enrich_circuits: Callable[[list[str]], None] | None = None,
        fetch_missing_mcaps: bool = True,
    ) -> list[StockMatch]:
        ist_now = scan_time.astimezone(IST)
        current_minute = floor_minute_ist(ist_now)
        just_closed_minute = current_minute - timedelta(minutes=1) if require_latest_minute else None

        snapshot = self._aggregator.snapshot_completed_bars(current_minute)
        candidates: list[tuple[str, float, list[Candle]]] = []

        for symbol, (ltp, completed_bars) in snapshot.items():
            matched_three = matches_three_red_under_volume(
                completed_bars,
                expected_latest_minute=just_closed_minute,
            )
            if matched_three is not None:
                candidates.append((symbol, ltp, matched_three))

        if not candidates:
            self._previous_matched_symbols = set()
            return []

        candidate_symbols = [sym for sym, _, _ in candidates]
        if enrich_circuits is not None:
            enrich_circuits(candidate_symbols)

        # Filter by lower & upper circuit >= 10% before fetching missing market caps
        circuit_passed: list[tuple[str, float, list[Candle], float, float]] = []
        for symbol, ltp, matched_three in candidates:
            circuit = self._aggregator.get_circuit(symbol)
            if circuit is None:
                continue
            if circuit.lower_pct < MIN_CIRCUIT_PCT or circuit.upper_pct < MIN_CIRCUIT_PCT:
                continue
            circuit_passed.append((symbol, ltp, matched_three, circuit.lower_pct, circuit.upper_pct))

        if not circuit_passed:
            self._previous_matched_symbols = set()
            return []

        if fetch_missing_mcaps:
            self._market_caps.ensure_symbols([sym for sym, *_ in circuit_passed])

        matches: list[StockMatch] = []
        current_symbols: set[str] = set()

        for symbol, ltp, matched_three, lc_pct, uc_pct in circuit_passed:
            mcap_cr = self._market_caps.get(symbol)
            if mcap_cr is None or mcap_cr < MIN_MARKET_CAP_CR:
                continue

            current_symbols.add(symbol)
            matches.append(
                StockMatch(
                    symbol=symbol,
                    exchange="NSE",
                    series="EQ",
                    ltp=round(ltp, 2),
                    market_cap_cr=round(mcap_cr, 2),
                    lower_circuit_pct=lc_pct,
                    upper_circuit_pct=uc_pct,
                    candles=matched_three,
                    matched_at=ist_now,
                    is_new=(symbol not in self._previous_matched_symbols),
                )
            )

        self._previous_matched_symbols = current_symbols
        matches.sort(key=lambda m: m.symbol)
        return matches
