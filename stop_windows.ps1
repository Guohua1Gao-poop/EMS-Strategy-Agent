param(
  [int]$BackendPort = 18180,
  [int]$FrontendPort = 18181
)

$ErrorActionPreference = "Continue"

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
    try {
      $process = Get-Process -Id $pid -ErrorAction Stop
      Write-Host "Stopping process $pid ($($process.ProcessName)) on TCP port $Port"
      Stop-Process -Id $pid -Force -ErrorAction Stop
    } catch {
      Write-Warning "Failed to stop process $pid on port $Port`: $($_.Exception.Message)"
    }
  }
}

Stop-PortProcess -Port $BackendPort
Stop-PortProcess -Port $FrontendPort
Write-Host "Stop command completed."
