@echo off
title Masarak AI Dashboard (Port 8501)
cd /d "%~dp0"
set "PY_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0venv\Scripts\python.exe" set "PY_EXE=%~dp0venv\Scripts\python.exe"
if exist "%USERPROFILE%\ai_engine_venv\Scripts\python.exe" set "PY_EXE=%USERPROFILE%\ai_engine_venv\Scripts\python.exe"
echo ================================================================================
echo Starting Masarak (مسارك) AI Dashboard on http://localhost:8501
echo Opening Dashboard in your browser ...
echo ================================================================================
start http://localhost:8501
"%PY_EXE%" -m streamlit run app.py
pause
