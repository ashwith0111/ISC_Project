@echo off
REM MedSecure AI backend launcher (works from cmd or by double-click).
REM   start-backend.bat            -> local SQLite database (no PostgreSQL needed)
REM   start-backend.bat postgres   -> PostgreSQL from backend\.env
cd /d "%~dp0backend"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [!] Virtual environment not found. Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
  pause & exit /b 1
)
if /i "%~1"=="postgres" (
  echo [i] Using PostgreSQL from backend\.env
) else (
  set "DATABASE_URL=sqlite:///./medsecure_dev.db"
  echo [i] Using local SQLite database backend\medsecure_dev.db
)
"%PY%" -m alembic upgrade head || goto :fail
"%PY%" scripts\seed.py || goto :fail
echo.
echo [i] Backend: https://localhost:8443/docs   (accept the certificate warning once)
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8443 --ssl-keyfile ..\certs\dev-key.pem --ssl-certfile ..\certs\dev-cert.pem
goto :eof
:fail
echo [!] Startup failed - see the error above.
pause
