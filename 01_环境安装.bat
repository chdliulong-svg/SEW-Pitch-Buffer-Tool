@echo off
@chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

rem ============================================================
rem  SPOT - Environment Setup
rem  Creates .venv and installs dependencies.
rem ============================================================

set "ROOT=%~dp0"
cd /d "%ROOT%"

echo ============================================================
echo   SPOT - Environment Setup
echo   Project: %ROOT%
echo ============================================================
echo.

rem ---------- 1. locate python ----------
set "PYEXE="

if exist "%ROOT%.venv\Scripts\python.exe" (
    set "PYEXE=%ROOT%.venv\Scripts\python.exe"
    echo [1/4] Found existing venv, reuse it.
    goto :have_python
)

if exist "%ROOT%.python-path" (
    set /p _PP=<"%ROOT%.python-path"
    if exist "!_PP!" set "PYEXE=!_PP!"
)

if not defined PYEXE (
    for /f "delims=" %%i in ('py -c "import sys;print(sys.executable)" 2^>nul') do (
        if not defined PYEXE set "PYEXE=%%i"
    )
)

if not defined PYEXE (
    for /f "delims=" %%i in ('where python 2^>nul') do (
        if not defined PYEXE set "PYEXE=%%i"
    )
)

if not defined PYEXE (
    echo [ERROR] Python not found.
    echo         Please install Python 3.9+ from https://www.python.org/downloads/
    echo         and make sure it is added to PATH.
    echo.
    pause
    exit /b 1
)

echo [1/4] Python: !PYEXE!
"!PYEXE!" -c "import sys; v=sys.version_info; print('      version: %d.%d.%d' % (v.major,v.minor,v.micro))"
"!PYEXE!" -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.9 or higher is required.
    pause
    exit /b 1
)

:have_python

rem ---------- 2. create venv ----------
if exist "%ROOT%.venv\Scripts\python.exe" (
    echo [2/4] Virtual environment already exists.
) else (
    echo [2/4] Creating virtual environment .venv ...
    "!PYEXE!" -m venv "%ROOT%.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

set "VPY=%ROOT%.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo [ERROR] venv broken: %VPY% not found.
    pause
    exit /b 1
)

rem ---------- 3. install deps ----------
echo [3/4] Upgrading pip ...
"%VPY%" -m pip install --upgrade pip --quiet --disable-pip-version-check

echo [3/4] Installing dependencies ...
echo       PySide6 / pyqtgraph / numpy  (~250MB on first run)
"%VPY%" -m pip install -r "%ROOT%requirements.txt" --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo [WARN] Install failed, retrying with Tsinghua mirror ...
    "%VPY%" -m pip install -r "%ROOT%requirements.txt" --disable-pip-version-check -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. Check your network.
        pause
        exit /b 1
    )
)

rem ---------- 4. verify ----------
echo [4/4] Verifying ...
"%VPY%" -c "import PySide6,pyqtgraph,numpy; print('      PySide6   ' + PySide6.__version__); print('      pyqtgraph ' + pyqtgraph.__version__); print('      numpy     ' + numpy.__version__)"
if errorlevel 1 (
    echo [ERROR] Import check failed.
    pause
    exit /b 1
)
rem Web 版依赖单独检查，便于定位缺失
"%VPY%" -c "import fastapi,uvicorn,multipart; print('      fastapi   ' + fastapi.__version__); print('      uvicorn   ' + uvicorn.__version__)"
if errorlevel 1 (
    echo [ERROR] Web dependencies missing - 启动_Web网页版.bat will not work.
    pause
    exit /b 1
)

if exist "%ROOT%resources\decode.txt" (
    echo       decode.txt OK
) else (
    echo [WARN] Missing resources\decode.txt - buffer decryption will fail!
)

echo.
echo ============================================================
echo   Setup complete.
echo   PySide6 Desktop : 启动_PySide6桌面版.bat
echo   Web             : 启动_Web网页版.bat
echo   Test            : 02_运行测试.bat
echo ============================================================
echo.
pause
exit /b 0
