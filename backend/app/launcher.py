from __future__ import annotations

import socket
import threading
import time
import webbrowser

import uvicorn

from app.main import app


def _pick_port(preferred: int = 8000) -> int:
    for port in (preferred, 8001, 8080, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def _open_browser_when_ready(url: str) -> None:
    time.sleep(1.2)
    webbrowser.open(url)


def main() -> None:
    port = _pick_port(8000)
    url = f"http://127.0.0.1:{port}"
    print(f"NSE Scanner running at {url}")
    print("Close this window (or press Ctrl+C) to stop the scanner.")
    threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
