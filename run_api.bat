@echo off
title Masarak AI Engine Microservice (Port 8000)
cd /d "%~dp0"
set "PY_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0venv\Scripts\python.exe" set "PY_EXE=%~dp0venv\Scripts\python.exe"
if exist "%USERPROFILE%\ai_engine_venv\Scripts\python.exe" set "PY_EXE=%USERPROFILE%\ai_engine_venv\Scripts\python.exe"
echo ================================================================================
echo Starting Masarak (مسارك) AI Engine on http://localhost:8000
echo Server is initializing... Browser will open automatically once ready!
echo ================================================================================
"%PY_EXE%" run_api.py
pause
