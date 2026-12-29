@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || goto failed
if not exist "main.py" goto missing
if not exist "requirements.txt" goto missing
set "EXE=.venv\Scripts\python.exe"
if exist "%EXE%" goto check
echo [1/3] Creating the Flux environment...
py -3.15 --version >nul 2>&1
if not errorlevel 1 goto use315
py --version >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys; print(sys.version)" || goto failed
python -m venv .venv || goto failed
goto check
:use315
py -3.15 -m venv .venv || goto failed
goto check
:usepy
py -m venv .venv || goto failed
:check
if not exist "%EXE%" goto failed
"%EXE%" --version || goto failed
if exist ".venv\flux-0.1.1.ready" goto launch
echo [2/3] Installing packages. Please wait...
"%EXE%" -m pip install -r requirements.txt || goto failed
"%EXE%" -c "import main, engine" || goto failed
echo ready>".venv\flux-0.1.1.ready"
:launch
echo [3/3] Starting Flux...
"%EXE%" main.py || goto failed
popd
exit /b 0
:missing
echo Please extract the entire ZIP before starting Flux.
:failed
echo Flux could not start. Please copy the error above.
pause
exit /b 1
