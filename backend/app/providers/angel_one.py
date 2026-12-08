from __future__ import annotations

import asyncio
import threading
from datetime import datetime

import pyotp
from SmartApi import SmartConnect
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from app.config import IST, now_ist
from app.engine.candle_builder import CandleAggregator
from app.instruments.nse_master import NseInstrument, load_angel_one_nse_eq
from app.models import AngelOneCredentials, ProviderId, ProviderStatus
from app.providers.base import MarketDataProvider

MAX_TOKENS_PER_SOCKET = 1000
MAX_SOCKETS = 3


class AngelOneProvider(MarketDataProvider):
    """Angel One SmartAPI live WebSocket provider (up to 3 sockets x 1,000 NSE EQ tokens)."""

    provider_id = ProviderId.ANGEL_ONE

    def __init__(self, aggregator: CandleAggregator, creds: AngelOneCredentials) -> None:
        super().__init__(aggregator)
        self._creds = creds
        self._connected = False
        self._connecting = False
        self._error: str | None = None
        self._sockets: list[SmartWebSocketV2] = []
        self._threads: list[threading.Thread] = []
        self._token_to_symbol: dict[str, str] = {}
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
            instruments = await load_angel_one_nse_eq()
            self._universe_total = len(instruments)
            max_supported = MAX_TOKENS_PER_SOCKET * MAX_SOCKETS
            selected: list[NseInstrument] = instruments[:max_supported]
            self._token_to_symbol = {inst.token: inst.symbol for inst in selected}
            self._subscribed_count = len(selected)

            loop = asyncio.get_running_loop()
            jwt_token, feed_token = await loop.run_in_executor(None, self._login_sync)

            chunks = [
                selected[i : i + MAX_TOKENS_PER_SOCKET]
                for i in range(0, len(selected), MAX_TOKENS_PER_SOCKET)
            ]

            for idx, chunk in enumerate(chunks):
                sws = SmartWebSocketV2(
                    auth_token=jwt_token,
                    api_key=self._creds.api_key,
                    client_code=self._creds.client_code,
                    feed_token=feed_token,
                    max_retry_attempt=3,
                    retry_strategy=1,
                    retry_delay=5,
                )
                tokens = [inst.token for inst in chunk]
                corr_id = f"nse_eq_{idx}"

                def make_on_open(ws_ref: SmartWebSocketV2, tok_list: list[str], cid: str):
                    def on_open(_wsapp) -> None:
                        ws_ref.subscribe(
                            cid,
                            SmartWebSocketV2.SNAP_QUOTE,
                            [{"exchangeType": 1, "tokens": tok_list}],
                        )
                    return on_open

                def on_data(_wsapp, message: dict) -> None:
                    self._handle_tick(message)

                def on_error(_wsapp, error) -> None:
                    self._error = f"Angel One WebSocket error: {error}"

                sws.on_open = make_on_open(sws, tokens, corr_id)
                sws.on_data = on_data
                sws.on_error = on_error

                t = threading.Thread(target=sws.connect, name=f"angel-ws-{idx}", daemon=True)
                t.start()
                self._sockets.append(sws)
                self._threads.append(t)

            self._connected = True
            self._connected_at = now_ist()
        except Exception as exc:
            self._error = str(exc)
            self._connected = False
            raise
        finally:
            self._connecting = False

    def _login_sync(self) -> tuple[str, str]:
        totp = pyotp.TOTP(self._creds.totp_secret.strip().replace(" ", "")).now()
        smart_api = SmartConnect(api_key=self._creds.api_key.strip())
        resp = smart_api.generateSession(
            self._creds.client_code.strip(),
            self._creds.pin.strip(),
            totp,
        )
        if not resp or not resp.get("status"):
            msg = (resp or {}).get("message") or "Angel One login failed"
            raise RuntimeError(msg)
        data = resp.get("data") or {}
        jwt_token = data.get("jwtToken")
        feed_token = smart_api.getfeedToken()
        if not jwt_token or not feed_token:
            raise RuntimeError("Angel One session did not return jwtToken/feedToken")
        return jwt_token, feed_token

    def _handle_tick(self, msg: dict) -> None:
        token = str(msg.get("token", "")).strip()
        symbol = self._token_to_symbol.get(token)
        if not symbol:
            return
        raw_ltp = msg.get("last_traded_price")
        if raw_ltp is None:
            return
        ltp = float(raw_ltp) / 100.0
        raw_vol = msg.get("volume_trade_for_the_day")
        cum_vol = int(raw_vol) if raw_vol is not None else None
        raw_prev = msg.get("closed_price")
        raw_uc = msg.get("upper_circuit_limit")
        raw_lc = msg.get("lower_circuit_limit")
        if raw_prev and raw_uc and raw_lc:
            self._aggregator.update_circuit(
                symbol,
                prev_close=float(raw_prev) / 100.0,
                lower_circuit=float(raw_lc) / 100.0,
                upper_circuit=float(raw_uc) / 100.0,
            )
        exch_ts = msg.get("exchange_timestamp")
        if exch_ts:
            ts = datetime.fromtimestamp(float(exch_ts) / 1000.0, tz=IST)
        else:
            ts = now_ist()
        self._aggregator.on_tick(symbol, ltp, ts, cum_volume=cum_vol)

    async def disconnect(self) -> None:
        self._connected = False
        for sws in self._sockets:
            try:
                sws.close_connection()
            except Exception:
                pass
        self._sockets.clear()
        self._threads.clear()
        self._connected_at = None

    def status(self) -> ProviderStatus:
        warmup = 0
        if self._connected and self._connected_at is not None:
            elapsed_min = int((now_ist() - self._connected_at).total_seconds() // 60)
            warmup = max(0, 3 - elapsed_min)
        cap_note = (
            f"Streaming {self._subscribed_count:,} of {self._universe_total:,} NSE EQ stocks across {len(self._sockets)} WebSocket(s)"
            if self._connected
            else "Free SmartAPI · Up to 3,000 NSE EQ tokens across 3 sockets"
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
