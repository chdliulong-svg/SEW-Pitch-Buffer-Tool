@echo off
@chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

rem 重新构建 Electron + Python sidecar 免安装便携版 EXE。
rem 清空 WorkBuddy 宿主可能注入的 Electron/Node 环境变量。

set "ELECTRON_RUN_AS_NODE="
set "NODE_OPTIONS="
set "ELECTRON_BUILDER_BINARIES_MIRROR=https://npmmirror.com/mirrors/electron-builder-binaries/"

set "ROOT=%~dp0"
set "VPY=%ROOT%.venv\Scripts\python.exe"
set "APP=%ROOT%electron"
set "CLI=%APP%\node_modules\electron-builder\out\cli\cli.js"
set "SIDECAR_DIST=%ROOT%build\spot-sidecar-dist"
set "OUTDIR=%ROOT%dist\Electron桌面版"

if not exist "%VPY%" (
    echo [ERROR] Virtual environment not found: %VPY%
    echo         Please run 01_环境安装.bat first.
    pause
    exit /b 1
)

if not exist "%CLI%" (
    echo [ERROR] electron-builder not installed: %CLI%
    pause
    exit /b 1
)

if exist "%OUTDIR%" rmdir /s /q "%OUTDIR%"

rem 从 src\paths.py 同步版本号到 electron\package.json，保证打包文件与版本源唯一
for /f "delims=" %%v in ('"%VPY%" -c "import sys;sys.path.insert(0,r'%ROOT%src');import paths;print(paths.APP_VERSION.lstrip('vV'))" 2^>nul') do set "APPVER=%%v"
if defined APPVER (
    cd /d "%APP%"
    node -e "const fs=require('fs'),p='./package.json',j=JSON.parse(fs.readFileSync(p,'utf8'));if(j.version!=='!APPVER!'){j.version='!APPVER!';fs.writeFileSync(p,JSON.stringify(j,null,2)+'\n','utf8');}"
)

echo [1/2] Building Python sidecar (--onedir)...
cd /d "%ROOT%"
"%VPY%" -m PyInstaller --noconfirm --distpath "%SIDECAR_DIST%" "%ROOT%spot-sidecar.spec"
if errorlevel 1 (
    echo [ERROR] Sidecar build failed!
    pause
    exit /b 1
)

echo [2/2] Building Electron Portable EXE (no install required)...
cd /d "%APP%"
node "%CLI%" --win --x64

set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    for /f "delims=" %%v in ('node -p "require('./package.json').version" 2^>nul') do set "APPVER=%%v"
    echo [OK] Portable EXE: %OUTDIR%\SPOT_V!APPVER!.exe
) else (
    echo [ERROR] Build failed, code=%RC%
)
pause
endlocal & exit /b %RC%
