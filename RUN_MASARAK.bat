@echo off
title Masarak AI Suite Launcher
cd /d "%~dp0"
set "PY_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0venv\Scripts\python.exe" set "PY_EXE=%~dp0venv\Scripts\python.exe"
if exist "%USERPROFILE%\ai_engine_venv\Scripts\python.exe" set "PY_EXE=%USERPROFILE%\ai_engine_venv\Scripts\python.exe"
cls
echo ================================================================================
echo             MASARAK (مسارك) - GRADUATION PROJECT LAUNCHER (2026)
echo ================================================================================
echo.
echo   Using Python: %PY_EXE%
echo.
echo   [1] Launch Web Dashboard (Streamlit UI on http://localhost:8501)
echo   [2] Launch Backend API Microservice (FastAPI on http://localhost:8000/docs)
echo   [3] Launch BOTH (Full Stack: Dashboard + Backend API)
echo   [4] Run Full Test Suite (Verify 100%% Health)
echo   [0] Exit
echo.
echo ================================================================================
set /p opt="Enter your choice (1, 2, 3, or 4): "

if "%opt%"=="1" goto run_ui
if "%opt%"=="2" goto run_api
if "%opt%"=="3" goto run_both
if "%opt%"=="4" goto run_tests
if "%opt%"=="0" exit
goto end

:run_ui
echo.
echo Launching Masarak Streamlit Web Dashboard...
start http://localhost:8501
"%PY_EXE%" -m streamlit run app.py
goto end

:run_api
echo.
echo Launching Masarak FastAPI Microservice...
"%PY_EXE%" run_api.py
goto end

:run_both
echo.
echo Launching Full Stack (Dashboard + Backend API)...
start "Masarak API Server (:8000)" cmd /c "cd /d "%~dp0" && "%PY_EXE%" run_api.py"
start http://localhost:8501
"%PY_EXE%" -m streamlit run app.py
goto end

:run_tests
echo.
echo Running Full Test Suite via PyTest...
"%PY_EXE%" -m pytest tests/ -v
echo.
pause
goto end

:end
