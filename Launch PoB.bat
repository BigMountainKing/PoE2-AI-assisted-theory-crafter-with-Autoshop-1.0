@echo off
setlocal
if not exist "%~dp0vendor\pob\portable\Path of Building-PoE2.exe" (
    echo Run .\setup-pob.ps1 from PowerShell in the project folder first.
    pause
    exit /b 1
)
pushd "%~dp0vendor\pob\portable" || exit /b 1
start "" "Path of Building-PoE2.exe"
popd
