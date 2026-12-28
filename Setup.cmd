@echo off
setlocal EnableExtensions
title ResolveKit Setup
cd /d "%~dp0"
chcp 65001 >nul 2>nul

echo.
echo   ResolveKit setup
echo   ===============
echo   This sets up everything ResolveKit needs on this PC:
echo   Python packages, the video engine, your settings and the Resolve menu scripts.
echo   Nothing is uploaded, your videos are never touched, and you can run this again any time.
echo.

rem ---------- 1. Find Python 3.11+ (or offer to install it) ----------
set "PY="
call :try_py python
call :try_py "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
call :try_py "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :try_py "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
call :try_py "%ProgramFiles%\Python313\python.exe"
call :try_py "%ProgramFiles%\Python312\python.exe"
call :try_py "%ProgramFiles%\Python311\python.exe"
if defined PY goto have_python

echo   Python 3.11 or newer was not found on this PC.
echo.
set "ANS="
set /p "ANS=  Install Python 3.11 now using winget? [y/N] "
if /i not "%ANS%"=="y" goto no_python
where winget >nul 2>nul
if errorlevel 1 (
  echo.
  echo   winget is not available on this PC.
  echo   Install Python 3.11 from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
  echo   then double-click Setup.cmd again.
  goto fail
)
winget install -e --id Python.Python.3.11 --accept-source-agreements --accept-package-agreements
call :try_py "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
call :try_py python
if not defined PY (
  echo.
  echo   Python was installed. Close this window and double-click Setup.cmd again to finish.
  goto fail
)

:have_python
echo   Using Python: %PY%
echo.

rem ---------- 2. ffmpeg (video engine) ----------
set "HAS_FF="
where ffmpeg >nul 2>nul
if not errorlevel 1 set "HAS_FF=1"
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe" set "HAS_FF=1"
if defined HAS_FF goto have_ffmpeg

echo   The video engine (ffmpeg) is not installed yet.
echo   It is free and open source, and ResolveKit needs it to read, cut and export video.
echo.
set "ANS="
set /p "ANS=  Install ffmpeg now using winget? [y/N] "
if /i not "%ANS%"=="y" goto have_ffmpeg
where winget >nul 2>nul
if errorlevel 1 (
  echo   winget is not available - install ffmpeg from https://ffmpeg.org/download.html or run Setup.cmd again later.
  goto have_ffmpeg
)
winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links" set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"

:have_ffmpeg
echo.
rem ---------- 3. Packages, settings, Resolve folder, menu scripts, health check ----------
"%PY%" "tools\setup_win.py" %*
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
  echo   Setup finished. Next: double-click ResolveKit.cmd to open the studio.
) else (
  echo   Setup finished, but some items still need attention - see the TO DO lines above.
  echo   Fix them, then run Setup.cmd again. You can also open Setup ^& Help inside the studio.
)
echo.
pause
endlocal & exit /b %RC%

:try_py
if defined PY exit /b 0
set "CAND=%~1"
if not exist "%CAND%" (
  where "%CAND%" >nul 2>nul
  if errorlevel 1 exit /b 0
)
"%CAND%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%CAND%"
exit /b 0

:no_python
echo.
echo   Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
echo   (tick "Add python.exe to PATH"), then double-click Setup.cmd again.
goto fail

:fail
echo.
pause
endlocal & exit /b 1
