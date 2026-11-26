
@echo off
setlocal
title Streamlit App Launcher

:: Move to the project directory
cd /d "%~dp0"

echo.
echo ========================================
echo       STREAMLIT APP SETUP
echo ========================================
echo.

:: Check Python installation
echo [1/4] Checking Python...

where py >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=py -3"
    goto python_found
)

where python >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=python"
    goto python_found
)

echo ERROR: Python is not installed or not in PATH.
echo Please install Python from https://www.python.org/downloads/
echo.
pause
exit /b 1

:python_found
echo Python found!

:: Create virtual environment if missing
echo.
echo [2/4] Checking virtual environment...

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    %PYTHON% -m venv .venv

    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment.
        pause
        exit /b 1
    )
)

:: Activate virtual environment
call ".venv\Scripts\activate.bat"

:: Install dependencies
echo.
echo [3/4] Installing dependencies...

if exist "requirements.txt" (
    python -m pip install -r requirements.txt

    if errorlevel 1 (
        echo ERROR: Dependency installation failed.
        pause
        exit /b 1
    )
) else (
    echo WARNING: requirements.txt not found!
)

:: Launch Streamlit
echo.
echo [4/4] Starting Streamlit application...
echo.
echo ========================================
echo App is starting...
echo Close this window to stop the app.
echo ========================================
echo.

python -m streamlit run app.py

echo.
echo Application stopped.
pause
