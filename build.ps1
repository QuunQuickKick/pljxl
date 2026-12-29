#requires -Version 5.1
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 QQK
<#
.SYNOPSIS
  Builds libjxl (static encoder/decoder/threads libraries) and the pljxl
  front-end pljxl.exe for Windows x64 and packages them into .\dist.

.DESCRIPTION
  Requirements:
    * Visual Studio 2022 Build Tools (or VS 2022) with the C++ x64 toolchain
      and the bundled CMake + Ninja (both ship with the VS installer).
    * Git, PowerShell 5.1+.
  No NASM, vcpkg or system libraries are needed: Highway, Brotli and skcms
  come from the libjxl submodules.

.PARAMETER Clean
  Remove .\build and .\dist before building.

.PARAMETER SkipTests
  Do not run the Python end-to-end tests after packaging.

.NOTES
  The version is read from the repository-root VERSION file (single source of
  truth). Use tools\release.ps1 to update the version and create a release tag.
#>
[CmdletBinding()]
param(
  [switch]$Clean,
  [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$libjxlSrc = Join-Path $root 'libjxl'
$buildDir = Join-Path $root 'build'
$distDir = Join-Path $root 'dist'

# Version: single source of truth is the repository-root VERSION file.
$versionFile = Join-Path $root 'VERSION'
if (-not (Test-Path -LiteralPath $versionFile)) {
  Write-Host 'ERROR: VERSION file not found.' -ForegroundColor Red
  exit 1
}
$pljxlVersion = ([System.IO.File]::ReadAllText($versionFile)).Trim()
if ($pljxlVersion -notmatch '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$') {
  Write-Host "ERROR: invalid version '$pljxlVersion' in VERSION (expected SemVer such as 0.1.0)" -ForegroundColor Red
  exit 1
}

function Write-Step([string]$msg) {
  Write-Host ''
  Write-Host "=== $msg ===" -ForegroundColor Cyan
}

function Fail([string]$msg) {
  Write-Host "ERROR: $msg" -ForegroundColor Red
  exit 1
}

# Verify VERSION / README.md / docs\build.md consistency before building.
$checkVersionScript = Join-Path $root 'tools\check-version.ps1'
if (-not (Test-Path -LiteralPath $checkVersionScript)) { Fail 'tools\check-version.ps1 not found.' }
& $checkVersionScript
if ($LASTEXITCODE -ne 0) { Fail 'version consistency check failed.' }

# Verify that the vendored common core matches its fixed-commit pin file.
$checkCommonScript = Join-Path $root 'common\pltools-common\tools\check-import.ps1'
if (-not (Test-Path -LiteralPath $checkCommonScript)) { Fail 'common core check-import.ps1 not found.' }
& $checkCommonScript
if ($LASTEXITCODE -ne 0) { Fail 'common core snapshot check failed.' }

# --- Locate Visual Studio Build Tools --------------------------------------
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path $vswhere)) { Fail 'vswhere.exe not found. Install Visual Studio 2022 Build Tools.' }
$vsPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsPath) { Fail 'No Visual Studio installation with the C++ x64 toolchain was found.' }
$vsPath = ($vsPath | Select-Object -First 1).Trim()
$vsDevCmd = Join-Path $vsPath 'Common7\Tools\VsDevCmd.bat'
$cmake = Join-Path $vsPath 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe'
$ninja = Join-Path $vsPath 'Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe'
if (-not (Test-Path $cmake)) { $cmake = (Get-Command cmake -ErrorAction SilentlyContinue).Source }
if (-not (Test-Path $ninja)) { $ninja = (Get-Command ninja -ErrorAction SilentlyContinue).Source }
if (-not $cmake -or -not $ninja) { Fail 'cmake.exe / ninja.exe not found.' }
if (-not (Test-Path $vsDevCmd)) { Fail "VsDevCmd.bat not found at $vsDevCmd" }

Write-Host "Visual Studio : $vsPath"
Write-Host "CMake         : $cmake"
Write-Host "Ninja         : $ninja"
Write-Host "Version       : $pljxlVersion"

