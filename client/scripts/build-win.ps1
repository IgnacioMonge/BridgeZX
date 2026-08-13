# Compatibility launcher. The cross-platform implementation lives in build.py.
param(
  [string]$Python,
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$BuildArguments
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$BuildScript = Join-Path $Root "scripts\build.py"

if ($PSBoundParameters.ContainsKey("Python")) {
  if ([string]::IsNullOrWhiteSpace($Python)) { throw "-Python cannot be empty" }
  $PythonCommand = $Python
  $PythonArgs = @()
  if (-not (Test-Path -LiteralPath $PythonCommand)) {
    $ResolvedPython = Get-Command -Name $PythonCommand -CommandType Application -ErrorAction SilentlyContinue
    if ($null -eq $ResolvedPython) { throw "Python not found: $PythonCommand" }
    $PythonCommand = $ResolvedPython.Source
  }
} else {
  $PythonArgs = @()
  $PythonPath = Get-Command -Name python -CommandType Application -ErrorAction SilentlyContinue
  if ($null -ne $PythonPath) {
    $PythonCommand = $PythonPath.Source
  } else {
    $PyLauncher = Get-Command -Name py -CommandType Application -ErrorAction SilentlyContinue
    if ($null -eq $PyLauncher) {
      throw "Python not found. Pass -Python <path>, or install Python and add python/py to PATH."
    }
    $PythonCommand = $PyLauncher.Source
    $PythonArgs = @("-3")
  }
}

& $PythonCommand @PythonArgs $BuildScript @BuildArguments
if ($LASTEXITCODE -ne 0) { throw "BridgeZX build failed" }
