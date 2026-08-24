const DEFAULT_MAX_CHARS = 1200

export class ToolResultSummarizer {
  constructor({ maxChars = DEFAULT_MAX_CHARS } = {}) {
    this.maxChars = positive(maxChars, DEFAULT_MAX_CHARS)
  }

  summarizeMessage(message, options = {}) {
    const maxChars = positive(options.maxChars, this.maxChars)
    const raw = message?.metadata?.raw
    const summary = summarizeToolPayload({
      toolName: message?.toolName,
      input: message?.metadata?.input,
      raw,
      content: message?.content,
      success: message?.success,
      error: message?.error,
    })
    return compactText(summary, maxChars)
  }

  summarizeResult(result, options = {}) {
    const maxChars = positive(options.maxChars, this.maxChars)
    const summary = summarizeToolPayload({
      toolName: result?.toolName,
      input: result?.input,
      raw: result?.raw,
      content: result?.content,
      success: result?.success,
      error: result?.error,
    })
    return compactText(summary, maxChars)
  }
}

export function summarizeToolPayload({ toolName, input, raw, content, success, error }) {
  const name = toolName ?? 'tool'
  if (success === false) {
    return [
      `Tool ${name} failed.`,
      error ? `Error: ${error}` : null,
      input ? `Input: ${safeJson(input, 500)}` : null,
    ].filter(Boolean).join('\n')
  }

  if (raw && typeof raw === 'object') {
    const status = raw.status ? `status=${raw.status}` : null
    const message = raw.message ? `message=${raw.message}` : null
    const data = raw.data && typeof raw.data === 'object' ? raw.data : null

    if (name === 'business_db_query') {
      return summarizeBusinessDb({ name, status, message, data, input })
    }
    if (name === 'timeseries_query') {
      return summarizeTimeseries({ name, status, message, data, input, trend: false })
    }
    if (name === 'timeseries_trend_query') {
      return summarizeTimeseries({ name, status, message, data, input, trend: true })
    }
    if (name === 'derived_metric_query' || name === 'derived_metric_trend_query') {
      return summarizeDerivedMetric({ name, status, message, data, input })
    }
    if (name === 'rag_search' || name === 'attachment_search') {
      return summarizeSearch({ name, status, message, data, input })
    }
    if (name === 'calculate_metric') {
      return summarizeCalculation({ name, status, message, data, input })
    }

    // MPC Agent tools
    if (name === 'get_strategy') {
      return summarizeMpcGetStrategy({ name, data, input })
    }
    if (name === 'get_site_status') {
      return summarizeMpcGetSiteStatus({ name, data })
    }
    if (name === 'get_benchmark_summary') {
      return summarizeMpcGetBenchmark({ name, data })
    }

    return [
      `Tool ${name} succeeded.`,
      status,
      message,
      data ? summarizeObject(data) : null,
      input ? `Input: ${safeJson(input, 500)}` : null,
    ].filter(Boolean).join('\n')
  }

  return [
    `Tool ${name} returned:`,
    typeof content === 'string' ? content : safeJson(content),
  ].filter(Boolean).join('\n')
}

function summarizeBusinessDb({ name, status, message, data, input }) {
  const queryName = data?.query_name ?? input?.query_name
  const rows = Array.isArray(data?.rows) ? data.rows : []
  const rowCount = data?.row_count ?? rows.length
  const lines = [
    `Tool ${name} succeeded.`,
    status,
    message,
    queryName ? `query_name=${queryName}` : null,
    `row_count=${rowCount}`,
  ]

  if (queryName === 'site_profile' && rows.length) {
    const sites = rows.slice(0, 8).map(row => {
      const item = rowObject(row, data?.columns)
      const siteId = item.site_id ?? item.station_id ?? item.id ?? item.siteId
      const siteName = item.site_name ?? item.station_name ?? item.name ?? item.siteName
      const online = item.online_status ?? item.onlineStatus
      return [siteId, siteName, online !== undefined ? `online_status=${online}` : null].filter(Boolean).join(' | ')
    })
    lines.push(`sites=${sites.join('; ')}`)
  } else if (queryName === 'alarm_events' && rows.length) {
    const alarms = rows.slice(0, 12).map(row => {
      const title = row.alarm_name ?? row.name ?? row.title ?? row.event_name ?? row.content
      const level = row.level ?? row.severity ?? row.alarm_level
      return [title, level ? `level=${level}` : null].filter(Boolean).join(' | ')
    })
    lines.push(`alarms=${alarms.join('; ')}`)
  } else if (rows.length) {
    lines.push(`sample_rows=${safeJson(rows.slice(0, 3), 900)}`)
  }

  return lines.filter(Boolean).join('\n')
}

