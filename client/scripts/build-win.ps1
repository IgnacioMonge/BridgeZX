# Build BridgeZX.exe (Windows) with PyInstaller
param([string]$Python)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"

$PythonExplicit = $PSBoundParameters.ContainsKey("Python")
[string[]]$PythonArgs = @()
if ($PythonExplicit) {
  if ([string]::IsNullOrWhiteSpace($Python)) { throw "-Python cannot be empty" }
  $PythonCommand = $Python
  if (-not (Test-Path -LiteralPath $PythonCommand)) {
    $ResolvedPython = Get-Command -Name $PythonCommand -CommandType Application -ErrorAction SilentlyContinue
    if ($null -eq $ResolvedPython) { throw "Python not found: $PythonCommand" }
    $PythonCommand = $ResolvedPython.Source
  }
} elseif (Test-Path -LiteralPath $VenvPython) {
  $PythonCommand = $VenvPython
} else {
  $PyLauncher = Get-Command -Name py -CommandType Application -ErrorAction SilentlyContinue
  if ($null -ne $PyLauncher) {
    $PythonCommand = $PyLauncher.Source
    $PythonArgs = @("-3")
  } else {
    $PythonPath = Get-Command -Name python -CommandType Application -ErrorAction SilentlyContinue
    if ($null -eq $PythonPath) {
      throw "Python not found. Pass -Python <path>, or install Python and add py/python to PATH."
    }
    $PythonCommand = $PythonPath.Source
  }
}

if (-not (Test-Path -LiteralPath $VenvPython)) {
  & $PythonCommand @PythonArgs -m venv $Venv
  if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment" }
}
$Constraints = Join-Path $Root "build-constraints.txt"
& $VenvPython -m pip install -q -c $Constraints -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "Failed to install client dependencies" }
$Ico = Join-Path $Root "bridgezx\gui\resources\app_icon.ico"
$Res = Join-Path $Root "bridgezx\gui\resources"
$Build = Join-Path $Root "build"
$BuildInfo = Join-Path $Build "generated\build_info.json"
& $VenvPython .\scripts\write-build-info.py $BuildInfo
if ($LASTEXITCODE -ne 0) { throw "Failed to generate build metadata" }
& $VenvPython -m PyInstaller --noconfirm --clean --windowed `
  --name BridgeZX --icon $Ico --paths $Root --specpath $Build `
  --exclude-module PySide6.QtNetwork `
  --add-data "$Res;bridgezx/gui/resources" `
  --add-data "$BuildInfo;bridgezx/gui/resources" `
  --hidden-import bridgezx.gui.app `
  .\run_gui.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
$Dist = Join-Path $Root "dist\BridgeZX"
$UnusedQt = @(
  "_internal\PySide6\QtNetwork.pyd",
  "_internal\PySide6\Qt6Network.dll",
  "_internal\PySide6\Qt6OpenGL.dll",
  "_internal\PySide6\Qt6Pdf.dll",
  "_internal\PySide6\Qt6Qml.dll",
  "_internal\PySide6\Qt6QmlMeta.dll",
  "_internal\PySide6\Qt6QmlModels.dll",
  "_internal\PySide6\Qt6QmlWorkerScript.dll",
  "_internal\PySide6\Qt6Quick.dll",
  "_internal\PySide6\Qt6Svg.dll",
  "_internal\PySide6\Qt6VirtualKeyboard.dll",
  "_internal\PySide6\plugins\generic",
  "_internal\PySide6\plugins\iconengines",
  "_internal\PySide6\plugins\imageformats\qgif.dll",
  "_internal\PySide6\plugins\imageformats\qicns.dll",
  "_internal\PySide6\plugins\imageformats\qjpeg.dll",
  "_internal\PySide6\plugins\imageformats\qpdf.dll",
  "_internal\PySide6\plugins\imageformats\qsvg.dll",
  "_internal\PySide6\plugins\imageformats\qtga.dll",
  "_internal\PySide6\plugins\imageformats\qtiff.dll",
  "_internal\PySide6\plugins\imageformats\qwbmp.dll",
  "_internal\PySide6\plugins\imageformats\qwebp.dll",
  "_internal\PySide6\plugins\networkinformation",
  "_internal\PySide6\plugins\platforms\qdirect2d.dll",
  "_internal\PySide6\plugins\platforms\qminimal.dll",
  "_internal\PySide6\plugins\platforms\qoffscreen.dll",
  "_internal\PySide6\plugins\tls",
  "_internal\PySide6\translations"
)
foreach ($RelativePath in $UnusedQt) {
  $Target = Join-Path $Dist $RelativePath
  if (Test-Path -LiteralPath $Target) {
    Remove-Item -LiteralPath $Target -Recurse -Force
  }
}
$Exe = Join-Path $Dist "BridgeZX.exe"
if (-not (Test-Path -LiteralPath $Exe)) { throw "Executable not found: $Exe" }
Write-Host "OK: $Exe"
