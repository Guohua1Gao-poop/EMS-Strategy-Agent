import { invalidArgument, notConfigured } from './shared.js'
import { TimeSeriesTrendProvider } from './timeseries.js'
import { normalizeToolTimeRange } from '../../time/requestTimeRange.js'

const SUPPORTED_METRICS = new Set([
  'load_power',
  'use_electricity',
  'selected_pcs_power',
  'pv_dc_power',
  'mppt_power',
])

const ALIASES = {
  load: 'load_power',
  load_power: 'load_power',
  useelectricity: 'use_electricity',
  use_electricity: 'use_electricity',
  pv_dc: 'pv_dc_power',
  'pv(dc)': 'pv_dc_power',
  pv_dc_power: 'pv_dc_power',
  mppt: 'mppt_power',
  mppt_power: 'mppt_power',
  selected_pcs: 'selected_pcs_power',
  selected_pcs_power: 'selected_pcs_power',
  pcs_selected_power: 'selected_pcs_power',
}

export class DerivedMetricProvider {
  constructor(settings) {
    this.settings = settings
  }

  async query({ metric, site_id: siteId, start = null, end = null, filters = {} }, context = null) {
    let args
    try {
      args = buildDerivedArgs({
        metric,
        siteId,
        start,
        end,
        filters,
        timezone: this.settings.defaultTimezone,
        context,
      })
    } catch (error) {
      return invalidArgument(error.message)
    }

    return notConfigured('derived_metric_query', 'derived_metric_query interface is ready, but native TDengine derived calculation is not configured.', {
      metric: args.metric,
      site_id: args.site_id,
      query_mode: args.query_mode,
      formula: formulaFor(args.metric),
      rows: [],
      points: [],
      row_count: 0,
      warnings: ['V8 已注册派生指标工具；真实 TDengine 源字段聚合需配置 DataQueryToolkit 派生计算扩展。'],
    })
  }
}

export class DerivedMetricTrendProvider {
  constructor(settings) {
    this.settings = settings
    this.trend = new TimeSeriesTrendProvider(settings)
  }

  async query(input, context = null) {
    let args
    try {
      args = buildDerivedArgs({
        metric: input.metric,
        siteId: input.site_id,
        start: input.start,
        end: input.end,
        filters: input.filters ?? {},
        timezone: this.settings.defaultTimezone,
        context,
      })
    } catch (error) {
      return invalidArgument(error.message)
    }

    return {
      status: 'not_configured',
      message: 'derived_metric_trend_query interface is ready, but native TDengine derived trend calculation is not configured.',
      data: {
        metric: args.metric,
        site_id: args.site_id,
        query_mode: 'trend',
        unit: 'kW',
        start: args.start,
        end: args.end,
        granularity: input.filters?.granularity ?? 'auto',
        formula: formulaFor(args.metric),
        calculation_type: 'derived',
        rows: [],
        points: [],
        row_count: 0,
        data_quality: {
          coverage_ratio: 0,
          missing_fields: [],
        },
        warnings: ['V8 已注册派生趋势工具；真实 TDengine 源字段聚合需配置 DataQueryToolkit 派生趋势扩展。'],
      },
      source: {
        system: 'DataQueryToolkit',
        tool: 'derived_metric_trend_query',
        configured: false,
      },
      warnings: ['未配置 V8 原生派生趋势计算数据源。'],
    }
  }
}

function buildDerivedArgs({
  metric,
  siteId,
  start,
  end,
  filters,
  timezone = 'Asia/Shanghai',
  context = null,
}) {
  const metricName = normalizeMetricName(metric)
  if (!SUPPORTED_METRICS.has(metricName)) throw new Error(`unsupported derived metric: ${metricName || metric}`)
  const normalizedSiteId = String(siteId ?? '').trim()
  if (!normalizedSiteId) throw new Error('site_id is required.')
  if (!/^[A-Za-z0-9_]+$/.test(normalizedSiteId)) throw new Error(`unsafe site_id: ${normalizedSiteId}`)
  if (!filters || typeof filters !== 'object' || Array.isArray(filters)) throw new Error('filters must be an object.')
  const allowedKeys = ['limit', 'order', 'query_mode', 'mode', 'granularity', 'max_points']
  const forbiddenKeys = Object.keys(filters).filter(key => !allowedKeys.includes(key))
  if (forbiddenKeys.length) throw new Error(`unsupported filters keys: ${JSON.stringify(forbiddenKeys.sort())}`)

  const normalizedRange = normalizeToolTimeRange({ start, end, timezone, context })
  const startTime = clean(normalizedRange.start)
  const endTime = clean(normalizedRange.end)
  if (Boolean(startTime) !== Boolean(endTime)) throw new Error('start and end must be provided together.')
  const queryMode = startTime && endTime ? 'range' : 'latest'
  if (filters.query_mode && filters.query_mode !== queryMode) {
    throw new Error(`query_mode must be ${queryMode} for the provided time arguments.`)
  }
  const mode = normalizeMode(filters.mode)
  if (filters.mode && String(filters.mode).trim().toLowerCase() !== 'auto' && !mode) {
    throw new Error('mode must be one of: auto, ongrid, offgrid.')
  }

  return {
    metric: metricName,
    site_id: normalizedSiteId,
    query_mode: queryMode,
    start: startTime,
    end: endTime,
    mode,
  }
}

function normalizeMetricName(metric) {
  const text = String(metric ?? '').trim().toLowerCase().replaceAll(' ', '_').replaceAll('-', '_')
  return ALIASES[text] ?? text
}

function clean(value) {
  if (value === null || value === undefined) return null
  const text = String(value).trim()
  return text || null
}

function normalizeMode(mode) {
  if (mode === null || mode === undefined) return null
  const text = String(mode).trim().toLowerCase()
  if (!text || text === 'auto') return null
  if (['ongrid', 'grid', 'grid_connected', '并网'].includes(text)) return 'ongrid'
  if (['offgrid', 'isolated', 'grid_disconnected', '离网'].includes(text)) return 'offgrid'
  return null
}

function formulaFor(metric) {
  return {
    load_power:
      'sum(grid_total_active_power) + sum(pv.active_power) + selected_pcs_power',
    use_electricity:
      'sum(grid_total_active_power) + sum(pv.active_power) + selected_pcs_power',
    selected_pcs_power:
      'sum(ongrid ? pcs_grid_side_total_active_power : pcs_isolated_side_total_active_power)',
    pv_dc_power:
      'first_available(sum(pv.pv_total_power), sum(pvcon.pvcon_total_power), sum(pvcon.dcdc_power))',
    mppt_power:
      'sum(pv_voltage_list[i] * pv_current_list[i] / 1000) or sum(pvcon_power_list_json) or pv_total_power',
  }[metric]
}
