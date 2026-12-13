@echo off
@chcp 65001 >nul
setlocal EnableExtensions

rem ============================================================
rem  Pitch Buffer Analysis - Web Desktop (pywebview) build script
rem  Output: dist\pywebview桌面版\SPOT_V<version>.exe
rem ============================================================

set "ROOT=%~dp0"
set "VPY=%ROOT%.venv\Scripts\python.exe"
set "SRC=%ROOT%src"
set "OUTDIR=%ROOT%dist\pywebview桌面版"

if not exist "%VPY%" (
    echo [ERROR] Virtual environment not found: %VPY%
    echo         Please run 01_环境安装.bat first.
    pause
    exit /b 1
)

if not exist "%SRC%\web_desktop.py" (
    echo [ERROR] Launcher not found: %SRC%\web_desktop.py
    pause
    exit /b 1
)

for /f "delims=" %%v in ('"%VPY%" -c "import sys;sys.path.insert(0,r'%SRC%');import paths;v=paths.APP_VERSION.lstrip('vV');print('V'+v)" 2^>nul') do set "APPVER=%%v"
if not defined APPVER set "APPVER=V2.5.0"

echo ============================================================
echo   Building Web Desktop exe with pywebview
echo   Spec   : %ROOT%SPOT.spec
echo   Output : %OUTDIR%\SPOT_%APPVER%.exe
echo ============================================================
echo.

if exist "%OUTDIR%" rmdir /s /q "%OUTDIR%"
mkdir "%OUTDIR%" >nul 2>&1

if exist "%ROOT%SPOT.spec" (
  "%VPY%" -m PyInstaller --noconfirm --distpath "%OUTDIR%" "%ROOT%SPOT.spec"
) else (
  "%VPY%" -m PyInstaller --noconfirm --onefile --windowed --distpath "%OUTDIR%" ^
    --name "SPOT_%APPVER%" ^
    --paths "%SRC%" ^
    --add-data "%ROOT%web;web" ^
    --add-data "%ROOT%resources;resources" ^
    --add-data "%ROOT%samples;samples" ^
    --hidden-import uvicorn.logging ^
    --hidden-import uvicorn.loops.auto ^
    --hidden-import uvicorn.protocols.http.auto ^
    --hidden-import uvicorn.protocols.websockets.auto ^
    --hidden-import uvicorn.lifespan.on ^
    --hidden-import webview.platforms.edgechromium ^
    --hidden-import webview.platforms.winforms ^
    --exclude-module PySide6 ^
    --exclude-module qtpy ^
    --exclude-module shiboken6 ^
    --collect-all uvicorn ^
    --collect-all webview ^
    "%SRC%\web_desktop.py"
)

set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    echo [OK] Build finished: %OUTDIR%\SPOT_%APPVER%.exe
) else (
    echo [ERROR] Build failed, code=%RC%
)
pause
endlocal & exit /b %RC%
