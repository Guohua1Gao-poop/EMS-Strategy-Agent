#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is not installed. Install Docker first, then rerun: bash deploy.sh" >&2
  exit 1
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo "Docker Compose is not installed. Install docker compose plugin first." >&2
  exit 1
fi

mkdir -p data/agent-var config/site_configs config/tariffs

if [ ! -f .env ]; then
  cp .env.example .env
  if command -v openssl >/dev/null 2>&1; then
    API_KEY="mpc_$(openssl rand -hex 24)"
  else
    API_KEY="mpc_$(date +%s)_${RANDOM}${RANDOM}${RANDOM}${RANDOM}"
  fi
  sed -i "s/^AGENT_API_KEY=.*/AGENT_API_KEY=${API_KEY}/" .env
  echo "Created .env with generated AGENT_API_KEY=${API_KEY}"
else
  API_KEY="$(grep -E '^AGENT_API_KEY=' .env | tail -n 1 | cut -d= -f2- || true)"
  echo "Using existing .env"
fi

echo "Building and starting MPC Configuration Agent..."
"${COMPOSE[@]}" up -d --build

PUBLIC_PORT="$(grep -E '^PUBLIC_HTTP_PORT=' .env | tail -n 1 | cut -d= -f2- || true)"
PUBLIC_PORT="${PUBLIC_PORT:-18180}"

echo "Waiting for backend health check..."
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${PUBLIC_PORT}/api/v1/health" >/dev/null 2>&1; then
    echo "Deployment is ready."
    break
  fi
  if [ "$i" -eq 60 ]; then
    echo "Service did not become healthy in time. Showing logs..." >&2
    "${COMPOSE[@]}" logs --tail=120
    exit 1
  fi
  sleep 2
done

API_KEY="$(grep -E '^AGENT_API_KEY=' .env | tail -n 1 | cut -d= -f2- || true)"

echo
echo "Frontend URL: http://SERVER_IP:${PUBLIC_PORT}/"
echo "API Base URL: http://SERVER_IP:${PUBLIC_PORT}/api/v1"
echo "OpenAPI Docs: http://SERVER_IP:${PUBLIC_PORT}/docs"
echo "API Key: ${API_KEY}"
echo
echo "Example API test:"
echo "curl -H \"Authorization: Bearer ${API_KEY}\" http://SERVER_IP:${PUBLIC_PORT}/api/v1/sites"
