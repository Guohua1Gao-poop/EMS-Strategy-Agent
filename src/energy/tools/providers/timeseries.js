import { callPythonToolkit, invalidArgument, toolkitSource } from './shared.js'
import { normalizeToolTimeRange } from '../../time/requestTimeRange.js'
import { resolveTrendSamplingPolicy } from '../../time/trendSamplingPolicy.js'

const NATURAL_TIME_WARNING = '\u5df2\u5c06\u81ea\u7136\u8bed\u8a00\u65f6\u95f4\u8f6c\u6362\u4e3a ISO-8601 \u65f6\u95f4\u8303\u56f4\u3002'
const TREND_AGGREGATION_FALLBACK_WARNING =
  '\u8d8b\u52bf\u805a\u5408\u67e5\u8be2\u672a\u6210\u529f\uff0c\u5df2\u56de\u9000\u5230\u666e\u901a\u65f6\u5e8f\u8303\u56f4\u67e5\u8be2\u3002'
const SITE_TABLE_CORRECTION_WARNING =
  '\u5e95\u5c42\u521d\u59cb\u89e3\u6790\u547d\u4e2d\u524d\u7f00\u76f8\u4f3c\u8868\uff0cV8 \u5df2\u91cd\u65b0\u67e5\u8be2\u5e76\u4f7f\u7528\u4e0e site_id \u7cbe\u786e\u5339\u914d\u7684\u6700\u7ec8\u8868\u3002'
const CURRENT_VALUE_WARNING =
  '\u5df2\u6839\u636e\u7528\u6237\u201c\u5f53\u524d/\u73b0\u5728/\u5b9e\u65f6\u201d\u8bed\u4e49\u6539\u4e3a\u6700\u65b0\u503c\u67e5\u8be2\u3002'
const DEFAULT_LATEST_START = '1970-01-01T00:00:00Z'
const DEFAULT_LATEST_END = '2100-01-01T00:00:00Z'

const ALLOWED_METRICS = new Set([
  'soc',
  'soh',
  'power',
  'ems_power',
  'pcs_power',
  'pv_power',
  'pvcon_power',
  'pcs_temperature',
  'battery_voltage',
  'battery_current',
  'battery_power',
  'charge_energy',
  'discharge_energy',
  'cell_voltage_max',
  'cell_voltage_min',
  'cell_temp_max',
  'cell_temp_min',
  'cell_temp_avg',
  'grid_power',
  'grid_voltage',
  'grid_current',
  'frequency',
  'tms_outlet_temp',
  'tms_inlet_temp',
  'fault_code',
])

const AMBIGUOUS_METRICS = {
  temperature:
    'temperature is ambiguous; use cell_temp_max, cell_temp_min, cell_temp_avg, pcs_temperature, tms_outlet_temp, or tms_inlet_temp.',
  temp:
    'temp is ambiguous; use cell_temp_max, cell_temp_min, cell_temp_avg, pcs_temperature, tms_outlet_temp, or tms_inlet_temp.',
  voltage:
    'voltage is ambiguous; use battery_voltage, cell_voltage_max, cell_voltage_min, or grid_voltage.',
  current: 'current is ambiguous; use battery_current or grid_current.',
}

const TENTH_DEGREE_METRICS = new Set(['cell_temp_max', 'cell_temp_min', 'cell_temp_avg'])

export class TimeSeriesProvider {
  constructor(settings) {
    this.settings = settings
  }

