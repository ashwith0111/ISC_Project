@echo off
REM MedSecure AI frontend launcher. Open https://localhost:5173 when it is ready.
cd /d "%~dp0frontend"
if not exist node_modules call npm install
call npm run dev
