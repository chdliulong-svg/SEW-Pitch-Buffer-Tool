@echo off
setlocal EnableExtensions

rem 启动 Electron + Python sidecar 桌面版。
rem 注意：WorkBuddy 等宿主可能设置 ELECTRON_RUN_AS_NODE=1，
rem 会让 electron.exe 退化成普通 Node 进程，因此这里显式清空。

set "ELECTRON_RUN_AS_NODE="
set "ROOT=%~dp0"
set "APP=%ROOT%electron"
set "EXE=%APP%\node_modules\electron\dist\electron.exe"
set "SIDECAR=%ROOT%build\spot-sidecar-dist\spot-sidecar\spot-sidecar.exe"
if not exist "%SIDECAR%" set "SIDECAR=%ROOT%dist\Electron桌面版\win-unpacked\resources\sidecar\spot-sidecar.exe"

if not exist "%EXE%" (
    echo [ERROR] Electron not installed: %EXE%
    echo         Run: node npm-cli.js --prefix "%APP%" install
    pause
    exit /b 1
)

if not exist "%SIDECAR%" (
    echo [ERROR] Python sidecar not found: %SIDECAR%
    echo         Build web_sidecar.py with PyInstaller first.
    pause
    exit /b 1
)

set "PITCH_ELECTRON_SIDECAR=%SIDECAR%"
cd /d "%APP%"
start "" "%EXE%" --no-sandbox --disable-gpu .
endlocal