  async query({ metric, site_id: siteId, start = null, end = null, filters = {} }, context = null, options = {}) {
    let args
    const forceLatest = shouldForceLatestQuery({ start, end, filters, context, options })
    const effectiveFilters = forceLatest ? removeQueryMode(filters) : filters
    try {
      args = buildToolkitArgs({
        metric,
        siteId,
        start: forceLatest ? null : start,
        end: forceLatest ? null : end,
        filters: effectiveFilters,
        timezone: this.settings.defaultTimezone,
        context,
      })
    } catch (error) {
      return invalidArgument(error.message)
    }

    const response = await callPythonToolkit({
      settings: this.settings,
      toolName: 'get_data',
      args,
      requestIdPrefix: 'timeseries',
    })
    if (response.status !== 'ok') {
      response.data ??= {
        metric: args.metric,
        site_id: siteId,
        toolkit_tool: 'get_data',
        toolkit_args: args,
      }
      return response
    }

    const exactResponse = await correctSiteTableIfNeeded({
      response,
      settings: this.settings,
      args,
      siteId,
    })
    if (exactResponse.status !== 'ok') return exactResponse

    const payload = exactResponse.data ?? {}
    const columns = payload.columns ?? []
    const rows = normalizeMetricRows({
      metric: payload.metric ?? args.metric,
      columns,
      rows: payload.rows ?? [],
    })
    const warnings = [
      ...(payload.warnings ?? []),
      ...(args._timeWarnings ?? []),
      ...(forceLatest ? [CURRENT_VALUE_WARNING] : []),
    ]

    return {
      ...exactResponse,
      message: 'timeseries query succeeded',
      data: {
        metric: payload.metric ?? args.metric,
        site_id: siteId,
        query_mode: payload.query_mode ?? args.query_mode,
        columns,
        rows,
        points: rowsToPoints(columns, rows),
        row_count: payload.row_count ?? rows.length,
        warnings,
        resolved: {
          source: payload.source,
          database: payload.database,
          table: payload.table,
          field: payload.field,
        },
        raw: publicRawPayload(payload),
        time_correction: args._timeCorrection ?? null,
      },
      source: toolkitSource(
        this.settings,
        payload.toolkit_tool ?? 'get_data',
        args.metric,
        payload.database,
        payload.table,
      ),
      warnings,
    }
  }
}

export class TimeSeriesTrendProvider {
  constructor(settings) {
    this.timeseries = new TimeSeriesProvider(settings)
  }

  async query(input, context = null) {
    const inputFilters = input.filters ?? {}
    const normalizedRange = normalizeToolTimeRange({
      start: input.start,
      end: input.end,
      timezone: this.timeseries.settings.defaultTimezone,
      context,
    })
    const normalizedInput = {
      ...input,
      start: normalizedRange.start,
      end: normalizedRange.end,
    }
    const samplingPolicy = resolveTrendSamplingPolicy({
      start: normalizedInput.start,
      end: normalizedInput.end,
      filters: inputFilters,
    })
    const filters = {
      ...(inputFilters.fields ? { fields: inputFilters.fields } : {}),
      query_mode: 'range',
      order: inputFilters.order ?? 'ASC',
      limit: samplingPolicy.maxPoints,
    }

    const result = await this.queryAggregatedTrend({
      input: normalizedInput,
      filters,
      samplingPolicy,
      context,
    })
    if (result.status !== 'ok') return result

    const data = result.data ?? {}
    const values = extractNumericSeries(data)
    const summary = summarizeSeries(values)
    const warnings = [
      ...(data.warnings ?? []),
      ...(normalizedRange.changed ? [NATURAL_TIME_WARNING] : []),
      ...(normalizedRange.warnings ?? []),
    ]
    return {
      status: 'ok',
      message: 'timeseries trend query succeeded',
      data: {
        metric: data.metric,
        site_id: data.site_id,
        query_mode: 'trend',
        unit: inferUnit(data.metric),
        start: normalizedInput.start,
        end: normalizedInput.end,
        granularity: samplingPolicy.granularity,
        sampling: {
          strategy: samplingPolicy.name,
          granularity: samplingPolicy.granularity,
          interval: samplingPolicy.interval,
          aggregate: samplingPolicy.aggregate,
          max_points: samplingPolicy.maxPoints,
          expected_points: samplingPolicy.expectedPoints ?? null,
          span_days: samplingPolicy.spanDays,
          backend_aggregation: data.sampling?.backend_aggregation ?? false,
          fallback: data.sampling?.fallback ?? false,
        },
        columns: data.columns,
        rows: data.rows,
        points: values.map(item => ({ timestamp: item.timestamp, value: item.value })),
        row_count: values.length,
        summary,
        data_quality: {
          coverage_ratio: coverageRatio(values.length, samplingPolicy.expectedPoints),
          source_row_count: data.row_count ?? values.length,
        },
        resolved: data.resolved,
        warnings,
        raw: publicRawPayload(data.raw),
        time_correction: normalizedRange.correction ?? data.time_correction ?? null,
      },
      source: result.source,
      warnings,
    }
  }

