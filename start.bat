@echo off
echo ======================================
echo  KI Lagerhaltung - Baden Hackt 2026
echo ======================================
echo.

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python nicht gefunden. Bitte Python 3.10+ installieren.
    pause
    exit /b 1
)

REM Install dependencies if needed
echo [1/3] Pruefe Abhaengigkeiten...
pip install -q -r backend\requirements.txt

REM Start backend
echo [2/3] Starte Backend (FastAPI) auf http://localhost:8000
start "KI Lager Backend" cmd /k "cd backend && python -m uvicorn main:app --reload --port 8000"

REM Wait a moment
timeout /t 2 /nobreak >nul

REM Open browser
echo [3/3] Oeffne Browser...
start http://localhost:8000

echo.
echo Backend laeuft auf: http://localhost:8000
echo API Docs:          http://localhost:8000/docs
echo.
echo Druecke eine Taste zum Beenden des Backends...
pause
taskkill /f /fi "WINDOWTITLE eq KI Lager Backend" >nul 2>&1
