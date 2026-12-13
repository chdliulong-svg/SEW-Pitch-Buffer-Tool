@echo off
setlocal EnableExtensions

rem ============================================================
rem  Pitch Buffer Analysis - Desktop launcher
rem
rem  Picks the first Python that can actually import PySide6 +
rem  pyqtgraph.  Candidates are tried in order:
rem    1) project .venv          (used only if it has the GUI deps)
rem    2) py -3 launcher         (resolved to a real exe path)
rem    3) python on PATH
rem    4) common install locations
rem ============================================================

set "ROOT=%~dp0"
set "SRC=%ROOT%src"

if not exist "%SRC%\desktop_app.py" (
    echo [ERROR] Application not found: %SRC%\desktop_app.py
    pause
    exit /b 1
)

set "PY="
call :probe "%ROOT%.venv\Scripts\python.exe"
if not defined PY call :probe_pylauncher
if not defined PY call :probe "python"
if not defined PY call :probe "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :probe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY call :probe "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY call :probe "C:\Program Files\Python313\python.exe"
if not defined PY call :probe "C:\Program Files\Python312\python.exe"
if not defined PY call :probe "C:\Program Files\Python311\python.exe"

if not defined PY (
    echo [ERROR] No Python with PySide6 + pyqtgraph was found.
    echo.
    echo         Install them with either:
    echo             py -3 -m pip install PySide6 pyqtgraph
    echo         or into the project venv:
    echo             .venv\Scripts\python.exe -m pip install PySide6 pyqtgraph
    echo.
    pause
    exit /b 1
)

echo [INFO] Using: %PY%
cd /d "%SRC%"
"%PY%" desktop_app.py %*
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo [ERROR] Application exited with code %RC%
    pause
)

endlocal & exit /b %RC%


rem ---- helper: set PY if candidate exe imports both GUI deps ----
:probe
set "CAND=%~1"
if "%CAND%"=="" exit /b 0
if not exist "%CAND%" exit /b 0
"%CAND%" -c "import PySide6, pyqtgraph" >nul 2>&1
if errorlevel 1 exit /b 0
set "PY=%CAND%"
exit /b 0

rem ---- helper: resolve the "py -3" launcher to a real exe path ----
:probe_pylauncher
set "PYPATH="
for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYPATH=%%P"
if not defined PYPATH exit /b 0
call :probe "%PYPATH%"
exit /b 0
