# NSE Scanner

Real-time NSE cash-market (`EQ`) 1-minute candle scanner with a Google Pixel Material You UI, supporting **Angel One SmartAPI**, **Shoonya (Finvasia)**, **Upstox (Standard)**, and a built-in **Mock Simulator**.

## Scanner Rules (Fixed)
1. Scans NSE cash-market (`EQ`) stocks.
2. Uses **1-minute candles** (aligned to IST `09:15`–`15:30`).
3. Finds **3 consecutive red candles** (`close < open`).
4. Each candle's volume must be **strictly below 100,000**.
5. Displays **only matching stocks** (no RSI, VWAP, or extra filters).

---

## Quick Start

### Windows
Double-click **`run.bat`** (or run `.\run.bat` in PowerShell).  
It opens `http://127.0.0.1:8000` in your browser automatically.

### macOS (and Linux)
1. Copy the `NSE-Scanner` folder to your Mac (requires Python 3.10+).
2. In Terminal once, make the launcher executable:
   ```bash
   chmod +x run.command run.sh
   ```
3. Double-click **`run.command`** in Finder (or run `./run.sh` in Terminal).

---

## Selecting a Free Data Provider
Click the provider pill or **Connect** in the top bar:
- **Mock Simulator:** Runs 24/7 with no credentials so you can verify the scanner anytime.
- **Angel One SmartAPI:** Free live data across up to 3 WebSockets (`3,000` NSE EQ tokens). Needs Client Code, PIN/MPIN, SmartAPI Key, and TOTP Secret.
- **Shoonya (Finvasia):** Free live data on 1 WebSocket across NSE EQ. Needs User ID, Password, Vendor Code, API Secret, and TOTP Secret.
- **Upstox (Standard):** Free Market Data V3 Full mode (capped at `2,000` NSE EQ instruments). Paste your daily Access Token or use 1-click OAuth (`http://127.0.0.1:8000/api/upstox/callback` as redirect URI).

> **Warm-up note:** When connecting mid-day to a live broker feed, the scanner waits for the first 3 clean 1-minute candle closes (~3 minutes) before emitting signals so morning backlog volume never causes false triggers.