  async queryAggregatedTrend({ input, filters, samplingPolicy, context }) {
    const resolveResult = await this.timeseries.query({
      ...input,
      filters: {
        ...filters,
        limit: 1,
      },
    }, context, { preserveTimeRange: true })
    if (resolveResult.status !== 'ok') return resolveResult

    const resolved = resolveResult.data?.resolved ?? {}
    const metric = resolveResult.data?.metric ?? input.metric
    const columns = resolveTrendColumns(resolveResult.data)
    if (!resolved.database || !resolved.table || columns.length < 2 || !samplingPolicy.interval) {
      const fallback = await this.timeseries.query({ ...input, filters }, context, { preserveTimeRange: true })
      return annotateTrendResult(fallback, {
        samplingPolicy,
        backendAggregation: false,
        fallback: true,
        warnings: [TREND_AGGREGATION_FALLBACK_WARNING],
      })
    }

    const aggregateArgs = {
      source: resolved.source ?? 'tdengine_http',
      database: resolved.database,
      table: resolved.table,
      time_field: columns[0] ?? 'ts',
      start_time: input.start,
      end_time: input.end,
      columns,
      limit: samplingPolicy.maxPoints,
      order: filters.order ?? 'ASC',
      aggregate: samplingPolicy.aggregate,
      interval: samplingPolicy.interval,
    }

    const aggregateResult = await callPythonToolkit({
      settings: this.timeseries.settings,
      toolName: 'query_timeseries',
      args: aggregateArgs,
      requestIdPrefix: 'timeseries-trend',
    })
    if (aggregateResult.status !== 'ok') {
      const fallback = await this.timeseries.query({ ...input, filters }, context, { preserveTimeRange: true })
      return annotateTrendResult(fallback, {
        samplingPolicy,
        backendAggregation: false,
        fallback: true,
        warnings: [
          TREND_AGGREGATION_FALLBACK_WARNING,
          aggregateResult.message,
        ].filter(Boolean),
      })
    }

    const payload = aggregateResult.data ?? {}
    const rows = normalizeMetricRows({
      metric,
      columns: payload.columns ?? [],
      rows: payload.rows ?? [],
    })
    const warnings = [
      ...(resolveResult.data?.warnings ?? []),
      ...(payload.warnings ?? []),
      ...(samplingPolicy.warnings ?? []),
    ]

    return {
      ...aggregateResult,
      message: 'timeseries trend aggregation query succeeded',
      data: {
        metric,
        site_id: input.site_id,
        query_mode: 'trend',
        columns: payload.columns ?? [],
        rows,
        points: rowsToPoints(payload.columns ?? [], rows),
        row_count: payload.row_count ?? rows.length,
        warnings,
        resolved,
        raw: {
          ...payload,
          metric,
          source: resolved.source,
          table: resolved.table,
          field: resolved.field,
          toolkit_tool: 'query_timeseries',
          toolkit_args: aggregateArgs,
        },
        time_correction: resolveResult.data?.time_correction ?? null,
        sampling: {
          backend_aggregation: true,
          fallback: false,
        },
      },
      source: toolkitSource(
        this.timeseries.settings,
        'query_timeseries',
        metric,
        resolved.database,
        resolved.table,
      ),
      warnings,
    }
  }
}

