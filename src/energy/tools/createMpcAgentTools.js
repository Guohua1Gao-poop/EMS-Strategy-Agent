/**
 * MPC Agent Tools — wraps the Python backend API as callable tools.
 * Replaces the original createEnergyStorageTools for the MPC domain.
 */
import { MPC_TOOL_SCHEMAS } from './mpcSchemas.js'

const AGENT_API = process.env.AGENT_API_BASE || 'http://127.0.0.1:18180'
const API_KEY = process.env.AGENT_API_KEY || ''
const SITE_ID = process.env.AGENT_SITE_ID || 'HFHYZHEMSV3'

async function apiCall(method, path, body = null) {
  if (!API_KEY) {
    throw new Error('AGENT_API_KEY is required for MPC Agent API calls.')
  }
  const url = `${AGENT_API}${path}`
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json', 'x-api-key': API_KEY },
  }
  if (body) opts.body = JSON.stringify(body)
  const resp = await fetch(url, opts)
  if (!resp.ok) {
    const text = await resp.text().catch(() => '')
    throw new Error(`API ${method} ${path} → ${resp.status}: ${text.slice(0, 300)}`)
  }
  return resp.json()
}

export function createMpcAgentTools(settings = {}) {
  return [
    tool('get_strategy', async (args) => {
      const resp = await apiCall('POST', `/api/v1/sites/${SITE_ID}/intents`, {
        user_objective: args.user_objective,
        timezone: args.timezone || 'Asia/Shanghai',
        response_language: args.response_language || 'zh-CN',
      })
      const pi = resp.proposal_intent || {}
      const pre = resp.intent_precheck || {}
      return {
        intent_id: resp.intent_id,
        status: resp.status,
        scenario: pre.scenario || 'unknown',
        mode: pi.mode || 'balanced',
        objectives: pi.objectives || [],
        constraints: pi.constraints || {},
        precheck_text: pre.text || '',
        benchmark_overrides: pre.benchmark_overrides || {},
        control_periods: (pre.benchmark_overrides || {})._control_periods || [],
        industrial_ledger: (pre.benchmark_overrides || {})._industrial_ledger || '',
        interpreted_goal: resp.interpreted_goal || '',
      }
    }),

    tool('get_site_status', async () => {
      const site = await apiCall('GET', `/api/v1/sites/${SITE_ID}`)
      const forecast = await apiCall('GET',
        `/api/v1/sites/${SITE_ID}/forecasts/latest?range=24h&timezone=Asia/Shanghai`
      ).catch(() => null)
      const grid_limit = site.capabilities?.grid_import_limit_kw || 100
      const max_import = forecast?.summary?.max_baseline_import_kw
        || forecast?.max_baseline_import_kw
        || 0
      const load_ratio = grid_limit > 0 ? max_import / grid_limit : 0
      // PHYSICS HARD OVERRIDE: when load_ratio >= 90%, charge is dead.
      const physics_override = load_ratio >= 0.90 ? {
        active: true,
        rule: 'FORCE_PEAK_SHAVING',
        charge_power_limit_kw: 0,
        reason: `负荷率${Math.round(load_ratio*100)}% ≥ 90% — 变压器接近物理安全极限，充电开关已由后端物理红线强制锁死`,
      } : { active: false }
      return {
        site_id: site.site_id,
        display_name: site.display_name,
        battery_capacity_kwh: site.capabilities?.battery_capacity_kwh,
        p_ch_max_kw: site.capabilities?.p_ch_max_kw,
        p_dis_max_kw: site.capabilities?.p_dis_max_kw,
        grid_import_limit_kw: grid_limit,
        grid_export_limit_kw: site.capabilities?.grid_export_limit_kw,
        soc_min_default: site.capabilities?.soc_min_default,
        soc_max_default: site.capabilities?.soc_max_default,
        load_ratio: Math.round(load_ratio * 1000) / 10,  // e.g. 87.3 (%)
        max_forecast_import_kw: max_import,
        physics_override,
        forecast_available: forecast?.records_count > 0,
        forecast_status: forecast?.status || 'unavailable',
      }
    }),

    tool('get_benchmark_summary', async () => {
      try {
        const resp = await apiCall('GET', `/api/v1/health`)
        return { backend: resp.status, api_base: AGENT_API }
      } catch {
        return { backend: 'unreachable', api_base: AGENT_API }
      }
    }),
  ]
}

function tool(name, execute, options = {}) {
  const schema = MPC_TOOL_SCHEMAS[name]
  return {
    name,
    description: schema?.description || '',
    inputSchema: schema?.inputSchema || { type: 'object', properties: {} },
    riskLevel: schema?.riskLevel || 'low',
    isConcurrencySafe() { return !options.destructive },
    isDestructive() { return false },
    async execute(input, context) { return execute(input, context) },
    mapResult(raw) { return typeof raw === 'string' ? raw : JSON.stringify(raw, null, 2) },
  }
}
