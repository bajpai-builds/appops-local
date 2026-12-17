# PowerShell launcher for AppOps Local using the project's local .venv (Python 3.12)
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AppOpsArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment not found at $VenvPython. Create it with: py -3.12 -m venv .venv"
    exit 1
}

& $VenvPython -m appops.cli.main @AppOpsArgs
exit $LASTEXITCODE
