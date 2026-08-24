# Configuration Reference

This file documents every deployment-level configuration that is packaged with the MPC Configuration Agent.

Do not put real secrets in this file. Real secrets belong only in the server-side `.env` created from `.env.example`.

## Files In The Deployment Package

```text
.env.example
config/site_configs/*.json
config/tariffs/*.json
docker-compose.yml
nginx/default.conf
frontend/start-nginx.sh
backend/Agent/docs/REST_API_V1.md
```

Runtime files are mounted under:

```text
data/agent-var/
```

## Environment Variables

### Public Port

```env
PUBLIC_HTTP_PORT=80
```

Nginx public HTTP port. Use a different value, such as `18180`, when another service already uses `80` or `18080`.

### API Authentication

```env
AGENT_API_KEY=mpc_cloud_change_me
AGENT_API_KEY_NAME=default-frontend-client
AGENT_API_KEY_ID=default
AGENT_API_ALLOWED_SITE_IDS=*
```

- `AGENT_API_KEY`: server API key used by `/api/v1` endpoints and injected into the bundled frontend.
- `AGENT_API_ALLOWED_SITE_IDS=*`: allows dynamic site switching.
- Use a comma-separated allowlist for stricter access:

```env
AGENT_API_ALLOWED_SITE_IDS=HFHYZHEMSV3,SITE_A,SITE_B
```

### LLM Intent Parser

```env
AGENT_LLM_OFFLINE=1
OPENAI_API_KEY=
OPENAI_BASE_URL=
AGENT_GPT_MODEL=gpt-5.4-mini
AGENT_LLM_TIMEOUT_SECONDS=20
```

- `AGENT_LLM_OFFLINE=1`: use local rule fallback, no external LLM required.
- `AGENT_LLM_OFFLINE=0`: enable OpenAI-compatible intent parsing after configuring key/base URL.

### Temporal Parser

```env
AGENT_TEMPORAL_PARSER_PROVIDER=local
AGENT_DUCKLING_URL=http://127.0.0.1:8000
AGENT_DUCKLING_TIMEOUT_SECONDS=1.5
AGENT_DUCKLING_LOCALE=zh_CN
```

Keep `local` unless a Duckling service is deployed.

### Bundled Frontend Runtime Config

```env
FRONTEND_API_BASE=/
FRONTEND_SITE_ID=HFHYZHEMSV3
FRONTEND_USER_ID=frontend_user
```

- `FRONTEND_API_BASE=/`: same-origin Nginx proxy. Supports both `/api/v1/*` and legacy `/sites/*`.
- `FRONTEND_SITE_ID`: fallback only. Host pages should pass the active site id via URL/config/event.

Site context priority:

```text
URL query: ?site_id=xxx, ?siteId=xxx, ?station_id=xxx, ?stationId=xxx, ?plant_id=xxx, ?plantId=xxx
URL path: /sites/{site_id}/strategy, /stations/{site_id}/strategy, /plants/{site_id}/strategy
window.AGENT_API_CONFIG.siteId
runtime event/postMessage
localStorage.AGENT_SITE_ID
GET /api/v1/sites returns exactly one site
FRONTEND_SITE_ID / default HFHYZHEMSV3
```

### ENTSO-E Price Source

```env
ENTSOE_ENABLED=auto
ENTSOE_SECURITY_TOKEN=
ENTSOE_API_BASE=https://web-api.tp.entsoe.eu/api
ENTSOE_TIMEOUT_SECONDS=8
ENTSOE_CACHE_TTL_SECONDS=1800
ENTSOE_USE_STALE_CACHE_ON_ERROR=true
ENTSOE_PRICE_MODE=published_then_predict
ENTSOE_HISTORY_DAYS=14
ENTSOE_MIN_PUBLISHED_COVERAGE=0.95
ENTSOE_ALLOW_LOCAL_TARIFF_FALLBACK=false
```

- `ENTSOE_SECURITY_TOKEN`: required for real ENTSO-E day-ahead prices.
- `published_then_predict`: use published prices first, then fill missing intervals using historical profile prediction.
- `ENTSOE_ALLOW_LOCAL_TARIFF_FALLBACK=false`: prevents silently falling back to local tariff when ENTSO-E is expected.

### Open-Meteo Weather And PV Forecast

