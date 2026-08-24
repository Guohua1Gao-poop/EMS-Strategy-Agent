# EMS Strategy Agent

Strategy Agent for energy storage MPC configuration. The repository contains the frontend strategy configuration UI, FastAPI backend, forecast service, MPC input builder, legacy MPC runner integration, data toolkit, deployment scripts, and product documentation.

## What Is Included

- `frontend/`: Strategy configuration page and right-side Strategy Agent UI.
- `backend/Agent/`: FastAPI backend for intent confirmation, forecast preview, MPC precheck, proposal generation, draft apply, validation, save, and audit.
- `backend/mpc_controller/` and `backend/legacy_mpc_controller/`: MPC calculation engines and adapters.
- `backend/data-toolkit/` and `data-toolkit/`: cloud data access toolkit and metric knowledge base.
- `config/`: site and tariff configuration examples.
- `产品定义与功能说明.md`: current product definition and functional scope.
- `README_CLOUD_DEPLOY.md` and deployment scripts for Docker/Linux and Windows.

## Current Runtime Mode

The local realtime startup script is configured to call the remote V8 Agent gateway:

```text
V8 Agent API: http://47.99.70.238:18080
Backend:      http://127.0.0.1:18180
Frontend:     http://127.0.0.1:18181
```

The backend prefers remote V8 Agent parsing, then OpenAI-compatible parsing, then local controlled fallback. When the remote V8 endpoint returns chat text without a `get_strategy` tool call, the backend marks the result as `v8_agent_hybrid` and completes the controlled strategy intent locally.

## Local Realtime Start

Create backend secrets locally from examples first. Do not commit `.env` files.

```powershell
copy .env.example .env
copy backend\Agent\.env.example backend\Agent\.env
```

Then set the required server-side keys in the environment or in `backend\Agent\.env`, especially `AGENT_API_KEY` or `V8_AGENT_API_KEY`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_realtime_strategy_agent.ps1
```

Open:

```text
http://127.0.0.1:18181/?site_id=HFHYZHEMSV3
```

## Security Boundary

Runtime secrets, `.env` files, logs, forecast packages, MPC run outputs, weather/ENTSO-E caches, and local data toolkit credentials are intentionally excluded from Git. Use `.env.example` and `toolkit_config.example.json` as templates only.

The current save flow persists strategy drafts and audit records in the backend store. It does not directly dispatch commands to EMS, PCS, BMS, or field equipment.

## Main Documentation

- Product definition: `产品定义与功能说明.md`
- Cloud deployment: `README_CLOUD_DEPLOY.md`
- Backend API: `backend/Agent/docs/REST_API_V1.md`
- Forecast service: `backend/Agent/forecast_service/README.md`
- MPC input builder: `backend/Agent/mpc_input_builder/README.md`
