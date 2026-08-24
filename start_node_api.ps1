param(
  [int]$Port = 18081,
  [string]$ApiBase = "",
  [string]$SiteId = ""
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$env:AGENT_API_PORT = [string]$Port
if ($ApiBase) {
  $env:AGENT_API_BASE = $ApiBase
} elseif (-not $env:AGENT_API_BASE) {
  $env:AGENT_API_BASE = "http://127.0.0.1:18180"
}

if ($SiteId) {
  $env:AGENT_SITE_ID = $SiteId
} elseif (-not $env:AGENT_SITE_ID) {
  $env:AGENT_SITE_ID = "HFHYZHEMSV3"
}

if (-not $env:AGENT_API_KEY) {
  throw "AGENT_API_KEY is required. Set it in the environment before starting the experimental Node API runtime."
}

node src/server.js
