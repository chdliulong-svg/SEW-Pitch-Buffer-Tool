@echo off
@chcp 65001 >nul
setlocal EnableExtensions

rem ============================================================
rem  SPOT automated test
rem  Usage: 02_运行测试.bat              use latest .sec in samples\
rem         02_运行测试.bat <file.sec>   use the given file
rem ============================================================

set "ROOT=%~dp0"
set "VPY=%ROOT%.venv\Scripts\python.exe"

if not exist "%VPY%" (
    echo [ERROR] Virtual environment not found. Run 01_环境安装.bat first.
    pause
    exit /b 1
)

cd /d "%ROOT%src"
set "RC=0"
"%VPY%" -c "import PySide6" >nul 2>nul
if not errorlevel 1 (
    "%VPY%" test_buffer.py %*
    set "RC=%ERRORLEVEL%"
) else (
    echo [SKIP] 未安装 PySide6，跳过旧版 test_buffer.py（可按 requirements-legacy.txt 安装后运行）
)

if exist "%ROOT%src\test_webapp.py" (
    echo.
    echo ============================================================
    echo   Web API 回归测试
    echo ============================================================
    "%VPY%" test_webapp.py
    if errorlevel 1 set "RC=1"
)

if exist "%ROOT%src\test_user_data.py" (
    echo.
    echo ============================================================
    echo   打包版资源同步测试
    echo ============================================================
    "%VPY%" test_user_data.py
    if errorlevel 1 set "RC=1"
)

if exist "%ROOT%src\test_csv.py" (
    echo.
    echo ============================================================
    echo   解密宽表 CSV 支持测试
    echo ============================================================
    "%VPY%" test_csv.py
    if errorlevel 1 set "RC=1"
)

rem ---------- Web 前端逻辑测试（需要 node，可选）----------
if exist "%ROOT%src\test_frontend.js" (
    where node >nul 2>nul
    if not errorlevel 1 (
        echo.
        echo ============================================================
        echo   Web 前端测试（拖放打开文件）
        echo ============================================================
        pushd "%ROOT%"
        node src\test_frontend.js
        if errorlevel 1 set "RC=1"
        node src\test_plotly.js
        if errorlevel 1 set "RC=1"
        popd
    ) else (
        echo.
        echo [SKIP] 未找到 node，跳过前端测试（不影响桌面版）
    )
)

echo.
pause
endlocal & exit /b %RC%
