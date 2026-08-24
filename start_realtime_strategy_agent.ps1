param(
  [int]$BackendPort = 18180,
  [int]$FrontendPort = 18181,
  [string]$SiteId = "HFHYZHEMSV3"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendRoot = Join-Path $projectRoot "backend"
$frontendRoot = Join-Path $projectRoot "frontend"
$agentEnvPath = Join-Path $backendRoot "Agent\.env"
$logsRoot = Join-Path $projectRoot "logs"

$runtimeRoot = $env:AGENT_DATA_TOOLKIT_HOME
if (-not $runtimeRoot) {
  $siblingRuntimeRoot = Join-Path (Split-Path -Parent $projectRoot) "local_runtime_secrets\data-toolkit"
  $localRuntimeRoot = Join-Path $projectRoot "local_runtime_secrets\data-toolkit"
  if (Test-Path -LiteralPath $siblingRuntimeRoot) {
    $runtimeRoot = $siblingRuntimeRoot
  } else {
    $runtimeRoot = $localRuntimeRoot
  }
}
$toolkitConfig = $env:AGENT_DATA_TOOLKIT_CONFIG
if (-not $toolkitConfig) {
  $toolkitConfig = Join-Path $runtimeRoot "toolkit_config.json"
}
$metricCatalog = Join-Path $runtimeRoot "metric_catalog.json"

if (-not (Test-Path -LiteralPath $toolkitConfig) -or -not (Test-Path -LiteralPath $metricCatalog)) {
  throw "Realtime toolkit config is missing. Set AGENT_DATA_TOOLKIT_HOME or AGENT_DATA_TOOLKIT_CONFIG, or provide local_runtime_secrets\data-toolkit with toolkit_config.json and metric_catalog.json."
}

$v8ApiKey = $env:V8_AGENT_API_KEY
if (-not $v8ApiKey -and (Test-Path -LiteralPath $agentEnvPath)) {
  $apiKeyLine = Get-Content -LiteralPath $agentEnvPath | Where-Object { $_ -match '^AGENT_API_KEY=' } | Select-Object -First 1
  if ($apiKeyLine) {
    $v8ApiKey = ($apiKeyLine -replace '^AGENT_API_KEY=', '').Trim()
  }
}
if (-not $v8ApiKey) {
  throw "V8 Agent API key is missing. Configure V8_AGENT_API_KEY or AGENT_API_KEY in backend\Agent\.env."
}

function Stop-PortProcess {
  param([int]$Port)
  $connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  foreach ($connection in $connections) {
    if ($connection.OwningProcess -and $connection.OwningProcess -ne $PID) {
      Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue
    }
  }
}

function Wait-Http {
  param([string]$Url, [int]$Seconds = 30)
  $deadline = (Get-Date).AddSeconds($Seconds)
  do {
    try {
      $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
      if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
        return $response
      }
    } catch {
      Start-Sleep -Milliseconds 750
    }
  } while ((Get-Date) -lt $deadline)
  throw "Timed out waiting for $Url"
}

Stop-PortProcess -Port $BackendPort
Stop-PortProcess -Port $FrontendPort
New-Item -ItemType Directory -Path $logsRoot -Force | Out-Null

$env:AGENT_LLM_OFFLINE = "0"
$env:V8_AGENT_API_BASE_URL = "http://47.99.70.238:18080"
$env:AGENT_V8_API_BASE_URL = $env:V8_AGENT_API_BASE_URL
$env:V8_AGENT_API_KEY = $v8ApiKey
$env:AGENT_API_KEY = $v8ApiKey
$env:V8_AGENT_MODE = "simple"
$env:V8_AGENT_TIMEOUT_SECONDS = "90"
$env:OPENAI_BASE_URL = "http://47.99.70.238:18080/v1"
$env:NO_PROXY = "47.99.70.238,127.0.0.1,localhost"
$env:no_proxy = $env:NO_PROXY
$env:AGENT_API_AUTH_ENABLED = "0"
$env:AGENT_DATA_TOOLKIT_HOME = $runtimeRoot
$env:AGENT_DATA_TOOLKIT_CONFIG = $toolkitConfig
$env:MPC_ENGINE = "legacy"
$env:MPC_LEGACY_CONTROLLER_ROOT = Join-Path $backendRoot "legacy_mpc_controller"
$env:MPC_CONTROLLER_ROOT = $env:MPC_LEGACY_CONTROLLER_ROOT
$env:MPC_CONTROL_ROOT = Join-Path $backendRoot "mpc_controller"
$env:PYTHONPATH = @(
  $backendRoot,
  $env:MPC_LEGACY_CONTROLLER_ROOT,
  (Join-Path $env:MPC_CONTROL_ROOT "src"),
  (Join-Path $projectRoot "data-toolkit"),
  (Join-Path $backendRoot "data-toolkit")
) -join ";"

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backendOut = Join-Path $logsRoot "backend_realtime_$stamp.out.log"
$backendErr = Join-Path $logsRoot "backend_realtime_$stamp.err.log"
$frontendOut = Join-Path $logsRoot "frontend_realtime_$stamp.out.log"
$frontendErr = Join-Path $logsRoot "frontend_realtime_$stamp.err.log"

$backendProcess = Start-Process `
  -FilePath "python" `
  -ArgumentList @("-m", "uvicorn", "Agent.main:app", "--host", "127.0.0.1", "--port", [string]$BackendPort) `
  -WorkingDirectory $backendRoot `
  -WindowStyle Hidden `
  -RedirectStandardOutput $backendOut `
  -RedirectStandardError $backendErr `
  -PassThru

$frontendProcess = Start-Process `
  -FilePath "python" `
  -ArgumentList @("-m", "http.server", [string]$FrontendPort, "--bind", "127.0.0.1") `
  -WorkingDirectory $frontendRoot `
  -WindowStyle Hidden `
  -RedirectStandardOutput $frontendOut `
  -RedirectStandardError $frontendErr `
  -PassThru

Wait-Http -Url "http://127.0.0.1:$BackendPort/api/v1/health" | Out-Null
Wait-Http -Url "http://127.0.0.1:$FrontendPort/index.html" | Out-Null

Write-Host "Realtime Strategy Agent is running."
Write-Host "Backend:  http://127.0.0.1:$BackendPort"
Write-Host "Frontend: http://127.0.0.1:$FrontendPort/?site_id=$SiteId"
Write-Host "Backend PID: $($backendProcess.Id)"
Write-Host "Frontend PID: $($frontendProcess.Id)"
Write-Host "Logs: $logsRoot"