export function buildToolkitArgs({
  metric,
  siteId,
  start,
  end,
  filters,
  timezone = 'Asia/Shanghai',
  context = null,
}) {
  const metricName = String(metric ?? '').trim()
  if (!metricName) throw new Error('metric is required.')
  if (AMBIGUOUS_METRICS[metricName]) throw new Error(AMBIGUOUS_METRICS[metricName])
  if (!ALLOWED_METRICS.has(metricName)) throw new Error(`unsupported metric: ${metricName}`)

  const normalizedSiteId = String(siteId ?? '').trim()
  if (!normalizedSiteId) throw new Error('site_id is required.')
  if (!filters || typeof filters !== 'object' || Array.isArray(filters)) {
    throw new Error('filters must be an object.')
  }
  const forbiddenKeys = Object.keys(filters).filter(key => !['limit', 'order', 'fields', 'query_mode'].includes(key))
  if (forbiddenKeys.length) throw new Error(`unsupported filters keys: ${JSON.stringify(forbiddenKeys.sort())}`)

  const normalizedRange = normalizeToolTimeRange({ start, end, timezone, context })
  const startTime = cleanOptionalText(normalizedRange.start)
  const endTime = cleanOptionalText(normalizedRange.end)
  if (Boolean(startTime) !== Boolean(endTime)) throw new Error('start and end must be provided together.')

  const queryMode = startTime && endTime ? 'range' : 'latest'
  if (filters.query_mode && filters.query_mode !== queryMode) {
    throw new Error(`query_mode must be ${queryMode} for the provided time arguments.`)
  }

  const args = {
    metric: metricName,
    query_mode: queryMode,
    entity_id: normalizedSiteId,
    limit: limit(filters),
    order: order(filters),
  }
  if (filters.fields) args.fields = fields(filters.fields)
  if (queryMode === 'range') {
    validateTimeOrder(startTime, endTime)
    args.start_time = startTime
    args.end_time = endTime
  }
  attachInternal(args, '_timeWarnings', normalizedRange.warnings ?? [])
  attachInternal(args, '_timeCorrection', normalizedRange.correction ?? null)
  return args
}

function attachInternal(target, key, value) {
  Object.defineProperty(target, key, {
    value,
    enumerable: false,
    configurable: true,
  })
}

function cleanOptionalText(value) {
  if (value === null || value === undefined) return null
  const text = String(value).trim()
  return text || null
}

function validateTimeOrder(start, end) {
  const startTime = Date.parse(start)
  const endTime = Date.parse(end)
  if (!Number.isFinite(startTime) || !Number.isFinite(endTime)) {
    throw new Error('start and end must be ISO-8601 datetime strings.')
  }
  if (startTime >= endTime) throw new Error('start must be earlier than end.')
}

function limit(filters) {
  const value = Number.parseInt(filters.limit ?? 100, 10)
  if (!Number.isFinite(value) || value < 1) throw new Error('limit must be >= 1.')
  return Math.min(value, 1000)
}

function order(filters) {
  const value = String(filters.order ?? 'DESC').toUpperCase()
  if (!['ASC', 'DESC'].includes(value)) throw new Error('order must be ASC or DESC.')
  return value
}

function fields(value) {
  if (!Array.isArray(value)) throw new Error('fields must be a list.')
  return value.map(field => {
    const text = String(field)
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(text)) throw new Error(`unsafe field name: ${text}`)
    return text
  })
}

function annotateTrendResult(result, { samplingPolicy, backendAggregation, fallback, warnings = [] }) {
  if (result.status !== 'ok') return result
  result.data ??= {}
  result.data.sampling = {
    ...(result.data.sampling ?? {}),
    backend_aggregation: backendAggregation,
    fallback,
  }
  result.data.warnings = [
    ...(result.data.warnings ?? []),
    ...(samplingPolicy.warnings ?? []),
    ...warnings,
  ]
  result.warnings = [...(result.warnings ?? []), ...(samplingPolicy.warnings ?? []), ...warnings]
  return result
}

function resolveTrendColumns(data) {
  const columns = data?.columns ?? []
  if (columns.length >= 2) return columns
  const resolved = data?.resolved ?? {}
  return [resolved.time_field ?? 'ts', resolved.field].filter(Boolean)
}