function Invoke-DevStep {
  param([string]$Name, [string]$CommandLine)
  $bat = Join-Path $env:TEMP ("pljxl_build_step_" + [guid]::NewGuid().ToString('N') + ".bat")
  $log = Join-Path $buildDir "$Name.log"
  if (-not (Test-Path $buildDir)) { New-Item -ItemType Directory -Path $buildDir | Out-Null }
  $content = "@echo off`r`ncall `"$vsDevCmd`" -arch=x64 -host_arch=x64 -no_logo >nul 2>&1`r`nif errorlevel 1 exit /b 1`r`n$CommandLine`r`n"
  Set-Content -Path $bat -Value $content -Encoding OEM
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & cmd.exe /d /c "`"$bat`"" *> $log
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $prev
    Remove-Item -Force -ErrorAction SilentlyContinue $bat
  }
  if ($code -ne 0) {
    Write-Host "--- last lines of $log ---" -ForegroundColor Yellow
    Get-Content $log -Tail 40 | ForEach-Object { Write-Host $_ }
    Fail "Step '$Name' failed with exit code $code"
  }
  Write-Host "  $Name : ok"
}

if ($Clean) {
  Write-Step 'Cleaning build/ and dist/'
  foreach ($d in @($buildDir, $distDir)) {
    if (Test-Path $d) { Remove-Item -Recurse -Force $d }
  }
}
if (-not (Test-Path $buildDir)) { New-Item -ItemType Directory -Path $buildDir | Out-Null }

# --- 1. Submodules ----------------------------------------------------------
Write-Step '1/4 Preparing libjxl submodules'
if (-not (Test-Path (Join-Path $libjxlSrc 'CMakeLists.txt'))) {
  if (Test-Path (Join-Path $root '.git')) {
    Write-Host '  initializing libjxl submodule ...'
    & git -C $root submodule update --init --depth 1 --recommend-shallow libjxl
    if ($LASTEXITCODE -ne 0) { Fail 'git submodule update --init libjxl failed' }
  }
}
if (-not (Test-Path (Join-Path $libjxlSrc 'CMakeLists.txt'))) {
  Fail "libjxl source tree not found at $libjxlSrc. Run 'git submodule update --init --depth 1 libjxl' first."
}
$needed = @('third_party/highway', 'third_party/brotli', 'third_party/skcms')
$status = & git -C $libjxlSrc submodule status 2>&1
if ($LASTEXITCODE -ne 0) { Fail 'git submodule status failed in libjxl' }
$missing = @()
foreach ($line in $status) {
  if ($line -match '^-') {
    $path = ($line -split '\s+')[1]
    if ($needed -contains $path) { $missing += $path }
  }
}
if ($missing.Count -gt 0) {
  Write-Host "  initializing: $($missing -join ', ')"
  & git -C $libjxlSrc submodule update --init --depth 1 --recommend-shallow @missing
  if ($LASTEXITCODE -ne 0) { Fail 'git submodule update failed in libjxl' }
} else {
  Write-Host '  all required submodules are present'
}

