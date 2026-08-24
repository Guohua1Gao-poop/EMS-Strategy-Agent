# MPC Configuration Agent REST API v1

This document is the frontend integration contract for the MPC Configuration Agent.

Base URL for cloud deployment:

```text
https://<host>/api/v1
```

Local development default:

```text
http://127.0.0.1:8012/api/v1
```

OpenAPI:

```text
GET /docs
GET /openapi.json
```

## Compatibility Rule

Existing business APIs keep their original addresses. New REST-style APIs are added under `/api/v1`; unchanged legacy endpoints are not removed.

The bundled frontend currently still uses these legacy paths for the main workflow:

```text
GET  /sites/{site_id}/forecast
GET  /sites/{site_id}/strategy/current
POST /sites/{site_id}/agent/intent
POST /sites/{site_id}/agent/intent/{intent_id}/followup
POST /sites/{site_id}/agent/intent/{intent_id}/confirm
POST /sites/{site_id}/mpc-input/precheck
POST /sites/{site_id}/strategy/proposals
POST /sites/{site_id}/strategy/validate
PUT  /sites/{site_id}/strategy/draft
POST /sites/{site_id}/strategy/save
```

Cloud Nginx proxies both `/api/v1/*` and `/sites/*`, so old frontend integrations can keep using the same URLs.

## Authentication

Public endpoints:

```text
GET /api/v1/health
GET /api/v1/version
```

All other `/api/v1` endpoints require an API key:

```http
Authorization: Bearer <api_key>
```

Alternative:

```http
X-API-Key: <api_key>
```

Main environment variables:

```env
AGENT_API_KEY=replace_with_a_long_random_key
AGENT_API_ALLOWED_SITE_IDS=*
```

For multiple frontend clients:

```env
AGENT_API_KEYS_JSON=[
  {
    "name": "frontend-client-a",
    "key_id": "client-a",
    "key": "replace_with_client_a_key",
    "allowed_site_ids": ["HFHYZHEMSV3"],
    "permissions": ["*"]
  }
]
```

Legacy `/sites/*` endpoints are kept for compatibility and are not API-key protected by the current backend router. For public production systems, prefer `/api/v1` through a trusted frontend backend.

## Units

```text
Power: kW
Energy: kWh
SoC: ratio 0-1
Currency: EUR
Price: EUR/kWh
Time default: Asia/Shanghai
Forecast resolution default: 900 seconds
```

## Frontend Request Helper

```js
const API_BASE_URL = "https://<host>/api/v1";
const API_KEY = "<api_key>";

async function apiFetch(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${API_KEY}`,
      ...(options.headers || {})
    }
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || `API request failed: ${response.status}`);
  }
  return payload;
}
```

## Bundled Frontend Site Context

When the Agent is embedded behind a station list/detail/strategy workflow, the host page should pass the current site id to the bundled Agent UI. The Agent resolves site context in this priority order:

```text
URL query: ?site_id=xxx, ?siteId=xxx, ?station_id=xxx, ?stationId=xxx, ?plant_id=xxx, ?plantId=xxx
URL path: /sites/{site_id}/strategy, /stations/{site_id}/strategy, /plants/{site_id}/strategy
window.AGENT_API_CONFIG.siteId
runtime event or postMessage
localStorage.AGENT_SITE_ID
GET /api/v1/sites returns exactly one site
FRONTEND_SITE_ID / default HFHYZHEMSV3
```

Recommended host-page URL integration:

```text
https://<host>/?site_id=HFHYZHEMSV3
```

Recommended host-page config injection before loading `app.js`:

```html
<script>
  window.AGENT_API_CONFIG = {
    apiBase: "/",
    apiKey: "<api_key>",
    siteId: currentSiteId,
    userId: "frontend_user"
  };
