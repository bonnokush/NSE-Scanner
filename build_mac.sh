#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -f ".venv-unix/bin/python" ]; then
  python3 -m venv .venv-unix
  .venv-unix/bin/python -m pip install --upgrade pip
  .venv-unix/bin/python -m pip install -r backend/requirements.txt pyinstaller
else
  .venv-unix/bin/python -m pip install pyinstaller
fi

if [ ! -d "frontend/dist" ]; then
  (cd frontend && npm install && npm run build)
fi

.venv-unix/bin/python -m PyInstaller --clean --noconfirm nse_scanner.spec

# Optional: package into a macOS .dmg installer if hdiutil is present
if command -v hdiutil >/dev/null 2>&1 && [ -d "dist/NSE Scanner.app" ]; then
  hdiutil create -volname "NSE Scanner" -srcfolder "dist/NSE Scanner.app" -ov -format UDZO "dist/NSE-Scanner-macOS.dmg"
  echo "Created: dist/NSE Scanner.app and dist/NSE-Scanner-macOS.dmg"
fi
