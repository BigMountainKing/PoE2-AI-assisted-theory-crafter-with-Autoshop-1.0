#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Verify,
    [string]$BuildSource,
    [string]$League
)

$ErrorActionPreference = 'Stop'
if ($CheckOnly -and $Verify) { throw 'Choose either -CheckOnly or -Verify.' }
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'The PoE2 workbench requires 64-bit Windows.'
}

function Find-WorkbenchPython {
    # A newly installed interpreter may not be on this shell's PATH yet.
    $userPython = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    $candidates = @(Get-Command -Name py.exe, python.exe -CommandType Application -All -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Source)
    if (Test-Path -LiteralPath $userPython -PathType Leaf) { $candidates += $userPython }
    $probe = "import sys, sysconfig; sys.exit(0 if sys.version_info >= (3, 11) and sysconfig.get_platform() == 'win-amd64' else 1)"
    foreach ($exe in $candidates) {
        # Skip the Microsoft Store placeholder on a clean Windows installation.
        if ($exe -eq (Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\python.exe')) { continue }
        $prefix = @()
        if ([IO.Path]::GetFileName($exe) -eq 'py.exe') { $prefix = @('-3') }
        try {
            & $exe @prefix -I -S -c $probe 2>$null
            if ($LASTEXITCODE -eq 0) {
                return [PSCustomObject]@{ Command = $exe; Prefix = $prefix }
            }
        } catch {
            # An unusable launcher should not hide a working python.exe.
            continue
        }
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    # Keep the Python launcher from installing an interpreter during a check.
    $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'
    $install = -not ($CheckOnly -or $Verify)
    Write-Host 'Checking for 64-bit Python 3.11 or newer...'
    $python = Find-WorkbenchPython
    if (-not $python -and $install) {
        $winget = Get-Command -Name winget.exe -CommandType Application -ErrorAction SilentlyContinue
        if (-not $winget) {
            throw 'Windows Package Manager is unavailable. Install App Installer or x64 Python 3.12 and rerun bootstrap.ps1.'
        }
        Write-Host 'Installing x64 Python 3.12 for your Windows account with WinGet...'
        & $winget.Source install --id Python.Python.3.12 --exact --source winget --scope user --architecture x64 --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
        if ($LASTEXITCODE -ne 0) { throw "WinGet failed with exit code $LASTEXITCODE. Check the output above and rerun bootstrap.ps1." }
        $python = Find-WorkbenchPython
    }
    if (-not $python) {
        throw 'Could not find working x64 Python 3.11 or newer. Open a new terminal and run bootstrap.ps1 without switches to install.'
    }
    Write-Host "Using Python via $($python.Command)"
    if ($install) {
        Write-Host 'Preparing portable Path of Building 2 and its calculation engine...'
        & (Join-Path $PSScriptRoot 'setup-pob.ps1')
    }

    $arguments = @($python.Prefix) + @('-m', 'arena.onboard')
    if ($CheckOnly) { $arguments += '--check-only' }
    if ($Verify) { $arguments += '--verify' }
    if ($BuildSource) { $arguments += @('--build', $BuildSource) }
    if ($League) { $arguments += @('--league', $League) }
    Write-Host 'Checking the PoE2 workbench...'
    & $python.Command @arguments
    $result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $result
