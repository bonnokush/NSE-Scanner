from __future__ import annotations

import asyncio
import threading
from datetime import datetime

import upstox_client

from app.config import IST, now_ist
from app.engine.candle_builder import CandleAggregator
from app.instruments.nse_master import load_upstox_nse_eq
from app.models import Candle, ProviderId, ProviderStatus, UpstoxCredentials
from app.providers.base import MarketDataProvider

UPSTOX_FULL_MODE_MAX_KEYS = 2000


class UpstoxProvider(MarketDataProvider):
    """Upstox Market Data Feed V3 provider (full mode, capped at 2,000 NSE EQ keys)."""

    provider_id = ProviderId.UPSTOX

    def __init__(self, aggregator: CandleAggregator, creds: UpstoxCredentials) -> None:
        super().__init__(aggregator)
        self._creds = creds
        self._streamer: upstox_client.MarketDataStreamerV3 | None = None
        self._thread: threading.Thread | None = None
        self._connected = False
        self._connecting = False
        self._error: str | None = None
        self._key_to_symbol: dict[str, str] = {}
        self._universe_total = 0
        self._subscribed_count = 0
        self._connected_at: datetime | None = None

    async def connect(self) -> None:
        await self.disconnect()
        self._connecting = True
        self._error = None
        self._aggregator.reset()
        self._aggregator.enforce_market_hours = True

        try:
            token = self._creds.access_token.strip()
            if not token:
                raise RuntimeError("Upstox requires an Access Token (paste token or complete OAuth login).")

            instruments = await load_upstox_nse_eq()
            self._universe_total = len(instruments)
            selected = instruments[:UPSTOX_FULL_MODE_MAX_KEYS]
            self._key_to_symbol = {inst.token: inst.symbol for inst in selected}
            self._subscribed_count = len(selected)

            configuration = upstox_client.Configuration()
            configuration.access_token = token
            api_client = upstox_client.ApiClient(configuration)

            streamer = upstox_client.MarketDataStreamerV3(
                api_client=api_client,
                instrumentKeys=list(self._key_to_symbol.keys()),
                mode="full",
            )

            streamer.on("message", self._handle_message)
            streamer.on("error", lambda err: setattr(self, "_error", f"Upstox V3 error: {err}"))
            streamer.on("close", lambda *_args: setattr(self, "_connected", False))

            t = threading.Thread(target=streamer.connect, name="upstox-ws-v3", daemon=True)
            t.start()
            self._streamer = streamer
            self._thread = t
            self._connected = True
            self._connected_at = now_ist()

            # Preload lower/upper circuit limits in 4 batched REST calls (500 keys/req)
            loop = asyncio.get_running_loop()
            void_task = loop.run_in_executor(None, self._load_circuits_sync, api_client, list(self._key_to_symbol.keys()))
            asyncio.ensure_future(void_task)
        except Exception as exc:
            self._error = str(exc)
            self._connected = False
            raise
        finally:
            self._connecting = False

    def _load_circuits_sync(self, api_client: upstox_client.ApiClient, keys: list[str]) -> None:
        quote_api = upstox_client.MarketQuoteApi(api_client)
        for i in range(0, len(keys), 500):
            batch = keys[i : i + 500]
            try:
                resp = quote_api.get_full_market_quote(",".join(batch), "2.0")
                data = getattr(resp, "data", None) or {}
                for _k, q in data.items():
                    tok = getattr(q, "instrument_token", None)
                    symbol = self._key_to_symbol.get(tok or "")
                    if not symbol:
                        continue
                    lc = float(getattr(q, "lower_circuit_limit", 0) or 0)
                    uc = float(getattr(q, "upper_circuit_limit", 0) or 0)
                    lp = float(getattr(q, "last_price", 0) or 0)
                    nc = float(getattr(q, "net_change", 0) or 0)
                    prev_close = lp - nc if lp > 0 else 0.0
                    if prev_close <= 0:
                        ohlc = getattr(q, "ohlc", None)
                        prev_close = float(getattr(ohlc, "close", 0) or 0) if ohlc else 0.0
                    if prev_close > 0 and lc > 0 and uc > 0:
                        self._aggregator.update_circuit(symbol, prev_close, lc, uc)
            except Exception:
                continue

    def _handle_message(self, data: dict) -> None:
        feeds = data.get("feeds") or {}
        for key, feed in feeds.items():
            symbol = self._key_to_symbol.get(key)
            if not symbol:
                continue
            market_ff = (feed.get("fullFeed") or {}).get("marketFF") or {}
            ltpc = market_ff.get("ltpc") or {}
            ltp_val = ltpc.get("ltp")
            ltp = float(ltp_val) if ltp_val is not None else None

            ohlc_list = (market_ff.get("marketOHLC") or {}).get("ohlc") or []
            used_bar = False
            for bar in ohlc_list:
                if bar.get("interval") != "I1":
                    continue
                ts_ms = bar.get("ts")
                if not ts_ms:
                    continue
                minute_dt = datetime.fromtimestamp(int(ts_ms) / 1000.0, tz=IST)
                candle = Candle(
                    minute_start=minute_dt,
                    open=float(bar["open"]),
                    high=float(bar["high"]),
                    low=float(bar["low"]),
                    close=float(bar["close"]),
                    volume=int(bar.get("vol") or 0),
                    partial=False,
                )
                self._aggregator.upsert_bar(symbol, candle, ltp=ltp or candle.close)
                used_bar = True

            if not used_bar and ltp is not None:
                vtt = market_ff.get("vtt")
                cum_vol = int(vtt) if vtt is not None else None
                ltt = ltpc.get("ltt")
                ts = datetime.fromtimestamp(int(ltt) / 1000.0, tz=IST) if ltt else now_ist()
                self._aggregator.on_tick(symbol, ltp, ts, cum_volume=cum_vol)

    async def disconnect(self) -> None:
        self._connected = False
        if self._streamer is not None:
            try:
                self._streamer.disconnect()
            except Exception:
                pass
            self._streamer = None
        self._thread = None
        self._connected_at = None

    def status(self) -> ProviderStatus:
        warmup = 0
        if self._connected and self._connected_at is not None:
            elapsed_min = int((now_ist() - self._connected_at).total_seconds() // 60)
            warmup = max(0, 3 - elapsed_min)
        cap_note = (
            f"Upstox V3 Full mode cap: streaming {self._subscribed_count:,} of {self._universe_total:,} NSE EQ stocks"
            if self._connected
            else "Free Upstox V3 · Full mode capped at 2,000 NSE EQ stocks"
        )
        return ProviderStatus(
            provider=self.provider_id,
            connected=self._connected,
            connecting=self._connecting,
            universe_total=self._universe_total,
            universe_subscribed=self._subscribed_count if self._connected else 0,
            universe_cap_note=cap_note,
            last_tick_at=self._aggregator.last_tick_at(),
            warmup_minutes_remaining=warmup,
            error=self._error,
        )
