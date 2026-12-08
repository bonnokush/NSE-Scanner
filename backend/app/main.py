from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    FRONTEND_DIST_DIR,
    clear_saved_credentials,
    is_nse_market_open,
    load_saved_credentials,
    now_ist,
    save_credentials,
)
from app.engine.candle_builder import CandleAggregator, floor_minute_ist
from app.engine.scanner import ScannerEngine
from app.instruments.fundamentals import MarketCapLookup
from app.models import (
    AngelOneCredentials,
    ConnectRequest,
    ProviderId,
    ProviderStatus,
    ScannerSnapshot,
    ShoonyaCredentials,
    StockMatch,
    UpstoxCredentials,
)
from app.providers.angel_one import AngelOneProvider
from app.providers.base import MarketDataProvider
from app.providers.mock import MockProvider
from app.providers.shoonya import ShoonyaProvider
from app.providers.upstox import UpstoxProvider


class ScannerService:
    def __init__(self) -> None:
        self.aggregator = CandleAggregator(enforce_market_hours=False)
        self.market_caps = MarketCapLookup()
        self.scanner = ScannerEngine(self.aggregator, self.market_caps)
        self.provider: MarketDataProvider = MockProvider(self.aggregator, self.market_caps)
        self.latest_matches: list[StockMatch] = []
        self.last_scan_at: datetime | None = None
        self._clients: set[WebSocket] = set()
        self._loop_task: asyncio.Task[None] | None = None
        self._upstox_pending_oauth: dict[str, str] = {}

    async def start(self) -> None:
        await self.provider.connect()
        self.run_scan_now()
        self._loop_task = asyncio.create_task(self._scheduler_loop())

    async def stop(self) -> None:
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
            self._loop_task = None
        await self.provider.disconnect()

    def run_scan_now(self) -> list[StockMatch]:
        now = now_ist()
        self.latest_matches = self.scanner.scan(
            now,
            require_latest_minute=True,
            enrich_circuits=self.provider.ensure_circuits,
        )
        self.last_scan_at = now
        return self.latest_matches

    def snapshot(self) -> ScannerSnapshot:
        status: ProviderStatus = self.provider.status()
        status.last_scan_at = self.last_scan_at
        return ScannerSnapshot(
            status=status,
            market_open=is_nse_market_open(),
            server_time_ist=now_ist(),
            matches=self.latest_matches,
        )

    async def broadcast(self) -> None:
        if not self._clients:
            return
        payload = self.snapshot().model_dump(mode="json")
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    async def _scheduler_loop(self) -> None:
        last_scanned_minute: datetime | None = None
        while True:
            now = now_ist()
            cur_min = floor_minute_ist(now)
            # Scan 1 second after each 1-minute boundary
            if now.second >= 1 and last_scanned_minute != cur_min:
                self.run_scan_now()
                last_scanned_minute = cur_min
                await self.broadcast()
            else:
                # Lightweight status/clock heartbeat every 2 seconds
                await self.broadcast()
            await asyncio.sleep(2.0)

    async def switch_provider(self, req: ConnectRequest) -> ScannerSnapshot:
        saved = load_saved_credentials()
        await self.provider.disconnect()
        self.scanner.reset_history()
        self.latest_matches = []

        if req.provider == ProviderId.MOCK:
            self.provider = MockProvider(self.aggregator, self.market_caps)
        elif req.provider == ProviderId.ANGEL_ONE:
            creds = req.angel_one or AngelOneCredentials(**saved.get("angel_one", {}))
            if not (creds.client_code and creds.pin and creds.api_key and creds.totp_secret):
                raise HTTPException(status_code=400, detail="All Angel One fields (Client Code, PIN, API Key, TOTP Secret) are required.")
            if req.remember:
                saved["angel_one"] = creds.model_dump()
                save_credentials(saved)
            self.provider = AngelOneProvider(self.aggregator, creds)
        elif req.provider == ProviderId.SHOONYA:
            creds = req.shoonya or ShoonyaCredentials(**saved.get("shoonya", {}))
            if not (creds.user_id and creds.password and creds.vendor_code and creds.api_key and creds.totp_secret):
                raise HTTPException(status_code=400, detail="All Shoonya fields (User ID, Password, Vendor Code, API Key, TOTP Secret) are required.")
            if req.remember:
                saved["shoonya"] = creds.model_dump()
                save_credentials(saved)
            self.provider = ShoonyaProvider(self.aggregator, creds)
        elif req.provider == ProviderId.UPSTOX:
            creds = req.upstox or UpstoxCredentials(**saved.get("upstox", {}))
            if not creds.access_token:
                raise HTTPException(status_code=400, detail="Upstox Access Token is required (paste token or generate via OAuth).")
            if req.remember:
                saved["upstox"] = creds.model_dump()
                save_credentials(saved)
            self.provider = UpstoxProvider(self.aggregator, creds)

        try:
            await self.provider.connect()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        self.run_scan_now()
        await self.broadcast()
        return self.snapshot()