async function correctSiteTableIfNeeded({ response, settings, args, siteId }) {
  const payload = response.data ?? {}
  const table = payload.table
  if (!table || siteTableMatchesSiteId(table, siteId)) return response

  const source = payload.source ?? 'tdengine_http'
  const database = payload.database
  const field = payload.field
  if (!database || !field) return response

  const tableResult = await callPythonToolkit({
    settings,
    toolName: 'list_tables',
    args: {
      source,
      database,
      table_kind: 'all',
      page: 1,
      page_size: 1000,
    },
    requestIdPrefix: 'timeseries-tables',
  })
  if (tableResult.status !== 'ok') return tableResult

  const tableNames = (tableResult.data?.items ?? []).map(item => item.table_name).filter(Boolean)
  const exactTable = await findExactTableWithField({
    settings,
    source,
    database,
    tableNames,
    currentTable: table,
    siteId,
    field,
  })
  if (!exactTable) return response

  const columns = normalizeQueryColumns(payload.columns, field)
  const queryArgs = {
    source,
    database,
    table: exactTable,
    time_field: columns[0] ?? 'ts',
    start_time: args.query_mode === 'range' ? args.start_time : DEFAULT_LATEST_START,
    end_time: args.query_mode === 'range' ? args.end_time : DEFAULT_LATEST_END,
    columns,
    limit: args.query_mode === 'latest' ? 1 : args.limit,
    order: args.order,
  }

  const exactResponse = await callPythonToolkit({
    settings,
    toolName: 'query_timeseries',
    args: queryArgs,
    requestIdPrefix: 'timeseries-exact-site',
  })
  if (exactResponse.status !== 'ok') return exactResponse

  const exactPayload = exactResponse.data ?? {}
  exactResponse.data = {
    ...exactPayload,
    metric: payload.metric ?? args.metric,
    query_mode: payload.query_mode ?? args.query_mode,
    source,
    database,
    table: exactTable,
    field,
    warnings: [
      ...(payload.warnings ?? []),
      ...(exactPayload.warnings ?? []),
      SITE_TABLE_CORRECTION_WARNING,
    ],
    original_resolved: {
      source,
      database,
      table,
      field,
    },
    toolkit_tool: 'query_timeseries',
    toolkit_args: queryArgs,
  }
  exactResponse.warnings = [
    ...(response.warnings ?? []),
    ...(exactResponse.warnings ?? []),
    SITE_TABLE_CORRECTION_WARNING,
  ]
  return exactResponse
}

function publicRawPayload(payload) {
  if (!payload || typeof payload !== 'object') return payload
  const { original_resolved: _originalResolved, resolve_raw: _resolveRaw, ...publicPayload } = payload
  return publicPayload
}

async function findExactTableWithField({ settings, source, database, tableNames, currentTable, siteId, field }) {
  const candidates = preferExactSiteTableNames(tableNames, currentTable, siteId)
  for (const table of candidates) {
    const description = await callPythonToolkit({
      settings,
      toolName: 'describe_table',
      args: { source, database, table },
      requestIdPrefix: 'timeseries-describe',
    })
    if (description.status !== 'ok') continue
    const columns = description.data?.columns ?? []
    if (columns.some(column => column.name === field)) return table
  }
  return null
}

export function preferExactSiteTableNames(tableNames, currentTable, siteId) {
  const candidates = tableNames.filter(table => siteTableMatchesSiteId(table, siteId))
  const currentPrefix = tablePrefixBeforeSite(currentTable, siteId)
  return candidates.sort((left, right) => {
    const leftSamePrefix = currentPrefix && left.toLowerCase().startsWith(currentPrefix)
    const rightSamePrefix = currentPrefix && right.toLowerCase().startsWith(currentPrefix)
    if (leftSamePrefix !== rightSamePrefix) return leftSamePrefix ? -1 : 1
    return left.length - right.length || left.localeCompare(right)
  })
}

export function siteTableMatchesSiteId(table, siteId) {
  const normalizedTable = String(table ?? '').toLowerCase()
  const normalizedSiteId = String(siteId ?? '').trim().toLowerCase()
  if (!normalizedTable || !normalizedSiteId) return false
  const index = normalizedTable.indexOf(normalizedSiteId)
  if (index < 0) return false
  const before = index === 0 ? '_' : normalizedTable[index - 1]
  const afterIndex = index + normalizedSiteId.length
  const after = afterIndex >= normalizedTable.length ? '_' : normalizedTable[afterIndex]
  return isTableBoundary(before) && isTableBoundary(after)
}

function tablePrefixBeforeSite(table, siteId) {
  const normalizedTable = String(table ?? '').toLowerCase()
  const normalizedSiteId = String(siteId ?? '').trim().toLowerCase()
  const index = normalizedTable.indexOf(normalizedSiteId)
  return index >= 0 ? normalizedTable.slice(0, index) : ''
}

function isTableBoundary(char) {
  return char === '_' || char === '-' || char === '.'
}

function normalizeQueryColumns(columns, field) {
  const normalized = Array.isArray(columns) && columns.length >= 2 ? [...columns] : ['ts', field]
  if (!normalized.includes(field)) normalized.push(field)
  if (normalized[0] !== 'ts') {
    return ['ts', ...normalized.filter(column => column !== 'ts')]
  }
  return normalized
}

