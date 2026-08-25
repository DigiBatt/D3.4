param(
    [string]$VenvPath = (Join-Path $PSScriptRoot ".venv"),
    [string]$DependencyRoot = (Join-Path (Split-Path $PSScriptRoot) ".dependencies")
)

$ErrorActionPreference = "Stop"
$PythonVersion = "3.12.11"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        throw "Python is required to bootstrap uv."
    }
    python -m pip install --user uv
    if ($LASTEXITCODE -ne 0) { throw "Failed to install uv." }
    function Invoke-Uv {
        python -m uv @args
        if ($LASTEXITCODE -ne 0) { throw "uv command failed." }
    }
} else {
    function Invoke-Uv {
        uv @args
        if ($LASTEXITCODE -ne 0) { throw "uv command failed." }
    }
}

Invoke-Uv python install $PythonVersion

$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Invoke-Uv venv $VenvPath --python $PythonVersion --seed
}

Push-Location $PSScriptRoot
try {
    # pip is included because install_dependencies.py supports environments
    # where the uv executable itself is not available on PATH.
    Invoke-Uv pip install --python $VenvPython pip ipykernel -r requirements.txt
    & $VenvPython scripts\install_dependencies.py --source-root $DependencyRoot
    if ($LASTEXITCODE -ne 0) { throw "Pinned dependency installation failed." }
    & $VenvPython -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw "Workflow tests failed." }
    & $VenvPython master.py preflight
    if ($LASTEXITCODE -ne 0) { throw "Workflow preflight failed." }
} finally {
    Pop-Location
}

Write-Host "`nEnvironment setup completed."
Write-Host "Activate it with:"
Write-Host "& `"$VenvPath\Scripts\Activate.ps1`""
