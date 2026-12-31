$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectRoot "venv\Scripts\python.exe"
$VenvPath = Join-Path $ProjectRoot "venv"
$LogRoot = Join-Path $env:TEMP "ree-startup-logs"
$FastApiUrl = "http://127.0.0.1:8000"
$StreamlitUrl = "http://127.0.0.1:8502"
$OllamaUrl = "http://127.0.0.1:11434"
$OllamaExe = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"

function Test-ProjectPython {
    if (-not (Test-Path -LiteralPath $Python)) { return $false }
    try {
        & $Python --version | Out-Null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

if (-not (Test-ProjectPython)) {
    $RegisteredPython = $null
    foreach ($registryPath in @(
        "HKCU:\Software\Python\PythonCore\3.12\InstallPath",
        "HKLM:\Software\Python\PythonCore\3.12\InstallPath",
        "HKLM:\Software\WOW6432Node\Python\PythonCore\3.12\InstallPath"
    )) {
        $registration = Get-ItemProperty $registryPath -ErrorAction SilentlyContinue
        if ($registration.ExecutablePath -and (Test-Path -LiteralPath $registration.ExecutablePath)) {
            try {
                & $registration.ExecutablePath --version *> $null
                if ($LASTEXITCODE -eq 0) {
                    $RegisteredPython = $registration.ExecutablePath
                    break
                }
            } catch {
                # Skip Windows Store execution aliases that exist but cannot launch.
            }
        }
    }
    if (-not $RegisteredPython) {
        foreach ($candidate in @(
            "C:\Program Files\Python312\python.exe",
            (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe")
        )) {
            if (Test-Path -LiteralPath $candidate) {
                try {
                    & $candidate --version *> $null
                    if ($LASTEXITCODE -eq 0) {
                        $RegisteredPython = $candidate
                        break
                    }
                } catch {
                    # Try the next local Python candidate.
                }
            }
        }
    }
    if (-not $RegisteredPython) {
        throw "The project venv cannot start and no registered Python 3.12 interpreter was found. Install/register Python only after approval, then retry."
    }
    Write-Host "Repairing the project venv with the already-installed Python 3.12 interpreter..."
    & $RegisteredPython -m venv --upgrade $VenvPath
    if ($LASTEXITCODE -ne 0) {
        throw "Python 3.12 could not refresh the project venv. No system Python was installed."
    }
    & $Python -m pip install --disable-pip-version-check --no-input `
        -r (Join-Path $ProjectRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "Venv refresh completed, but project requirements could not be restored."
    }
    & $Python -m pip check
    if ($LASTEXITCODE -ne 0) {
        throw "The repaired venv has dependency conflicts; see pip check output."
    }
}
if (-not (Test-Path -LiteralPath $OllamaExe)) {
    throw "Ollama was not found at $OllamaExe. Install Ollama or update this path."
}
New-Item -ItemType Directory -Path $LogRoot -Force | Out-Null
$RunId = Get-Date -Format "yyyyMMdd-HHmmss"

function Test-Endpoint([string]$Uri) {
    try {
        Invoke-RestMethod -Uri $Uri -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Start-HiddenProcess([string]$FilePath, [string[]]$Arguments, [string]$Name) {
    $stdout = Join-Path $LogRoot "$Name-$RunId.out.log"
    $stderr = Join-Path $LogRoot "$Name-$RunId.err.log"
    Start-Process -FilePath $FilePath -ArgumentList $Arguments `
        -WorkingDirectory $ProjectRoot -WindowStyle Hidden `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr | Out-Null
}

Push-Location $ProjectRoot
try {
    & $Python --version

    if (-not (Test-Endpoint "$OllamaUrl/api/tags")) {
        Start-HiddenProcess $OllamaExe @("serve") "ollama"
        for ($i = 0; $i -lt 30 -and -not (Test-Endpoint "$OllamaUrl/api/tags"); $i++) {
            Start-Sleep -Seconds 1
        }
    }
    if (-not (Test-Endpoint "$OllamaUrl/api/tags")) {
        throw "Ollama did not become ready. See $LogRoot for startup output."
    }

    if (-not (Test-Endpoint "$FastApiUrl/")) {
        Start-HiddenProcess $Python @("-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1", "--port", "8000") "fastapi"
        for ($i = 0; $i -lt 60 -and -not (Test-Endpoint "$FastApiUrl/"); $i++) {
            Start-Sleep -Seconds 1
        }
    }
    if (-not (Test-Endpoint "$FastApiUrl/")) {
        throw "FastAPI did not become ready. See $LogRoot for startup output."
    }

    if (-not (Test-Endpoint "$StreamlitUrl/_stcore/health")) {
        Start-HiddenProcess $Python @("-m", "streamlit", "run", "app.py", "--server.address", "127.0.0.1", "--server.port", "8502", "--server.headless", "true") "streamlit"
        for ($i = 0; $i -lt 60 -and -not (Test-Endpoint "$StreamlitUrl/_stcore/health"); $i++) {
            Start-Sleep -Seconds 1
        }
    }
    if (-not (Test-Endpoint "$StreamlitUrl/_stcore/health")) {
        throw "Streamlit did not become ready. See $LogRoot for startup output."
    }

    Start-Process $StreamlitUrl
    Write-Host "REE is running at $StreamlitUrl"
    Write-Host "FastAPI: $FastApiUrl | Ollama: $OllamaUrl"
    Write-Host "Startup logs: $LogRoot"
} finally {
    Pop-Location
}
