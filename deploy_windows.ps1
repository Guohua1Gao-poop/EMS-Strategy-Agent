param(
  [int]$BackendPort = 0,
  [int]$FrontendPort = 18181,
  [string]$SiteId = "",
  [string]$ApiBase = "",
  [switch]$SkipInstall,
  [switch]$SkipForecastCheck,
  [switch]$NoStart
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Read-EnvFile {
  param([string]$Path)
  $values = [ordered]@{}
  if (-not (Test-Path -LiteralPath $Path)) {
    return $values
  }
  foreach ($line in Get-Content -LiteralPath $Path) {
    if ($line -match '^\s*#' -or $line -notmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') {
      continue
    }
    $values[$Matches[1]] = $Matches[2]
  }
  return $values
}

function Env-OrDefault {
  param(
    [hashtable]$Values,
    [string]$Key,
    [string]$Default
  )
  if ($Values.Contains($Key) -and [string]$Values[$Key]) {
    return [string]$Values[$Key]
  }
  return $Default
}

function Set-EnvValues {
  param([hashtable]$Values)
  foreach ($key in $Values.Keys) {
    Set-Item -Path "Env:$key" -Value ([string]$Values[$key])
  }
}

function Stop-PortProcess {
  param([int]$Port)
  $pids = New-Object 'System.Collections.Generic.HashSet[int]'
  $lines = netstat -ano -p tcp | Select-String -Pattern "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$"
  foreach ($line in $lines) {
    $pidText = $line.Matches[0].Groups[1].Value
    if ($pidText -match '^\d+$') {
      [void]$pids.Add([int]$pidText)
    }
  }
  foreach ($pid in $pids) {
    if ($pid -eq $PID) {
      continue
    }
    try {
      $process = Get-Process -Id $pid -ErrorAction Stop
      Write-Host "Stopping process $pid ($($process.ProcessName)) on TCP port $Port"
      Stop-Process -Id $pid -Force -ErrorAction Stop
    } catch {
      Write-Warning "Failed to stop process $pid on port $Port`: $($_.Exception.Message)"
    }
  }
}

function Invoke-Native {
  param(
    [Parameter(Mandatory=$true)]
    [string]$FilePath,
    [string[]]$ArgumentList = @()
  )
  & $FilePath @ArgumentList
  if ($LASTEXITCODE -ne 0) {
    throw "Command failed with exit code $LASTEXITCODE`: $FilePath $($ArgumentList -join ' ')"
  }
}

function ConvertTo-JsString {
  param([string]$Value)
  return '"' + (($Value -replace '\\', '\\') -replace '"', '\"') + '"'
}

function Write-FrontendRuntimeConfig {
  param(
    [string]$Path,
    [int]$Port,
    [string]$ExplicitApiBase,
    [string]$ApiKey,
    [string]$Site
  )

  if ($ExplicitApiBase) {
    $apiBaseJs = ConvertTo-JsString $ExplicitApiBase
  } else {
    $apiBaseJs = "(window.location && window.location.hostname ? window.location.protocol + `"//`" + window.location.hostname + `":$Port`" : `"http://127.0.0.1:$Port`")"
  }

  $lines = @(
    "window.AGENT_API_CONFIG = {",
    "  apiBase: $apiBaseJs,",
    "  apiKey: $(ConvertTo-JsString $ApiKey),",
    "  siteId: $(ConvertTo-JsString $Site),",
    "  userId: `"frontend_user`"",
    "};"
  )
  Set-Content -LiteralPath $Path -Value $lines -Encoding utf8
}

function Wait-Http {
  param(
    [string]$Url,
    [int]$Seconds = 120,
    [hashtable]$Headers = @{}
  )
  $deadline = (Get-Date).AddSeconds($Seconds)
  do {
    try {
      $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -Headers $Headers -TimeoutSec 5
      if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
        return $response
      }
    } catch {
      Start-Sleep -Seconds 2
    }
  } while ((Get-Date) -lt $deadline)
  throw "Timed out waiting for $Url"
}

$rootEnvPath = Join-Path $root ".env"
$exampleEnvPath = Join-Path $root ".env.example"
$agentEnvPath = Join-Path $root "backend\Agent\.env"

if (-not (Test-Path -LiteralPath $rootEnvPath)) {
  if (-not (Test-Path -LiteralPath $exampleEnvPath)) {
    throw ".env and .env.example are both missing."
  }
  Copy-Item -LiteralPath $exampleEnvPath -Destination $rootEnvPath -Force
}
if (-not (Test-Path -LiteralPath $agentEnvPath)) {
  Copy-Item -LiteralPath $rootEnvPath -Destination $agentEnvPath -Force
}

$envValues = Read-EnvFile -Path $rootEnvPath
Set-EnvValues -Values $envValues

if ($BackendPort -le 0) {
  $BackendPort = [int](Env-OrDefault -Values $envValues -Key "PUBLIC_HTTP_PORT" -Default "18180")
}
if (-not $SiteId) {
  $SiteId = Env-OrDefault -Values $envValues -Key "FRONTEND_SITE_ID" -Default "HFHYZHEMSV3"
}
if (-not $ApiBase) {
  $configuredApiBase = Env-OrDefault -Values $envValues -Key "FRONTEND_API_BASE" -Default ""
  if ($configuredApiBase -and $configuredApiBase -ne "/" -and $configuredApiBase -ne "." -and $configuredApiBase -ne "same-origin") {
    $ApiBase = $configuredApiBase
  }
}

$apiKey = Env-OrDefault -Values $envValues -Key "AGENT_API_KEY" -Default ""
$pythonExe = Join-Path $root ".venv\Scripts\python.exe"
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCommand) {
  throw "Python was not found in PATH. Install Python 3.12 first."
}

if (-not (Test-Path -LiteralPath $pythonExe)) {
  Write-Host "Creating virtual environment..."
  Invoke-Native -FilePath $pythonCommand.Source -ArgumentList @("-m", "venv", ".venv")
}

if (-not $SkipInstall) {
  Write-Host "Installing Python dependencies..."
  Invoke-Native -FilePath $pythonExe -ArgumentList @("-m", "pip", "install", "--upgrade", "pip")
  Invoke-Native -FilePath $pythonExe -ArgumentList @("-m", "pip", "install", "-r", (Join-Path $root "backend\Agent\requirements.txt"))
}

$env:PYTHONHTTPSVERIFY = "0"
$env:AGENT_DATA_TOOLKIT_HOME = Join-Path $root "data-toolkit"
$env:AGENT_DATA_TOOLKIT_CONFIG = Join-Path $root "data-toolkit\toolkit_config.json"
$env:MPC_LEGACY_CONTROLLER_ROOT = Join-Path $root "backend\legacy_mpc_controller"
$env:MPC_CONTROLLER_ROOT = $env:MPC_LEGACY_CONTROLLER_ROOT
$env:MPC_CONTROL_ROOT = Join-Path $root "backend\mpc_controller"
$env:PYTHONPATH = @(
  (Join-Path $root "backend"),
  (Join-Path $root "backend\legacy_mpc_controller"),
  (Join-Path $root "backend\mpc_controller\src"),
  (Join-Path $root "data-toolkit"),
  (Join-Path $root "backend\data-toolkit")
) -join ";"

Write-FrontendRuntimeConfig `
  -Path (Join-Path $root "frontend\config.js") `
  -Port $BackendPort `
  -ExplicitApiBase $ApiBase `
  -ApiKey $apiKey `
  -Site $SiteId

Write-Host "Validating packaged imports..."
Invoke-Native -FilePath $pythonExe -ArgumentList @("-c", "import tools; from tools.mpc_tool import run_mpc_from_json; from tools.validator_tool import validate_input_json; import mpc; from Agent.forecast_service.adapters.cloud_toolkit_client import CloudDataToolkitClient; print('imports ok')")

if ($NoStart) {
  Write-Host "Validation completed. NoStart was set, services were not started."
  exit 0
}

Stop-PortProcess -Port $BackendPort
Stop-PortProcess -Port $FrontendPort

$logsRoot = Join-Path $root "logs"
New-Item -ItemType Directory -Path $logsRoot -Force | Out-Null

Write-Host "Starting backend on 0.0.0.0:$BackendPort ..."
$backendProcess = Start-Process `
  -FilePath $pythonExe `
  -ArgumentList @("-m", "uvicorn", "Agent.main:app", "--host", "0.0.0.0", "--port", [string]$BackendPort) `
  -WorkingDirectory (Join-Path $root "backend") `
  -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $logsRoot "backend.out.log") `
  -RedirectStandardError (Join-Path $logsRoot "backend.err.log") `
  -PassThru

Write-Host "Starting frontend on 0.0.0.0:$FrontendPort ..."
$frontendProcess = Start-Process `
  -FilePath $pythonExe `
  -ArgumentList @("-m", "http.server", [string]$FrontendPort) `
  -WorkingDirectory (Join-Path $root "frontend") `
  -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $logsRoot "frontend.out.log") `
  -RedirectStandardError (Join-Path $logsRoot "frontend.err.log") `
  -PassThru

Wait-Http -Url "http://127.0.0.1:$BackendPort/api/v1/health" -Seconds 120 | Out-Null

if ($apiKey) {
  $headers = @{ "X-API-Key" = $apiKey }
  try {
    Wait-Http -Url "http://127.0.0.1:$BackendPort/api/v1/sites/$SiteId" -Seconds 30 -Headers $headers | Out-Null
    Write-Host "Site context check passed: $SiteId"
  } catch {
    Write-Warning "Site context check failed: $($_.Exception.Message)"
  }
}

if (-not $SkipForecastCheck) {
  try {
    $forecastUrl = "http://127.0.0.1:$BackendPort/sites/$SiteId/forecast?horizon_minutes=1440&horizon_source=duration&timezone=Asia%2FShanghai&force_refresh=false"
    $forecastResponse = Invoke-WebRequest -UseBasicParsing -Uri $forecastUrl -TimeoutSec 45
    Write-Host "Forecast endpoint responded with HTTP $($forecastResponse.StatusCode)."
  } catch {
    Write-Warning "Forecast check did not pass during startup: $($_.Exception.Message)"
  }
}

Write-Host ""
Write-Host "MPC Configuration Agent is running."
Write-Host "Backend process: $($backendProcess.Id)"
Write-Host "Frontend process: $($frontendProcess.Id)"
Write-Host "Local frontend: http://127.0.0.1:$FrontendPort/?site_id=$SiteId"
Write-Host "Local backend:  http://127.0.0.1:$BackendPort/api/v1/health"
Write-Host "Remote frontend: http://SERVER_IP:$FrontendPort/?site_id=$SiteId"
Write-Host "Remote API:      http://SERVER_IP:$BackendPort"
Write-Host "Logs: $logsRoot"
