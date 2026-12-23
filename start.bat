@echo off
setlocal
cd /d "%~dp0"

powershell -NoProfile -Command "try { $r = Invoke-WebRequest -Uri http://127.0.0.1:8765/api/health -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
  echo Debt Bubble Tape is already running at http://127.0.0.1:8765
  exit /b 0
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating the local Python environment...
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Could not create .venv. Install Python 3.12 and try again.
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Could not install the dashboard dependencies.
    exit /b 1
  )
)

echo Debt Bubble Tape: http://127.0.0.1:8765
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8765
