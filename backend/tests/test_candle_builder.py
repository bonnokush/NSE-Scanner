from datetime import datetime

from app.config import IST
from app.engine.candle_builder import CandleAggregator


def test_cumulative_volume_delta_across_minutes():
    agg = CandleAggregator(enforce_market_hours=True)

    # Mid-day connect at 11:00 with cumulative volume already 500,000 -> startup bar is partial
    agg.on_tick("RELIANCE", 2500.0, datetime(2026, 12, 8, 11, 0, 10, tzinfo=IST), cum_volume=500_000)
    agg.on_tick("RELIANCE", 2498.0, datetime(2026, 12, 8, 11, 0, 50, tzinfo=IST), cum_volume=510_000)

    # Minute 11:01 -> full bar, cum_volume increases by 12,500
    agg.on_tick("RELIANCE", 2497.0, datetime(2026, 12, 8, 11, 1, 5, tzinfo=IST), cum_volume=515_000)
    agg.on_tick("RELIANCE", 2495.0, datetime(2026, 12, 8, 11, 1, 55, tzinfo=IST), cum_volume=522_500)

    # Cutoff at 11:02 returns 11:00 (partial) and 11:01 (complete, volume=12,500)
    snap = agg.snapshot_completed_bars(datetime(2026, 12, 8, 11, 2, 0, tzinfo=IST))
    ltp, bars = snap["RELIANCE"]
    assert ltp == 2495.0
    assert len(bars) == 2
    assert bars[0].partial is True
    assert bars[1].partial is False
    assert bars[1].open == 2497.0
    assert bars[1].close == 2495.0
    assert bars[1].volume == 12_500


def test_filters_outside_market_hours_when_enforced():
    agg = CandleAggregator(enforce_market_hours=True)
    agg.on_tick("TCS", 4000.0, datetime(2026, 12, 8, 9, 14, 59, tzinfo=IST), tick_volume=100)
    agg.on_tick("TCS", 4000.0, datetime(2026, 12, 8, 15, 30, 0, tzinfo=IST), tick_volume=100)
    assert agg.tracked_symbol_count() == 0
