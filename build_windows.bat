@echo off
setlocal
cd /d "%~dp0"

echo Building frontend...
pushd frontend
call npm run build
if errorlevel 1 exit /b 1
popd

echo Building Windows NSE-Scanner.exe ...
".venv\Scripts\python.exe" -m PyInstaller --clean --noconfirm nse_scanner.spec
if errorlevel 1 exit /b 1

echo Done: dist\NSE-Scanner.exe
pause