function rowObject(row, columns = []) {
  if (!Array.isArray(row)) return row && typeof row === 'object' ? row : {}
  const result = {}
  for (let index = 0; index < row.length; index++) {
    const column = columns[index]
    if (column) result[column] = row[index]
  }
  return result
}

function summarizeTimeseries({ name, status, message, data, input, trend }) {
  const metric = data?.metric ?? input?.metric
  const siteId = data?.site_id ?? input?.site_id
  const rowCount = data?.row_count ?? data?.rows?.length ?? data?.points?.length ?? 0
  const lines = [
    `Tool ${name} succeeded.`,
    status,
    message,
    siteId ? `site_id=${siteId}` : null,
    metric ? `metric=${metric}` : null,
    data?.query_mode ? `query_mode=${data.query_mode}` : null,
    `row_count=${rowCount}`,
  ]

  if (trend) {
    const summary = data?.summary
    if (summary && typeof summary === 'object') {
      lines.push(
        `summary: first=${formatValue(summary.first)}, last=${formatValue(summary.last)}, min=${formatValue(summary.min)}, max=${formatValue(summary.max)}, avg=${formatValue(summary.avg)}, delta=${formatValue(summary.delta)}`,
      )
    }
    const first = rowAt(data, 0)
    if (first) lines.push(`first_row=${first}`)
  }

  const latest = rowAt(data, -1)
  if (latest) lines.push(`latest=${latest}`)

  const warnings = Array.isArray(data?.warnings) ? data.warnings.filter(Boolean).slice(0, 5) : []
  if (warnings.length) lines.push(`warnings=${warnings.join('; ')}`)

  const resolved = data?.resolved
  if (resolved?.table) lines.push(`resolved_table=${resolved.table}`)

  return lines.filter(Boolean).join('\n')
}

function summarizeDerivedMetric({ name, status, message, data, input }) {
  const metric = data?.metric ?? input?.metric
  const siteId = data?.site_id ?? input?.site_id
  const lines = [
    `Tool ${name} succeeded.`,
    status,
    message,
    siteId ? `site_id=${siteId}` : null,
    metric ? `metric=${metric}` : null,
    data?.value !== undefined ? `value=${formatValue(data.value)}` : null,
    data?.row_count !== undefined ? `row_count=${data.row_count}` : null,
  ]
  if (data?.summary) lines.push(`summary=${safeJson(data.summary, 700)}`)
  return lines.filter(Boolean).join('\n')
}

function summarizeSearch({ name, status, message, data, input }) {
  const results = Array.isArray(data?.results) ? data.results : []
  const lines = [
    `Tool ${name} succeeded.`,
    status,
    message,
    input?.query ? `query=${input.query}` : null,
    `result_count=${data?.result_count ?? results.length}`,
  ]
  if (results.length) {
    lines.push(
      `top_results=${results.slice(0, 5).map(item => {
        const title = item.title ?? item.doc_id ?? 'untitled'
        const text = compactText(item.content ?? item.text ?? '', 180)
        return text ? `${title}: ${text}` : title
      }).join(' | ')}`,
    )
  }
  return lines.filter(Boolean).join('\n')
}

