#Requires -Version 5.1
[CmdletBinding()]
param([switch]$HeadlessOnly)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'Use 64-bit Windows for the PoB2 runtime.'
}

# Both installations use the same release. The portable ZIP omits the two
# upstream headless wrappers, which are fetched from its exact tag revision.
$version = '0.26.0'
$revision = '3d6df1a6600976d50131baa5698e606f31e51db5'
$upstream = 'PathOfBuildingCommunity/PathOfBuilding-PoE2'
$release = "https://github.com/$upstream/releases/download/v$version"
$raw = "https://raw.githubusercontent.com/$upstream/$revision/src"
$vendor = Join-Path $PSScriptRoot 'vendor/pob'
$headless = Join-Path $vendor 'headless'
$portable = Join-Path $vendor 'portable'
$desktopExe = 'Path of Building-PoE2.exe'
$zip = Join-Path $vendor "portable-v$version.zip"
$zipHash = '4dfb354faa4be433d7de7b48478b406c591117d24daab57d10a6db9d0ff96358'
$wrappers = @{
    'HeadlessWrapper.lua' = 'c23402983ee99e683108f3da7182a67837fd76bf3594ae5cb91906ce691e16ad'
    '_SimpleGraphic.def.lua' = '2466cf30b4ebd7633a499374aacba812dc8093c679c6158e47fa8e023e5957fe'
}

function Get-VerifiedPoBFile([string]$Url, [string]$Path, [string]$Hash) {
    $candidate = $Path
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        $candidate = "$Path.$([guid]::NewGuid()).partial"
        Write-Host "Downloading $Url"
        curl.exe --fail --location --proto '=https' --show-error --silent --retry 2 --connect-timeout 20 --output $candidate $Url
        if ($LASTEXITCODE -ne 0) { throw "Download failed for $Url" }
    }
    if ((Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash -ne $Hash) {
        throw "SHA-256 mismatch at $candidate. Verify the file before retrying."
    }
    if ($candidate -ne $Path) {
        [IO.File]::Move($candidate, $Path)
    }
}

function Test-PoBInstallation([string]$Path, [bool]$IsHeadless) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $files = @('manifest.xml', 'GameVersions.lua', 'Data/Gems.lua', 'TreeData/1_0/tree.lua', 'lua51.dll', 'lua/dkjson.lua')
    if ($IsHeadless) { $files += $wrappers.Keys } else { $files += $desktopExe }
    foreach ($file in $files) {
        if (-not (Test-Path -LiteralPath (Join-Path $Path $file) -PathType Leaf)) {
            throw "Incomplete installation at $Path. Missing $file. Existing files are preserved."
        }
    }
    $manifest = [xml](Get-Content -LiteralPath (Join-Path $Path 'manifest.xml') -Raw)
    if ($manifest.PoBVersion.Version.number -ne $version) {
        throw "Expected PoB2 v$version at $Path. Existing files are preserved."
    }
    if ($IsHeadless) {
        foreach ($wrapper in $wrappers.Keys) {
            if ((Get-FileHash -LiteralPath (Join-Path $Path $wrapper) -Algorithm SHA256).Hash -ne $wrappers[$wrapper]) {
                throw "Unexpected $wrapper at $Path. Existing files are preserved."
            }
        }
    }
    return $true
}

function Install-PoBRelease([string]$Path, [bool]$IsHeadless) {
    $staging = Join-Path $vendor ('staging-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $staging | Out-Null
    if ($IsHeadless) {
        # Keep the calculation engine separate from desktop updates, builds and credentials.
        tar.exe -xf $zip -C $staging --exclude '*.exe' --exclude '*.zst' --exclude '*.png' --exclude '*.tga' --exclude '*.webp' --exclude '*.jpg'
    } else {
        tar.exe -xf $zip -C $staging
    }
    if ($LASTEXITCODE -ne 0) { throw "PoB2 extraction failed in $staging." }
    if ($IsHeadless) {
        foreach ($wrapper in $wrappers.Keys) {
            $file = Join-Path $vendor $wrapper
            Get-VerifiedPoBFile "$raw/$wrapper" $file $wrappers[$wrapper]
            Copy-Item -LiteralPath $file -Destination $staging
        }
    }
    if (-not (Test-PoBInstallation $staging $IsHeadless)) { throw 'Missing staging directory.' }
    # Only publish complete installations. Directory.Move refuses to replace an existing directory.
    [IO.Directory]::Move($staging, $Path)
}

New-Item -ItemType Directory -Force -Path $vendor | Out-Null
$needHeadless = -not (Test-PoBInstallation $headless $true)
$needDesktop = -not $HeadlessOnly -and -not (Test-PoBInstallation $portable $false)
if ($needHeadless -or $needDesktop) {
    Get-VerifiedPoBFile "$release/PathOfBuildingCommunity-PoE2-Portable.zip" $zip $zipHash
}
if ($needHeadless) { Install-PoBRelease $headless $true }
Write-Host "PoB2 v$version headless runtime available at $headless"
if ($needDesktop) { Install-PoBRelease $portable $false }
if (-not $HeadlessOnly) {
    Write-Host "PoB2 v$version desktop available at $portable"
}