# --- 2. libjxl (static) -----------------------------------------------------
Write-Step '2/4 Building libjxl (static, MSVC /MT)'
$rootFwd = $root -replace '\\', '/'
$trimInclude = (Join-Path $root 'pljxl\trim_paths.cmake') -replace '\\', '/'
# /d1trimfile keeps the builder's absolute source paths out of the binaries.
$trimArgs = "-DCMAKE_PROJECT_INCLUDE=`"$trimInclude`" -DPLJXL_TRIM_ROOT=`"$rootFwd`""
$libjxlBuild = Join-Path $buildDir 'libjxl'
$libjxlBuildFwd = $libjxlBuild -replace '\\', '/'
$libjxlSrcFwd = $libjxlSrc -replace '\\', '/'
$cfg = @(
  "`"$cmake`" -S `"$libjxlSrcFwd`" -B `"$libjxlBuildFwd`" -G Ninja -DCMAKE_MAKE_PROGRAM=`"$ninja`"",
  '-DCMAKE_BUILD_TYPE=Release',
  '-DBUILD_SHARED_LIBS=OFF',
  '-DJPEGXL_STATIC=ON',
  '-DBUILD_TESTING=OFF',
  '-DJPEGXL_ENABLE_TOOLS=OFF',
  '-DJPEGXL_ENABLE_DEVTOOLS=OFF',
  '-DJPEGXL_ENABLE_BENCHMARK=OFF',
  '-DJPEGXL_ENABLE_EXAMPLES=OFF',
  '-DJPEGXL_ENABLE_DOXYGEN=OFF',
  '-DJPEGXL_ENABLE_MANPAGES=OFF',
  '-DJPEGXL_ENABLE_JNI=OFF',
  '-DJPEGXL_ENABLE_OPENEXR=OFF',
  '-DJPEGXL_ENABLE_SJPEG=OFF',
  '-DJPEGXL_ENABLE_SKCMS=ON',
  '-DJPEGXL_ENABLE_VIEWERS=OFF',
  '-DJPEGXL_ENABLE_PLUGINS=OFF',
  '-DJPEGXL_ENABLE_TCMALLOC=OFF',
  '-DJPEGXL_ENABLE_COVERAGE=OFF',
  '-DJPEGXL_ENABLE_FUZZERS=OFF',
  '-DJPEGXL_ENABLE_TRANSCODE_JPEG=ON',
  '-DJPEGXL_ENABLE_BOXES=ON',
  '-DJPEGXL_WARNINGS_AS_ERRORS=OFF',
  '-DCMAKE_POLICY_VERSION_MINIMUM=3.5',
  $trimArgs
) -join ' '
Invoke-DevStep 'libjxl-configure' $cfg
Invoke-DevStep 'libjxl-build' ("`"$cmake`" --build `"$libjxlBuildFwd`" --target jxl jxl_threads jxl_cms --parallel")

# --- 3. pljxl (PhotoLab-compatible front-end) --------------------------------
Write-Step '3/4 Building pljxl.exe (front-end)'
$wrapperSrc = (Join-Path $root 'pljxl') -replace '\\', '/'
$wrapperBuild = (Join-Path $buildDir 'pljxl') -replace '\\', '/'
Invoke-DevStep 'pljxl-configure' ("`"$cmake`" -S `"$wrapperSrc`" -B `"$wrapperBuild`" -G Ninja -DCMAKE_MAKE_PROGRAM=`"$ninja`" -DCMAKE_BUILD_TYPE=Release -DLIBJXL_ROOT=`"$libjxlSrcFwd`" -DLIBJXL_BUILD=`"$libjxlBuildFwd`" -DCMAKE_POLICY_VERSION_MINIMUM=3.5 $trimArgs")
Invoke-DevStep 'pljxl-build' ("`"$cmake`" --build `"$wrapperBuild`" --parallel")

# --- 4. Package dist/ --------------------------------------------------------
Write-Step '4/4 Packaging dist/'

$libjxlCommit = (& git -C $libjxlSrc rev-parse HEAD 2>$null | Select-Object -First 1)
$libjxlShort = (& git -C $libjxlSrc rev-parse --short=8 HEAD 2>$null | Select-Object -First 1)
$libjxlDate = (& git -C $libjxlSrc show -s --format=%cs HEAD 2>$null | Select-Object -First 1)
if (-not $libjxlCommit) { $libjxlCommit = 'unknown' }
if (-not $libjxlShort) { $libjxlShort = 'unknown' }
if (-not $libjxlDate) { $libjxlDate = 'unknown' }
$jxlCmake = Get-Content (Join-Path $libjxlSrc 'lib\CMakeLists.txt') -Raw
if ($jxlCmake -match 'set\(JPEGXL_MAJOR_VERSION\s+(\d+)\)') { $vMajor = $Matches[1] } else { $vMajor = '0' }
if ($jxlCmake -match 'set\(JPEGXL_MINOR_VERSION\s+(\d+)\)') { $vMinor = $Matches[1] } else { $vMinor = '0' }
if ($jxlCmake -match 'set\(JPEGXL_PATCH_VERSION\s+(\d+)\)') { $vPatch = $Matches[1] } else { $vPatch = '0' }
$libjxlVersion = "$vMajor.$vMinor.$vPatch"

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $buildDir 'jxl-version.txt'), "$libjxlVersion-$libjxlShort", $utf8NoBom)

