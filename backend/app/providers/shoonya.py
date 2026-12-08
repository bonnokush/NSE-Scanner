from __future__ import annotations

import asyncio
from datetime import datetime

import pyotp
from NorenRestApiPy.NorenApi import NorenApi

from app.config import IST, now_ist
from app.engine.candle_builder import CandleAggregator
from app.instruments.nse_master import load_shoonya_nse_eq
from app.models import ProviderId, ProviderStatus, ShoonyaCredentials
from app.providers.base import MarketDataProvider

SHOONYA_HOST = "https://api.shoonya.com/NorenWClientTP/"
SHOONYA_WS = "wss://api.shoonya.com/NorenWSTP/"


class ShoonyaProvider(MarketDataProvider):
    """Finvasia Shoonya free WebSocket provider (single socket, full NSE EQ coverage)."""

    provider_id = ProviderId.SHOONYA

    def __init__(self, aggregator: CandleAggregator, creds: ShoonyaCredentials) -> None:
        super().__init__(aggregator)
        self._creds = creds
        self._api: NorenApi | None = None
        self._connected = False
        self._connecting = False
        self._error: str | None = None
        self._token_to_symbol: dict[str, str] = {}
        self._symbol_to_token: dict[str, str] = {}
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
            instruments = await load_shoonya_nse_eq()
            self._universe_total = len(instruments)
            self._token_to_symbol = {inst.token: inst.symbol for inst in instruments}
            self._symbol_to_token = {inst.symbol: inst.token for inst in instruments}
            self._subscribed_count = len(instruments)

            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._login_and_stream_sync, [inst.token for inst in instruments])
            self._connected = True
            self._connected_at = now_ist()
        except Exception as exc:
            self._error = str(exc)
            self._connected = False
            raise
        finally:
            self._connecting = False

    def _login_and_stream_sync(self, tokens: list[str]) -> None:
        api = NorenApi(host=SHOONYA_HOST, websocket=SHOONYA_WS)
        totp = pyotp.TOTP(self._creds.totp_secret.strip().replace(" ", "")).now()
        ret = api.login(
            userid=self._creds.user_id.strip(),
            password=self._creds.password,
            twoFA=totp,
            vendor_code=self._creds.vendor_code.strip(),
            api_secret=self._creds.api_key.strip(),
            imei=self._creds.imei.strip() or "abc1234",
        )
        if not ret or ret.get("stat") != "Ok":
            msg = (ret or {}).get("emsg") or "Shoonya login failed"
            raise RuntimeError(msg)

        sub_keys = [f"NSE|{tok}" for tok in tokens]

        def on_open() -> None:
            for i in range(0, len(sub_keys), 500):
                api.subscribe(sub_keys[i : i + 500], feed_type=1)

        def on_tick(message: dict) -> None:
            self._handle_tick(message)

        def on_error(err) -> None:
            self._error = f"Shoonya WebSocket error: {err}"

        def on_close() -> None:
            self._connected = False

        api.start_websocket(
            subscribe_callback=on_tick,
            socket_open_callback=on_open,
            socket_close_callback=on_close,
            socket_error_callback=on_error,
        )
        self._api = api

    def _handle_tick(self, msg: dict) -> None:
        if msg.get("t") not in ("tk", "tf"):
            return
        token = str(msg.get("tk", "")).strip()
        symbol = self._token_to_symbol.get(token)
        if not symbol:
            return
        raw_ltp = msg.get("lp")
        if raw_ltp is None:
            return
        ltp = float(raw_ltp)
        raw_vol = msg.get("v")
        cum_vol = int(float(raw_vol)) if raw_vol is not None else None
        ft = msg.get("ft")
        if ft:
            ts = datetime.fromtimestamp(int(ft), tz=IST)
        else:
            ts = now_ist()
        self._aggregator.on_tick(symbol, ltp, ts, cum_volume=cum_vol)

    def ensure_circuits(self, symbols: list[str]) -> None:
        if self._api is None:
            return
        for sym in symbols:
            if self._aggregator.get_circuit(sym) is not None:
                continue
            token = self._symbol_to_token.get(sym)
            if not token:
                continue
            try:
                q = self._api.get_quotes(exchange="NSE", token=token)
                if not q or q.get("stat") != "Ok":
                    continue
                prev_close = float(q.get("c") or 0)
                lc = float(q.get("lc") or 0)
                uc = float(q.get("uc") or 0)
                if prev_close > 0 and lc > 0 and uc > 0:
                    self._aggregator.update_circuit(sym, prev_close, lc, uc)
            except Exception:
                continue

    async def disconnect(self) -> None:
        self._connected = False
        if self._api is not None:
            try:
                self._api.close_websocket()
            except Exception:
                pass
            self._api = None
        self._connected_at = None

    def status(self) -> ProviderStatus:
        warmup = 0
        if self._connected and self._connected_at is not None:
            elapsed_min = int((now_ist() - self._connected_at).total_seconds() // 60)
            warmup = max(0, 3 - elapsed_min)
        cap_note = (
            f"Streaming {self._subscribed_count:,} NSE EQ stocks on 1 Shoonya WebSocket"
            if self._connected
            else "Free Shoonya API · 1 socket with full NSE EQ coverage"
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
