@echo off
@chcp 65001 >nul
setlocal EnableExtensions

rem ============================================================
rem  Pitch Buffer Analysis - Web launcher
rem  Stops any previous instance on the same port, then starts
rem  the FastAPI web server and opens the browser.
rem
rem  Usage: 启动_Web网页版.bat             default port 8080
rem         启动_Web网页版.bat 9000        custom port
rem ============================================================

set "ROOT=%~dp0"
set "VPY=%ROOT%.venv\Scripts\python.exe"
set "SRC=%ROOT%src"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8080"

if not exist "%VPY%" (
    echo [ERROR] Virtual environment not found: %VPY%
    echo         Please run 01_环境安装.bat first.
    echo.
    pause
    exit /b 1
)

if not exist "%SRC%\web_app.py" (
    echo [ERROR] Web app not found: %SRC%\web_app.py
    pause
    exit /b 1
)

echo ============================================================
echo   Pitch Buffer Analysis - Web Server
echo   Port: %PORT%
echo   Open in browser: http://127.0.0.1:%PORT%
echo   Press Ctrl+C to stop.
echo ============================================================
echo.

echo [1/2] Stopping previous instance on port %PORT% ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port=%PORT%; $killed=0; $seen=@{}; foreach ($round in 1..3) { $owners = @(); netstat -ano | Select-String -Pattern (':' + $port + ' .*LISTENING') | ForEach-Object { $f = ($_.Line.Trim() -split '\s+'); if ($f.Length -ge 5) { $owners += [int]$f[-1] } }; $owners = $owners | Sort-Object -Unique; if (-not $owners) { break }; foreach ($op in $owners) { if ($seen.ContainsKey($op)) { continue }; $seen[$op] = 1; $pr = Get-Process -Id $op -ErrorAction SilentlyContinue; if (-not $pr) { continue }; if ($pr.ProcessName -notmatch '^pythonw?$') { Write-Host ('      [WARN] port ' + $port + ' held by ' + $pr.ProcessName + ' pid=' + $op + ' (not this app), skip'); continue }; Write-Host ('      [stop] ' + $pr.ProcessName + ' pid=' + $op); & taskkill /F /T /PID $op 2>&1 | Out-Null; $killed++ }; for ($i=0; $i -lt 20; $i++) { if (-not (netstat -ano | Select-String -Pattern (':' + $port + ' .*LISTENING'))) { break }; Start-Sleep -Milliseconds 200 } }; $still = netstat -ano | Select-String -Pattern (':' + $port + ' .*LISTENING'); if ($still) { Write-Host ('      [WARN] port ' + $port + ' is still in use:'); $still | ForEach-Object { Write-Host ('             ' + $_.Line.Trim()) }; exit 2 } else { Write-Host ('      [ok] port ' + $port + ' is free (stopped ' + $killed + ' process(es))'); exit 0 }"

if errorlevel 1 (
    echo.
    echo [ERROR] Port %PORT% is still occupied, cannot start.
    echo         Close the program holding the port, or run: 启动_Web网页版.bat 9000
    echo.
    pause
    exit /b 1
)

echo.
echo [2/2] Starting server ...
echo.

rem open browser after a short delay (server needs time to boot)
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:%PORT%"

cd /d "%SRC%"
"%VPY%" web_app.py --host 127.0.0.1 --port %PORT%

set "RC=%ERRORLEVEL%"
echo.
echo [Server stopped] code=%RC%
pause
endlocal & exit /b %RC%
