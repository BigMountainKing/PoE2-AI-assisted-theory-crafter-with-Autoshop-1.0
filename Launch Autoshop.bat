@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Opening this project's portable PoB with the local, read-only trade extension.
echo Keep PoB and this window open during searches. Close PoB to end the session.
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m arena.pob_bridge
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m arena.pob_bridge
) else (
    python -m arena.pob_bridge
)
if errorlevel 1 pause
popd