function summarizeCalculation({ name, status, message, data, input }) {
  return [
    `Tool ${name} succeeded.`,
    status,
    message,
    input?.metric_name ? `metric_name=${input.metric_name}` : null,
    data ? `data=${safeJson(data, 800)}` : null,
  ].filter(Boolean).join('\n')
}

// MPC Agent tool summarizers — compact, never raw JSON
function summarizeMpcGetStrategy({ name, data, input }) {
  const lines = [`Tool ${name} succeeded.`]
  if (data?.scenario) lines.push(`scenario=${data.scenario}`)
  if (data?.mode) lines.push(`mode=${data.mode}`)
  if (data?.constraints) {
    const c = data.constraints
    lines.push(`reserve=${c.reserve_minimum_pct ?? '?'}% discharge=${c.maximum_discharge_pct ?? '?'}% grid=${c.grid_charge_allowed ?? '?'}`)
  }
  if (data?.industrial_ledger) lines.push(`ledger=${data.industrial_ledger.slice(0, 80)}`)
  if (data?.control_periods?.length) {
    lines.push(`periods=${data.control_periods.map(p => p.period).join(' | ')}`)
  }
  return lines.filter(Boolean).join('\n')
}

function summarizeMpcGetSiteStatus({ name, data }) {
  const lines = [`Tool ${name} succeeded.`]
  if (data?.site_id) lines.push(`site=${data.site_id}`)
  if (data?.battery_capacity_kwh) lines.push(`capacity=${data.battery_capacity_kwh}kWh`)
  if (data?.p_ch_max_kw) lines.push(`pch_max=${data.p_ch_max_kw}kW pdis_max=${data.p_dis_max_kw}kW`)
  if (data?.grid_import_limit_kw) lines.push(`grid_import=${data.grid_import_limit_kw}kW`)
  if (data?.forecast_available !== undefined) lines.push(`forecast=${data.forecast_available ? 'available' : 'unavailable'}`)
  return lines.filter(Boolean).join('\n')
}

function summarizeMpcGetBenchmark({ name, data }) {
  return [`Tool ${name} succeeded.`, `backend=${data?.backend}`].filter(Boolean).join('\n')
}

function summarizeObject(value) {
  const keys = Object.keys(value).slice(0, 12)
  const parts = keys.map(key => {
    const item = value[key]
    if (Array.isArray(item)) return `${key}=array(${item.length})`
    if (item && typeof item === 'object') return `${key}=object(${Object.keys(item).length})`
    return `${key}=${formatValue(item)}`
  })
  return parts.join(', ')
}

function rowAt(data, index) {
  const rows = Array.isArray(data?.rows) ? data.rows : []
  if (!rows.length) return null
  const columns = Array.isArray(data?.columns) ? data.columns : []
  const row = rows.at(index)
  if (Array.isArray(row)) {
    if (columns.length === row.length) {
      return columns.map((column, index) => `${column}=${formatValue(row[index])}`).join(', ')
    }
    return row.map(formatValue).join(', ')
  }
  if (row && typeof row === 'object') return safeJson(row, 500)
  return formatValue(row)
}

function compactText(text, maxChars = DEFAULT_MAX_CHARS) {
  const value = String(text ?? '').replace(/\s+/g, ' ').trim()
  if (value.length <= maxChars) return value
  return `${value.slice(0, Math.max(0, maxChars - 24))} ... [truncated]`
}

function safeJson(value, maxChars = DEFAULT_MAX_CHARS) {
  try {
    return compactText(JSON.stringify(value), maxChars)
  } catch {
    return compactText(String(value), maxChars)
  }
}

function formatValue(value) {
  if (value === null || value === undefined) return '-'
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : String(Math.round(value * 1000) / 1000)
  return String(value)
}

function positive(value, fallback) {
  const number = Number.parseInt(value, 10)
  return Number.isFinite(number) && number > 0 ? number : fallback
}