```env
OPEN_METEO_BASE_URL=https://api.open-meteo.com/v1/forecast
OPEN_METEO_CUSTOMER_BASE_URL=https://customer-api.open-meteo.com/v1/forecast
OPEN_METEO_API_KEY=
OPEN_METEO_MODEL=best_match
OPEN_METEO_TIMEOUT_SECONDS=30
OPEN_METEO_RETRY_ATTEMPTS=3
OPEN_METEO_CACHE_TTL_SECONDS=900
OPEN_METEO_LAST_GOOD_MAX_AGE_SECONDS=7200
```

Forecast preview can force refresh weather and price data through:

```text
force_refresh=true
```

### Cloud Telemetry Toolkit

```env
AGENT_DATA_TOOLKIT_HOME=
AGENT_DATA_TOOLKIT_CONFIG=
```

Set one of these when connecting the cloud database/query toolkit. If neither is set, local/demo fallbacks may be used where allowed.

### Site Config Override

```env
AGENT_SITE_CONFIG_DIR=
```

Leave empty for Docker default:

```text
/app/Agent/config/site_configs
```

### MPC Engine

```env
MPC_ENGINE=legacy
```

Supported values:

```text
legacy       Stable production controller
new          MPC_Control as primary controller
dual_compare Legacy primary plus new controller shadow comparison
```

## Site Config JSON

Path:

```text
config/site_configs/{site_id}.json
```

Main fields:

```json
{
  "site_id": "HFHYZHEMSV3",
  "display_name": "XinJiang - Battery + PV",
  "station_location": "WuLuMuQi, XinJiang",
  "telemetry_entity_id": "hfhyzhemsv3",
  "pv_tilt_deg": 33,
  "pv_azimuth_deg": 180,
  "battery_capacity_kwh": 100.0,
  "p_ch_max_kw": 50.0,
  "p_dis_max_kw": 50.0,
  "pv_capacity_kw": 200.0,
  "grid_import_limit_kw": 500.0,
  "grid_export_limit_kw": 100.0,
  "currency": "EUR",
  "tariff_provider": "entsoe",
  "entsoe_bidding_zone_eic": "10Y1001A1001A82H",
  "timezone": "Asia/Shanghai"
}
```

Load power policy:

```json
{
  "load_power_policy": {
    "formula": "grid_plus_active_power",
    "include_pv": false,
    "active_power_priority": [
      "cabinet_total_active_power",
      "pcs_by_grid_mode"
    ],
    "grid_mode_fallback": "isolated_nonzero_then_grid_side",
    "sign": 1
  }
}
```

Negative price policy:

```json
{
  "allow_negative_price": true,
  "negative_price_policy": {
    "enabled": true,
    "allow_grid_charging": true,
    "target_soc_max": 0.9,
    "target_soc_weight": 0.6,
    "block_discharge_during_negative_price": true,
    "allow_grid_resale_arbitrage": false,
    "export_when_sell_price_negative": false
  }
}
```

Add a new site by creating:

```text
config/site_configs/SITE_ID.json
```

Then restart backend:

```bash
docker compose restart agent-api
```

## Tariff Config JSON

Path:

```text
config/tariffs/{site_id}.json
```

Example:

```json
{
  "site_id": "HFHYZHEMSV3",
  "timezone": "Asia/Shanghai",
  "currency": "EUR",
  "periods": [
    {
      "days": ["mon", "tue", "wed", "thu", "fri"],
      "start": "18:00",
      "end": "22:00",
      "price_buy": 0.1235,
      "price_sell": 0.0455
    }
  ],
  "default": {
    "price_buy": 0.0715,
    "price_sell": 0.0325
  },
  "demand_charge_rate": 1.3
}
```

This file is a local EUR fallback/profile. When ENTSO-E is enabled and available, real ENTSO-E prices are used first.

## Docker Compose

`docker-compose.yml` starts:

```text
agent-api  FastAPI backend on internal port 8000
nginx      public frontend/API reverse proxy on PUBLIC_HTTP_PORT
```

Mounted config:

```text
./data/agent-var:/app/Agent/var
./config/site_configs:/app/Agent/config/site_configs:ro
./config/tariffs:/app/Agent/forecast_service/config/tariffs:ro
```

## Nginx Routes

```text
/api/v1/*      REST API v1
/sites/*       legacy compatibility API
/docs          FastAPI docs
/openapi.json  OpenAPI JSON
/health        health alias
/              bundled frontend
```

## Required Cloud Port

Only expose the public Nginx port:

```text
PUBLIC_HTTP_PORT
```

Do not expose internal database/toolkit/GraphRAG ports unless explicitly required.
