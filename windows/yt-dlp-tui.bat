@echo off
rem Double-click to start ytdlptui.
cd /d "%~dp0.."

rem "py" is Python's launcher on Windows; fall back to "python".
set "PYTHON=py"
where py >nul 2>nul || set "PYTHON=python"

%PYTHON% ytdlptui.py %*
if errorlevel 1 (
    echo.
    echo If something is missing, see README.md in the windows folder.
    pause
)
