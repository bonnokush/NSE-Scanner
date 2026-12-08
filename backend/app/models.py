from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ProviderId(str, Enum):
    MOCK = "mock"
    ANGEL_ONE = "angel_one"
    SHOONYA = "shoonya"
    UPSTOX = "upstox"


class Candle(BaseModel):
    minute_start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    partial: bool = False

    @property
    def is_red(self) -> bool:
        return self.close < self.open


class CircuitInfo(BaseModel):
    prev_close: float
    lower_circuit: float
    upper_circuit: float
    lower_pct: float
    upper_pct: float


class StockMatch(BaseModel):
    symbol: str
    exchange: str = "NSE"
    series: str = "EQ"
    ltp: float
    market_cap_cr: Optional[float] = None
    lower_circuit_pct: Optional[float] = None
    upper_circuit_pct: Optional[float] = None
    candles: list[Candle] = Field(min_length=3, max_length=3)
    matched_at: datetime
    is_new: bool = False


class ProviderStatus(BaseModel):
    provider: ProviderId
    connected: bool
    connecting: bool = False
    universe_total: int = 0
    universe_subscribed: int = 0
    universe_cap_note: Optional[str] = None
    last_scan_at: Optional[datetime] = None
    last_tick_at: Optional[datetime] = None
    warmup_minutes_remaining: int = 0
    error: Optional[str] = None


class AngelOneCredentials(BaseModel):
    client_code: str = ""
    pin: str = ""
    api_key: str = ""
    totp_secret: str = ""


class ShoonyaCredentials(BaseModel):
    user_id: str = ""
    password: str = ""
    vendor_code: str = ""
    api_key: str = ""
    totp_secret: str = ""
    imei: str = "abc1234"


class UpstoxCredentials(BaseModel):
    access_token: str = ""
    api_key: str = ""
    api_secret: str = ""
    redirect_uri: str = "http://127.0.0.1:8000/api/upstox/callback"


class ConnectRequest(BaseModel):
    provider: ProviderId
    remember: bool = False
    angel_one: Optional[AngelOneCredentials] = None
    shoonya: Optional[ShoonyaCredentials] = None
    upstox: Optional[UpstoxCredentials] = None


class ScannerSnapshot(BaseModel):
    status: ProviderStatus
    market_open: bool
    server_time_ist: datetime
    matches: list[StockMatch]
