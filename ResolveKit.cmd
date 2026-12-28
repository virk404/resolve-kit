@echo off
setlocal
title ResolveKit Studio
cd /d "%~dp0"

rem ResolveKit Studio launcher: double-click to open the local click-only app.
rem It starts a tiny local server on 127.0.0.1 and opens your default browser.
rem Keep the window open while you work; close it (or press Ctrl+C) to stop.

set "PY=python"
where python >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
  ) else (
    echo.
    echo   Python 3.11+ was not found on your PC.
    echo   Double-click Setup.cmd first - it installs Python, ffmpeg and everything else.
    echo.
    pause
    exit /b 1
  )
)

"%PY%" "app\server.py" %*
if errorlevel 1 (
  echo.
  echo   The studio server stopped unexpectedly. Read the message above, then press a key.
  pause
)
endlocal