function Copy-RequiredFile {
  param([string]$Source, [string]$DestDir, [string]$Name)
  if (-not (Test-Path $Source)) { Fail "Missing file: $Source" }
  Copy-Item $Source (Join-Path $DestDir $Name) -Force
}

if (Test-Path $distDir) { Remove-Item -Recurse -Force $distDir }
New-Item -ItemType Directory -Path $distDir | Out-Null
New-Item -ItemType Directory -Path (Join-Path $distDir 'licenses') | Out-Null

$docsSrc = Join-Path $root 'docs'
if (-not (Test-Path $docsSrc)) { Fail "Missing docs directory: $docsSrc" }

Copy-RequiredFile (Join-Path $buildDir 'pljxl\pljxl.exe') $distDir 'pljxl.exe'
Copy-RequiredFile (Join-Path $root 'pljxl\pljxl.ini') $distDir 'pljxl.ini'
Copy-RequiredFile (Join-Path $root 'README.md') $distDir 'README.md'
Copy-RequiredFile (Join-Path $root 'LICENSE') $distDir 'LICENSE'
Copy-RequiredFile (Join-Path $root 'THIRD_PARTY_NOTICES.md') $distDir 'THIRD_PARTY_NOTICES.md'
Copy-Item $docsSrc (Join-Path $distDir 'docs') -Recurse -Force
Copy-RequiredFile (Join-Path $root 'common\pltools-common\LICENSE') (Join-Path $distDir 'licenses') 'LICENSE.pltools-common'

# pljxl.exe links libjxl + Highway + Brotli + skcms.
$mainLicenses = @(
  @((Join-Path $libjxlSrc 'LICENSE'), 'jxl-LICENSE'),
  @((Join-Path $libjxlSrc 'PATENTS'), 'jxl-PATENTS'),
  @((Join-Path $libjxlSrc 'third_party\highway\LICENSE'), 'LICENSE.highway'),
  @((Join-Path $libjxlSrc 'third_party\brotli\LICENSE'), 'LICENSE.brotli'),
  @((Join-Path $libjxlSrc 'third_party\skcms\LICENSE'), 'LICENSE.skcms')
)
foreach ($l in $mainLicenses) {
  Copy-RequiredFile $l[0] (Join-Path $distDir 'licenses') $l[1]
}

# Verify that the packaged executable reports the version from VERSION.
$versionOut = (& (Join-Path $distDir 'pljxl.exe') --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $versionOut.StartsWith("pljxl $pljxlVersion ")) {
  Fail "binary version check failed: expected 'pljxl $pljxlVersion ...', got '$versionOut'"
}

Write-Host ''
Write-Host '  dist\ (pljxl)'
Get-ChildItem $distDir -File | Sort-Object Name | ForEach-Object {
  Write-Host ("    {0,-24} {1,12:N0} bytes" -f $_.Name, $_.Length)
}
Write-Host ("    licenses/                {0} files" -f (Get-ChildItem (Join-Path $distDir 'licenses')).Count)
Write-Host ("  libjxl version string: {0} (commit {1}, {2})" -f $libjxlVersion, $libjxlShort, $libjxlDate)
Write-Host ("  pljxl version: {0}" -f $pljxlVersion)

# --- Optional tests ----------------------------------------------------------
if (-not $SkipTests) {
  $venvPy = Join-Path $root '.venv\Scripts\python.exe'
  if (Test-Path $venvPy) {
    Write-Step 'Running tests'
    if (-not (Test-Path (Join-Path $root 'tests\data\photo_srgb_16.tif'))) {
      Write-Host '  generating tests/data ...'
      & $venvPy (Join-Path $root 'tests\make_testdata.py')
      if ($LASTEXITCODE -ne 0) { Fail 'tests\make_testdata.py failed' }
    }
    & $venvPy (Join-Path $root 'tests\run_tests.py')
    if ($LASTEXITCODE -ne 0) { Fail 'tests failed' }
  } else {
    Write-Host '(.venv not found: skipping Python tests)'
    Write-Host '  To run tests: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r tests\requirements.txt; .\build.ps1'
  }
}

Write-Host ''
Write-Host "Build complete. Binaries are in: $distDir" -ForegroundColor Green
