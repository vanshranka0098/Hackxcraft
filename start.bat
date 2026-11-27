@echo off
title MargDarshak Full-Stack Suite (Backend + GIS Dashboard + Edge AI Admin)
cd /d "%~dp0"
echo =======================================================================
echo   MargDarshak Full-Stack Suite Launcher
echo   - Central FastAPI Backend:    http://localhost:8000
echo   - Municipal GIS Dashboard:    http://localhost:3000
echo   - Edge AI Diagnostic Admin:   http://localhost:8088
echo =======================================================================
node scripts/dev.js
pause
