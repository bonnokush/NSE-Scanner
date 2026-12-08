from datetime import datetime

from app.config import IST
from app.engine.candle_builder import CandleAggregator
from app.engine.scanner import ScannerEngine, matches_three_red_under_volume
from app.models import Candle


def _c(hh: int, mm: int, o: float, c: float, vol: int, partial: bool = False) -> Candle:
    return Candle(
        minute_start=datetime(2026, 12, 8, hh, mm, 0, tzinfo=IST),
        open=o,
        high=max(o, c) + 0.5,
        low=min(o, c) - 0.5,
        close=c,
        volume=vol,
        partial=partial,
    )


def test_matches_exact_three_red_under_100k():
    candles = [
        _c(10, 0, 100.0, 101.0, 50_000),  # green earlier
        _c(10, 1, 101.0, 100.2, 99_999),  # red, < 100k
        _c(10, 2, 100.2, 99.5, 12_000),   # red, < 100k
        _c(10, 3, 99.5, 98.9, 0),         # red, < 100k
    ]
    res = matches_three_red_under_volume(candles, expected_latest_minute=datetime(2026, 12, 8, 10, 3, tzinfo=IST))
    assert res is not None
    assert [x.minute_start.minute for x in res] == [1, 2, 3]


def test_rejects_volume_equal_or_above_100k():
    candles = [
        _c(10, 1, 101.0, 100.0, 100_000),  # exact 100,000 must fail (< 100,000)
        _c(10, 2, 100.0, 99.0, 20_000),
        _c(10, 3, 99.0, 98.0, 10_000),
    ]
    assert matches_three_red_under_volume(candles) is None


def test_rejects_doji_candle():
    candles = [
        _c(10, 1, 101.0, 100.0, 10_000),
        _c(10, 2, 100.0, 100.0, 10_000),  # doji (open == close) is not red
        _c(10, 3, 100.0, 99.0, 10_000),
    ]
    assert matches_three_red_under_volume(candles) is None


def test_rejects_non_consecutive_minute_gap():
    candles = [
        _c(10, 0, 102.0, 101.0, 10_000),
        _c(10, 2, 101.0, 100.0, 10_000),  # 10:01 missing!
        _c(10, 3, 100.0, 99.0, 10_000),
    ]
    assert matches_three_red_under_volume(candles) is None


def test_rejects_partial_startup_candle():
    candles = [
        _c(10, 1, 102.0, 101.0, 10_000, partial=True),
        _c(10, 2, 101.0, 100.0, 10_000),
        _c(10, 3, 100.0, 99.0, 10_000),
    ]
    assert matches_three_red_under_volume(candles) is None


def test_scanner_engine_marks_new_and_stale_matches():
    agg = CandleAggregator(enforce_market_hours=True)
    # Stock A matches at 10:03 close (10:01, 10:02, 10:03)
    for mm, o, c in [(1, 105.0, 104.0), (2, 104.0, 103.0), (3, 103.0, 102.0)]:
        agg.upsert_bar("TATACHEM", _c(10, mm, o, c, 15_000))
    # Stock B only has 2 red candles
    for mm, o, c in [(1, 100.0, 101.0), (2, 101.0, 100.0), (3, 100.0, 99.0)]:
        agg.upsert_bar("INFY", _c(10, mm, o, c, 15_000))

    engine = ScannerEngine(agg)
    matches = engine.scan(datetime(2026, 12, 8, 10, 4, 1, tzinfo=IST))
    assert [m.symbol for m in matches] == ["TATACHEM"]
    assert matches[0].is_new is True

    # Next minute: TATACHEM has a 4th red candle at 10:04 -> still matches, is_new=False
    agg.upsert_bar("TATACHEM", _c(10, 4, 102.0, 101.0, 12_000))
    matches2 = engine.scan(datetime(2026, 12, 8, 10, 5, 1, tzinfo=IST))
    assert [m.symbol for m in matches2] == ["TATACHEM"]
    assert matches2[0].is_new is False