service = ScannerService()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await service.start()
    try:
        yield
    finally:
        await service.stop()


app = FastAPI(title="NSE Scanner API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "server_time_ist": now_ist().isoformat()}


@app.get("/api/snapshot", response_model=ScannerSnapshot)
async def get_snapshot() -> ScannerSnapshot:
    return service.snapshot()


@app.post("/api/refresh", response_model=ScannerSnapshot)
async def refresh_snapshot() -> ScannerSnapshot:
    service.run_scan_now()
    await service.broadcast()
    return service.snapshot()


@app.get("/api/saved-providers")
async def get_saved_providers() -> dict[str, Any]:
    saved = load_saved_credentials()
    return {
        "angel_one": bool(saved.get("angel_one")),
        "shoonya": bool(saved.get("shoonya")),
        "upstox": bool(saved.get("upstox")),
        "angel_one_hint": (saved.get("angel_one") or {}).get("client_code", ""),
        "shoonya_hint": (saved.get("shoonya") or {}).get("user_id", ""),
    }


@app.delete("/api/saved-providers/{provider_id}")
async def delete_saved_provider(provider_id: ProviderId) -> dict[str, bool]:
    clear_saved_credentials(provider_id.value)
    return {"cleared": True}


@app.post("/api/connect", response_model=ScannerSnapshot)
async def connect_provider(req: ConnectRequest) -> ScannerSnapshot:
    return await service.switch_provider(req)


@app.post("/api/disconnect", response_model=ScannerSnapshot)
async def disconnect_provider() -> ScannerSnapshot:
    await service.provider.disconnect()
    service.latest_matches = []
    await service.broadcast()
    return service.snapshot()


@app.post("/api/upstox/oauth-url")
async def upstox_oauth_url(creds: UpstoxCredentials) -> dict[str, str]:
    if not (creds.api_key and creds.api_secret):
        raise HTTPException(status_code=400, detail="Upstox API Key and API Secret are required.")
    service._upstox_pending_oauth = {
        "api_key": creds.api_key.strip(),
        "api_secret": creds.api_secret.strip(),
        "redirect_uri": creds.redirect_uri.strip(),
    }
    url = (
        f"https://api.upstox.com/v2/login/authorization/dialog"
        f"?response_type=code&client_id={creds.api_key.strip()}&redirect_uri={creds.redirect_uri.strip()}"
    )
    return {"url": url}


@app.get("/api/upstox/callback")
async def upstox_callback(code: str = Query(...)) -> HTMLResponse:
    cfg = service._upstox_pending_oauth
    if not cfg:
        return HTMLResponse("<h3>No pending Upstox OAuth session. Start from the NSE Scanner Connect dialog.</h3>", status_code=400)
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.upstox.com/v2/login/authorization/token",
            data={
                "code": code,
                "client_id": cfg["api_key"],
                "client_secret": cfg["api_secret"],
                "redirect_uri": cfg["redirect_uri"],
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
        )
    if resp.status_code != 200:
        return HTMLResponse(f"<h3>Upstox OAuth failed: {resp.text}</h3>", status_code=400)
    token = resp.json().get("access_token", "")
    if not token:
        return HTMLResponse("<h3>No access_token returned by Upstox.</h3>", status_code=400)
    await service.switch_provider(
        ConnectRequest(
            provider=ProviderId.UPSTOX,
            remember=False,
            upstox=UpstoxCredentials(
                access_token=token,
                api_key=cfg["api_key"],
                api_secret=cfg["api_secret"],
                redirect_uri=cfg["redirect_uri"],
            ),
        )
    )
    return HTMLResponse(
        "<html><body style='font-family:sans-serif;padding:32px'><h2>Upstox Connected</h2>"
        "<p>You can close this tab and return to NSE Scanner.</p>"
        "<script>setTimeout(()=>window.close(), 1200)</script></body></html>"
    )


@app.websocket("/ws/matches")
async def ws_matches(websocket: WebSocket) -> None:
    await websocket.accept()
    service._clients.add(websocket)
    try:
        await websocket.send_json(service.snapshot().model_dump(mode="json"))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        service._clients.discard(websocket)
    except Exception:
        service._clients.discard(websocket)


if FRONTEND_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="frontend")