function shouldForceLatestQuery({ start, end, filters, context, options }) {
  if (options?.preserveTimeRange) return false
  if (String(filters?.query_mode ?? '').toLowerCase() === 'latest') return true
  if (isNowExpression(start) && (!end || isNowExpression(end))) return true
  return isCurrentValueQuestion(latestUserText(context))
}

function removeQueryMode(filters = {}) {
  const { query_mode: _queryMode, ...rest } = filters ?? {}
  return rest
}

function isCurrentValueQuestion(text) {
  const source = String(text ?? '').toLowerCase()
  if (!source) return false
  const hasCurrentToken =
    /\b(now|current|currently|latest|realtime|real-time|real\s*time)\b/i.test(source) ||
    /现在|当前|此刻|实时|最新|目前/u.test(source)
  const asksPointValue =
    /\b(what\s+is|how\s+much|value|reading)\b/i.test(source) ||
    /是多少|为多少|多少|数值|读数/u.test(source)
  if (!hasCurrentToken && !asksPointValue) return false
  return !/趋势|变化|曲线|历史|过去|今日|今天|昨日|昨天|本周|上周|这周|本月|上月|今年|去年|一周|一个月|一年|两年|\b(today|yesterday|week|month|year|last|past|trend|history)\b/i.test(source)
}

function latestUserText(context) {
  const direct = context?.requestContext?.message
  if (typeof direct === 'string' && direct.trim()) return direct
  const messages = context?.session?.messages
  if (!Array.isArray(messages)) return ''
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index]
    if (message?.role === 'user' && typeof message.content === 'string') return message.content
  }
  return ''
}

function isNowExpression(value) {
  const text = String(value ?? '').trim().toLowerCase()
  return ['now', 'current', 'currently', '现在', '当前', '此刻', '实时', '最新'].includes(text)
}

function rowsToPoints(columns, rows) {
  return rows.map(row => {
    const values = Object.fromEntries(columns.map((column, index) => [column, row[index]]))
    const timestamp = values.ts
    delete values.ts
    return { timestamp, values }
  })
}

function normalizeMetricRows({ metric, columns, rows }) {
  if (!TENTH_DEGREE_METRICS.has(metric)) return rows
  const valueIndex = columns.findIndex(column => column !== 'ts')
  if (valueIndex < 0) return rows
  return rows.map(row => {
    const copy = [...row]
    const number = Number(copy[valueIndex])
    if (Number.isFinite(number) && Math.abs(number) > 120) copy[valueIndex] = number / 10
    return copy
  })
}

function extractNumericSeries(data) {
  const columns = data.columns ?? []
  const valueIndex = columns.findIndex(column => column !== 'ts')
  if (valueIndex < 0) return []
  return (data.rows ?? [])
    .map(row => ({
      timestamp: row[0],
      value: Number(row[valueIndex]),
    }))
    .filter(item => Number.isFinite(item.value))
}

function summarizeSeries(values) {
  if (!values.length) {
    return { first: null, last: null, min: null, max: null, avg: null, delta: null }
  }
  const nums = values.map(item => item.value)
  const sum = nums.reduce((total, item) => total + item, 0)
  let minIndex = 0
  let maxIndex = 0
  nums.forEach((value, index) => {
    if (value < nums[minIndex]) minIndex = index
    if (value > nums[maxIndex]) maxIndex = index
  })
  return {
    first: nums[0],
    last: nums.at(-1),
    min: nums[minIndex],
    max: nums[maxIndex],
    avg: sum / nums.length,
    delta: nums.at(-1) - nums[0],
    min_time: values[minIndex].timestamp,
    peak_time: values[maxIndex].timestamp,
  }
}

function coverageRatio(rowCount, expectedPoints) {
  if (!rowCount) return 0
  if (!Number.isFinite(expectedPoints) || expectedPoints <= 0) return 1
  return Math.min(1, rowCount / expectedPoints)
}

function inferUnit(metric) {
  if (['soc', 'soh'].includes(metric)) return '%'
  if (String(metric).includes('temp')) return 'degC'
  if (String(metric).includes('voltage')) return 'V'
  if (String(metric).includes('current')) return 'A'
  if (String(metric).includes('energy')) return 'kWh'
  if (String(metric).includes('power')) return 'kW'
  return null
}
