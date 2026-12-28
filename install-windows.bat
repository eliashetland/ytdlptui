@echo off
rem Installs everything ytdlptui needs on Windows. Safe to run again.
setlocal
where winget >nul 2>nul
if errorlevel 1 (
    echo winget is missing. Install "App Installer" from the Microsoft Store, then try again.
    pause
    exit /b 1
)

rem The programs are listed in winget.json. Errors are not checked, because winget
rem may also report one when a program is already there.
winget import --import-file "%~dp0winget.json"

rem This window doesn't know about a Python that was installed just now.
set "PY=py"
where py >nul 2>nul
if errorlevel 1 set "PY=%LocalAppData%\Programs\Python\Launcher\py.exe"

echo.
echo === windows-curses
"%PY%" -m pip install windows-curses
if errorlevel 1 (
    echo.
    echo That did not work. Close this window and run this file once more.
    pause
    exit /b 1
)

echo.
echo Finished. If nothing above failed, start the app with download-video.bat.
pause