</script>
```

Runtime site switch with a DOM event:

```js
window.dispatchEvent(new CustomEvent("mpc-agent:set-site", {
  detail: { siteId: currentSiteId }
}));
```

Runtime site switch with `postMessage`:

```js
window.postMessage({
  type: "mpc-agent:set-site",
  siteId: currentSiteId
}, window.location.origin);
```

When site context changes, the bundled UI clears the previous site's forecast, weather card, intent, proposal, draft, and conversation state, then reloads data for the new site. If a non-default site is not found, it shows an error instead of silently calculating for the default site.

## Health

```http
GET /api/v1/health
```

Response:

```json
{
  "status": "ok",
  "service": "strategy-agent",
  "api_version": "v1"
}
```

## Sites

```http
GET /api/v1/sites
Authorization: Bearer <api_key>
```

Response:

```json
{
  "items": [
    {
      "site_id": "HFHYZHEMSV3",
      "display_name": "XinJiang - Battery + PV",
      "station_location": "WuLuMuQi, XinJiang",
      "status": "available",
      "timezone": "Asia/Shanghai"
    }
  ]
}
```

```http
GET /api/v1/sites/{site_id}
Authorization: Bearer <api_key>
```

Returns site config and capabilities such as battery capacity, charge/discharge limit, grid limit, and default SoC bounds.

## Forecast Preview

Use this endpoint for the prediction chart before MPC calculation. It returns price, load, PV, weather summary, data quality, and forecast records.

```http
GET /api/v1/sites/{site_id}/forecasts/latest?range=24h
Authorization: Bearer <api_key>
```

Equivalent duration request:

```http
GET /api/v1/sites/{site_id}/forecasts/latest?horizon_minutes=1440&horizon_source=duration&timezone=Asia%2FShanghai
Authorization: Bearer <api_key>
```

New refresh parameter:

```http
GET /api/v1/sites/{site_id}/forecasts/latest?horizon_minutes=1440&force_refresh=true
Authorization: Bearer <api_key>
```

`force_refresh=true` asks the backend to bypass normal TTL cache for preview data where supported. It is intended for a manual forecast refresh button. External APIs can be slow; frontend timeout should be at least 60 seconds.

Legacy compatible endpoint:

```http
GET /sites/{site_id}/forecast?horizon_minutes=1440&horizon_source=duration&timezone=Asia%2FShanghai&force_refresh=true
```

Important response fields:

```json
{
  "site_id": "HFHYZHEMSV3",
  "status": "ready",
  "forecast_id": "forecast_HFHYZHEMSV3_20260612_100000_preview",
  "horizon_minutes": 1440,
  "resolution_seconds": 900,
  "records_count": 96,
  "generated_at": "2026-06-12T10:00:00+08:00",
  "quality_status": "warning",
  "warnings": [
    "ENTSO-E day-ahead price coverage is 54.2%; missing intervals are filled by historical price profile prediction."
  ],
  "weather_summary": {
    "status": "available",
    "condition_label": "cloudy",
    "risk_level": "low",
    "pv_impact_level": "medium",
    "precip_total_mm": 0.2,
    "cloud_cover_avg_pct": 45.0
  },
  "weather_series": [],
  "forecast": {
    "forecast_id": "forecast_HFHYZHEMSV3_20260612_100000_preview",
    "records": []
  }
}
```

For charting, prefer `forecast.records`. Each record can contain fields such as:

```text
timestamp
load_kw
pv_kw
baseline_import_kw
price_buy
price_sell
weather_code
cloud_cover_pct
precipitation_mm
```

Preview forecast does not contain MPC-only values such as battery charge/discharge, SoC trajectory after optimization, grid export after MPC, or interval cost after MPC. The bundled frontend hides zero-only MPC subplots until a proposal has been calculated.

## Create Forecast Package

Optional lower-level endpoint for creating and storing a forecast package.

```http
POST /api/v1/sites/{site_id}/forecasts
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "horizon_hours": 24,
  "horizon_minutes": 1440,
  "resolution_seconds": 900,
  "timezone": "Asia/Shanghai",
  "usage_mode": "preview",
  "force_refresh": true
}
```

Response:

```json
{
  "forecast_id": "forecast_HFHYZHEMSV3_20260612_100000_preview",
  "site_id": "HFHYZHEMSV3",
  "generated_at": "2026-06-12T10:00:00+08:00",
  "status": "ready",
  "quality_status": "warning",
  "records_count": 96,
  "horizon_hours": 24,
  "horizon_minutes": 1440,
  "usage_mode": "preview",
  "warnings": [],
  "errors": []
}
```

Get package by id:

```http
GET /api/v1/sites/{site_id}/forecasts/{forecast_id}
Authorization: Bearer <api_key>
```

## Intent

```http
POST /api/v1/sites/{site_id}/intents
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "user_objective": "Help me maximize profit tomorrow.",
  "response_language": "en-US",
  "timezone": "Asia/Shanghai",
  "page_form_state": {
    "mode": "profit",
    "grid_import_cap_kw": 500,
    "grid_export_cap_kw": 100,
    "target_terminal_soc": 0.1
  },
  "conversation_history": []
}
```

Response status values:

```text
needs_user_confirmation
needs_clarification
```

Follow-up:

```http
POST /api/v1/sites/{site_id}/intents/{intent_id}/followups
```

Confirm:

```http
PUT /api/v1/sites/{site_id}/intents/{intent_id}/confirmation
```

Confirm body:

```json
{
  "confirmed": true,
  "user_id": "frontend_user",
  "page_form_state": {
    "mode": "profit"
  }
}
```

## MPC Precheck

```http
POST /api/v1/sites/{site_id}/mpc-input/prechecks
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "intent_id": "intent_20260612_100000_abcd",
  "forecast_version": "forecast_HFHYZHEMSV3_20260612_100000_preview",
  "horizon_minutes": 1440,
  "resolution_seconds": 900,
  "page_form_state": {
    "mode": "profit",
    "grid_import_cap_kw": 500,
    "grid_export_cap_kw": 100
  }
}
```

## Strategy Proposal

Runs readiness checks, forecast/MPC orchestration, optimization, card generation, chart data, and explanation generation.

```http
POST /api/v1/sites/{site_id}/strategy-proposals
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "intent_id": "intent_20260612_100000_abcd",
  "user_objective": "Help me maximize profit tomorrow.",
  "response_language": "en-US",
  "forecast_version": "forecast_HFHYZHEMSV3_20260612_100000_preview",
  "horizon_minutes": 1440,
  "resolution_seconds": 900,
  "run_mpc": true,
  "page_form_state": {
    "mode": "profit",
    "grid_import_cap_kw": 500,
    "grid_export_cap_kw": 100,
    "target_terminal_soc": 0.1
  }
}
```

When `forecast_version` is provided, MPC uses that stored forecast package so the calculation data matches the prediction chart data.

Important response fields:

```json
{
  "proposal_id": "proposal_20260612_100100_abcd",
  "status": "ready",
  "currency": "EUR",
  "price_unit": "EUR/kWh",
  "recommended_strategy": {},
  "strategy_bundle": {},
  "review_cards": [],
  "impact_metrics": {},
  "chart_data": {},
  "chart_analysis": {},
  "mpc_run": {
    "status": "pass",
    "warnings": [],
    "errors": []
  },
  "warnings": [],
  "errors": []
}
```

Status handling:

```text
ready: proposal can be reviewed and applied
warning: proposal is usable but should show warnings
failed: block apply and show errors
missing_required_inputs: block apply and show missing data
```

Chart behavior:

- Forecast preview: use `forecast.records`; show only available forecast series.
- After strategy proposal: use `chart_data`; show MPC result subplots when non-zero/non-empty values are present.
- `After MPC` represents optimized grid import/load interaction after dispatch, not raw load.

## Draft And Final Apply

Create reviewed draft:

```http
POST /api/v1/sites/{site_id}/strategy-drafts
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "proposal_id": "proposal_20260612_100100_abcd",
  "apply_confirmed": true,
  "user_id": "frontend_user",
  "approved_card_ids": [],
  "approved_group_modes": [],
  "debug_confirmed": false
}
```

Final save/apply:

```http
POST /api/v1/sites/{site_id}/strategy-applications
Authorization: Bearer <api_key>
Content-Type: application/json
```

Body:

```json
{
  "draft_id": "draft_20260612_100200_abcd",
  "strong_confirmation": true,
  "user_id": "frontend_user",
  "page_form_state": {
    "mode": "profit"
  }
}
```

## Current Strategy

```http
GET /api/v1/sites/{site_id}/strategies/current
Authorization: Bearer <api_key>
```

Compatibility alias:

```http
GET /api/v1/sites/{site_id}/strategy-current
Authorization: Bearer <api_key>
```

Legacy endpoint:

```http
GET /sites/{site_id}/strategy/current
```

## Endpoint Summary

```text
GET    /api/v1/health
GET    /api/v1/version
GET    /api/v1/sites
GET    /api/v1/sites/{site_id}

POST   /api/v1/sites/{site_id}/forecasts
GET    /api/v1/sites/{site_id}/forecasts/latest
GET    /api/v1/sites/{site_id}/forecasts/{forecast_id}

POST   /api/v1/sites/{site_id}/intents
GET    /api/v1/sites/{site_id}/intents/{intent_id}
POST   /api/v1/sites/{site_id}/intents/{intent_id}/followups
PUT    /api/v1/sites/{site_id}/intents/{intent_id}/confirmation

POST   /api/v1/sites/{site_id}/mpc-input/prechecks
POST   /api/v1/sites/{site_id}/strategy-proposals
GET    /api/v1/sites/{site_id}/strategy-proposals/{proposal_id}
POST   /api/v1/sites/{site_id}/strategy-validations
POST   /api/v1/sites/{site_id}/strategy-drafts
GET    /api/v1/sites/{site_id}/strategy-drafts/{draft_id}
POST   /api/v1/sites/{site_id}/strategy-applications
GET    /api/v1/sites/{site_id}/strategy-applications/{application_id}
GET    /api/v1/sites/{site_id}/strategies/current
GET    /api/v1/sites/{site_id}/strategy-current
```
