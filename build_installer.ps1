<#
.SYNOPSIS
  Builds the Oudex Flow installer in installer_out.

.DESCRIPTION
  1. Reads the version, APP_VERSION of oudex_dossierflow\constants.py.
  2. Builds the program with PyInstaller, in dist\Oudex Flow.
  3. Builds the installer with Inno Setup 6, and shows its SHA-256 for the update manifest.

  The public installer is Oudex_Flow_Setup_<version>.exe. When manifest.private.json exists it is
  shipped too, and the installer is "Oudex Flow Setup.exe", the name used on the update server:
  it holds private addresses, do not publish it.

  Nothing is downloaded unless -InstallTools is given.

.PARAMETER Python
  The interpreter to use. By default the first one that has every package, among
  .venv_qt, .venv, "py -3" and "python".

.PARAMETER InstallTools
  First install or update PyInstaller and the packages of requirements.txt with pip.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -NoProfile -File .\build_installer.ps1
#>
[CmdletBinding()]
param(
  [string]$ProjectRoot,
  [string]$Python,
  [switch]$InstallTools
)

$ErrorActionPreference = 'Stop'
if (-not $ProjectRoot) { $ProjectRoot = $PSScriptRoot }   # still empty in the param block of Windows PowerShell
$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).ProviderPath
$IssPath = Join-Path $ProjectRoot 'OudexDossierFlow.iss'
$PublicManifest = Join-Path $ProjectRoot 'manifest.json'
$PrivateManifest = Join-Path $ProjectRoot 'manifest.private.json'

# --- Python -----------------------------------------------------------------
function Invoke-Quietly([string]$Exe, [string[]]$Arguments) {
  # Windows PowerShell turns the error output of a program into an error of the script.
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'SilentlyContinue'
  try { $output = & $Exe @Arguments 2>$null } finally { $ErrorActionPreference = $previous }
  if ($LASTEXITCODE -eq 0) { return $output }
}

function Get-PythonCandidates {
  if ($Python) { return $Python }
  foreach ($folder in '.venv_qt', '.venv') {
    $exe = Join-Path $ProjectRoot "$folder\Scripts\python.exe"
    if (Test-Path -LiteralPath $exe) { $exe }
  }
  $whoAmI = 'import sys; print(sys.executable)'
  if (Get-Command py -ErrorAction SilentlyContinue) { Invoke-Quietly 'py' @('-3', '-c', $whoAmI) }
  if (Get-Command python -ErrorAction SilentlyContinue) { Invoke-Quietly 'python' @('-c', $whoAmI) }
}

function Find-Python {
  $recent = 'import sys; assert sys.version_info >= (3, 12); print(1)'
  $complete = "import sys, importlib.util as u; assert sys.version_info >= (3, 12); " +
    "assert all(u.find_spec(name) for name in 'PySide6 openpyxl xlsxwriter docx PyInstaller'.split()); print(1)"
  foreach ($exe in @(Get-PythonCandidates)) {
    if ($InstallTools) {
      if (-not (Invoke-Quietly $exe @('-c', $recent))) { continue }
      & $exe -m pip install --upgrade pyinstaller -r (Join-Path $ProjectRoot 'requirements.txt') | Out-Host
      if ($LASTEXITCODE -ne 0) { throw "pip could not install the packages in $exe" }
    }
    if (Invoke-Quietly $exe @('-c', $complete)) { return $exe }
  }
  throw 'No Python 3.12 or later has PyInstaller and the packages of requirements.txt. Run this script again with -InstallTools to download them.'
}

# --- Version ----------------------------------------------------------------
function Get-Version {
  $constants = [System.IO.File]::ReadAllText((Join-Path $ProjectRoot 'oudex_dossierflow\constants.py'))
  $found = [regex]::Match($constants, '(?m)^APP_VERSION = "(\d+\.\d+\.\d+)"')
  if (-not $found.Success) { throw 'constants.py must have one line such as APP_VERSION = "4.5.0"' }
  return $found.Groups[1].Value
}

# --- Program ----------------------------------------------------------------
function Build-Program([string]$Exe) {
  $files = [ordered]@{
    $PublicManifest                                  = '.'
    (Join-Path $ProjectRoot 'OudexDossierFlow.ico')  = '.'
    (Join-Path $ProjectRoot 'assets\chevron.png')    = 'assets'
    (Join-Path $ProjectRoot 'assets\chevron_dark.png') = 'assets'
    (Join-Path $ProjectRoot 'assets\check_light.png') = 'assets'
    (Join-Path $ProjectRoot 'assets\check_dark.png') = 'assets'
    (Join-Path $ProjectRoot 'assets\logo.png')       = 'assets'
    (Join-Path $ProjectRoot 'assets\mark.png')       = 'assets'
    (Join-Path $ProjectRoot 'LICENSE.txt')           = '.'
    (Join-Path $ProjectRoot 'THIRD_PARTY_NOTICES.md') = '.'
  }
  foreach ($language in 'EN', 'FR', 'AR') { $files[(Join-Path $ProjectRoot "docs\Oudex_Flow_User_Guide_$language.pdf")] = 'docs' }
  if (Test-Path -LiteralPath $PrivateManifest) { $files[$PrivateManifest] = '.' }
  $arguments = @('--noconfirm', '--clean', '--noconsole', '--name', 'Oudex Flow', '--icon', (Join-Path $ProjectRoot 'OudexDossierFlow.ico'))
  foreach ($path in $files.Keys) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Missing: $path" }
    $arguments += '--add-data', "$path;$($files[$path])"
  }
  # Optional helpers of other packages. Without this, the result would depend on what this computer has.
  foreach ($module in 'tkinter', 'numpy', 'pandas', 'PIL', 'matplotlib', 'pywin', 'win32ui', 'PySide6.QtNetwork', 'PySide6.QtSvg', 'PySide6.QtPdf', 'PySide6.QtQml') {
    $arguments += '--exclude-module', $module
  }

  Push-Location $ProjectRoot
  try {
    & $Exe -m PyInstaller @arguments (Join-Path $ProjectRoot 'OudexFlow.py') | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
  }
  finally { Pop-Location }
}

# --- Installer --------------------------------------------------------------
function Build-Installer([string]$Name, [string]$Version, [bool]$Private) {
  $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it from https://jrsoftware.org/isinfo.php' }
  $internal = @(if ($Private) { '/DInternal' })
  & $iscc /Qp "/F$Name" "/DAppVersion=$Version" @internal $IssPath | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
  return Join-Path $ProjectRoot "installer_out\$Name.exe"
}

$exe = Find-Python
Write-Host "Python: $exe"
$version = Get-Version
$private = Test-Path -LiteralPath $PrivateManifest
$name = if ($private) { 'Oudex Flow Setup' } else { "Oudex_Flow_Setup_$version" }
Write-Host "Version: $version, installer: $name.exe"

Build-Program $exe
$setup = Build-Installer $name $version $private
Write-Host ''
Write-Host "Installer: $setup"
# Not Get-FileHash: it is missing when this script is started from PowerShell 7.
$bytes = [System.Security.Cryptography.SHA256]::Create().ComputeHash([System.IO.File]::ReadAllBytes($setup))
Write-Host "SHA-256:   $(-join ($bytes | ForEach-Object { $_.ToString('X2') }))"
if ($private) { Write-Warning 'This installer holds private addresses: do not publish it.' }
