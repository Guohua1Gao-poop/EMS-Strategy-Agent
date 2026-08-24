import { callPythonToolkit, invalidArgument, toolkitSource } from './shared.js'
import { normalizeToolTimeRange } from '../../time/requestTimeRange.js'

const BUSINESS_QUERY_NAMES = [
  'site_profile',
  'asset_registry',
  'asset_tree',
  'alarm_events',
  'alarm_dictionary',
  'work_orders',
  'site_configuration',
  'optimization_config',
  'user_permission',
  'revenue',
  'dispatch_plan',
]

const UNSUPPORTED_QUERIES = {
  revenue: '当前 DataQueryToolkit 指标目录中未发现收益表或收益指标，接口先预留。',
  dispatch_plan: '当前 DataQueryToolkit 指标目录中未发现调度计划表或调度计划指标，接口先预留。',
}

export class BusinessDbProvider {
  constructor(settings) {
    this.settings = settings
  }

  async query({ query_name: queryName, parameters = {} }, context = null) {
    const name = String(queryName ?? '').trim()
    if (!name) return invalidArgument('query_name is required.')
    if (!BUSINESS_QUERY_NAMES.includes(name)) {
      return invalidArgument(`Unsupported query_name: ${name}`)
    }
    if (UNSUPPORTED_QUERIES[name]) {
      return {
        status: 'not_supported',
        message: UNSUPPORTED_QUERIES[name],
        data: null,
        source: toolkitSource(this.settings, null, null),
      }
    }

    let request
    try {
      request = buildToolkitRequest(name, parameters ?? {}, this.settings, context)
    } catch (error) {
      return invalidArgument(error.message)
    }

    const response = await callPythonToolkit({
      settings: this.settings,
      toolName: request.tool,
      args: request.args,
      requestIdPrefix: 'business-db',
    })
    if (response.status !== 'ok') {
      response.data ??= {
        query_name: name,
        toolkit_tool: request.tool,
        toolkit_args: request.args,
      }
      return response
    }

    const payload = response.data ?? {}
    const data = {
      query_name: name,
      columns: payload.columns,
      rows: payload.rows,
      row_count: payload.row_count,
      raw: payload,
    }
    if (name === 'alarm_events') {
      const semanticParameters = request.normalizedParameters ?? parameters ?? {}
      const timeWarnings = semanticParameters._timeWarnings ?? []
      const semantics = alarmEventsSemantics(semanticParameters, payload)
      data.semantics = semantics
      const warnings = [...semantics.warnings, ...timeWarnings]
      if (warnings.length) {
        data.warnings = warnings
        response.warnings = warnings
      }
      if (semanticParameters._timeCorrection) data.time_correction = semanticParameters._timeCorrection
    }

    return {
      ...response,
      message: 'business database query succeeded',
      data,
      source: toolkitSource(
        this.settings,
        request.tool,
        request.args.metric,
        payload.database,
        payload.table,
      ),
    }
  }
}

export { BUSINESS_QUERY_NAMES }

function buildToolkitRequest(queryName, parameters, settings = {}, context = null) {
  if (queryName === 'site_profile') {
    return getDataRequest({
      metric: 'station_info',
      parameters,
      entityParamNames: ['site_id', 'station_id', 'site_code'],
    })
  }
  if (queryName === 'asset_registry') {
    return getDataRequest({
      metric: 'device_info',
      parameters,
      entityParamNames: ['asset_id', 'device_id'],
      fieldMap: {
        site_id: 'site_code',
        site_code: 'site_code',
        asset_type: 'type',
        device_type: 'type',
        type: 'type',
        active: 'active',
      },
    })
  }
  if (queryName === 'asset_tree') {
    return getDataRequest({
      metric: 'device_tree',
      parameters,
      entityParamNames: ['asset_id', 'device_id'],
      fieldMap: {
        site_id: 'site_code',
        site_code: 'site_code',
        parent_device_id: 'parent_device_id',
      },
    })
  }
  if (queryName === 'alarm_events') return alarmEventsRequest(parameters, settings, context)
  if (queryName === 'alarm_dictionary') {
    return getDataRequest({
      metric: 'alarm_dict',
      parameters,
      entityParamNames: ['type_code', 'alarm_code'],
      fieldMap: {
        device_type: 'device_type',
        category: 'category',
        enabled: 'enabled',
      },
    })
  }
  if (queryName === 'work_orders') {
    return getDataRequest({
      metric: 'work_order',
      parameters,
      entityParamNames: ['order_no', 'work_order_id'],
      fieldMap: {
        site_id: 'site_id',
        site_code: 'site_id',
        asset_id: 'device_id',
        device_id: 'device_id',
        status: 'status',
        priority: 'priority',
        assign_user_name: 'assign_user_name',
      },
    })
  }
  if (queryName === 'site_configuration') {
    return getDataRequest({
      metric: 'site_configuration',
      parameters,
      entityParamNames: ['site_id', 'site_code'],
    })
  }
  if (queryName === 'optimization_config') {
    return getDataRequest({
      metric: 'optimization_config',
      parameters,
      entityParamNames: ['site_id', 'site_code'],
    })
  }
  if (queryName === 'user_permission') {
    return getDataRequest({
      metric: 'system_user',
      parameters,
      entityParamNames: ['user_name', 'username'],
      fieldMap: {
        user_id: 'user_id',
        status: 'status',
        email: 'email',
        phonenumber: 'phonenumber',
      },
    })
  }
  throw new Error(`Unsupported query_name: ${queryName}`)
}

function alarmEventsRequest(parameters, settings = {}, context = null) {
  const filters = customFilters(parameters)
  const normalizedParameters = normalizeAlarmTimeParameters(parameters, settings, context)
  appendAlarmTimeFilters(filters, normalizedParameters)
  const request = getDataRequest({
    metric: 'alarm_snapshot',
    parameters: { ...normalizedParameters, filters },
    entityParamNames: ['asset_id', 'device_id'],
    fieldMap: {
      site_id: 'station_id',
      station_id: 'station_id',
      alarm_code: 'alarm_code',
      alarm_level: 'alarm_level',
      severity: 'alarm_level',
      alarm_type: 'alarm_type',
      process_status: 'process_status',
      status: 'process_status',
    },
  })
  request.normalizedParameters = normalizedParameters
  return request
}

function getDataRequest({ metric, parameters, entityParamNames = [], fieldMap = {} }) {
  const args = {
    metric,
    query_mode: parameters.query_mode ?? 'list',
    limit: limit(parameters),
  }
  if (parameters.fields) {
    if (!Array.isArray(parameters.fields)) throw new Error('fields must be a list.')
    args.fields = parameters.fields
  }

  const filters = customFilters(parameters)
  for (const [paramName, fieldName] of Object.entries(fieldMap)) {
    if (parameters[paramName] !== undefined && parameters[paramName] !== null) {
      filters.push({ field: fieldName, op: '=', value: parameters[paramName] })
    }
  }

  for (const paramName of entityParamNames) {
    if (parameters[paramName] !== undefined && parameters[paramName] !== null) {
      args.entity_id = parameters[paramName]
      break
    }
  }
  if (filters.length) args.filters = filters
  return { tool: 'get_data', args }
}

function customFilters(parameters) {
  const rawFilters = parameters.filters ?? []
  if (rawFilters === null) return []
  if (!Array.isArray(rawFilters)) throw new Error('filters must be a list.')
  return rawFilters.map(item => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) {
      throw new Error('each filter must be an object.')
    }
    if (!('field' in item) || !('op' in item) || !('value' in item)) {
      throw new Error('each filter must contain field, op, value.')
    }
    const field = String(item.field)
    const op = String(item.op).toUpperCase()
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(field)) throw new Error(`unsafe filter field: ${field}`)
    if (!['=', '!=', '>', '>=', '<', '<=', 'IN', 'BETWEEN'].includes(op)) {
      throw new Error(`unsupported filter op: ${op}`)
    }
    return { field, op, value: item.value }
  })
}

function normalizeAlarmTimeParameters(parameters, settings = {}, context = null) {
  const rawStart = parameters.start ?? parameters.start_time ?? parameters.from_time ?? parameters.from
  const rawEnd = parameters.end ?? parameters.end_time ?? parameters.to_time ?? parameters.to
  const range = normalizeToolTimeRange({
    start: rawStart,
    end: rawEnd,
    timezone: settings.defaultTimezone,
    context,
  })
  return {
    ...parameters,
    start: range.start ?? rawStart,
    end: range.end ?? rawEnd,
    _timeWarnings: range.warnings ?? [],
    _timeCorrection: range.correction ?? null,
  }
}

function appendAlarmTimeFilters(filters, parameters) {
  const start = parameters.start
  const end = parameters.end
  if ((start === undefined || start === '') && (end === undefined || end === '')) return
  if (start === undefined || start === '' || end === undefined || end === '') {
    throw new Error('alarm_events start and end must be provided together.')
  }
  const startMs = parseEpochMs(start, 'start')
  const endMs = parseEpochMs(end, 'end')
  if (startMs > endMs) throw new Error('alarm_events start must be before end.')
  filters.push({ field: 'latest_report_ms', op: '>=', value: startMs })
  filters.push({ field: 'first_report_ms', op: '<=', value: endMs })
}

function parseEpochMs(value, fieldName) {
  if (typeof value === 'boolean') {
    throw new Error(`alarm_events ${fieldName} must be an ISO-8601 datetime string or epoch milliseconds.`)
  }
  if (Number.isInteger(value)) return value
  if (typeof value === 'number') return Math.trunc(value)
  const text = String(value ?? '').trim()
  if (!text) throw new Error(`alarm_events ${fieldName} is required.`)
  if (/^\d+$/.test(text)) return Number.parseInt(text, 10)
  const parsed = Date.parse(text)
  if (!Number.isFinite(parsed)) throw new Error(`alarm_events ${fieldName} must be ISO-8601 datetime.`)
  if (!/(Z|[+-]\d\d:\d\d)$/.test(text)) {
    throw new Error(`alarm_events ${fieldName} must include timezone.`)
  }
  return parsed
}

function alarmEventsSemantics(parameters, payload) {
  const hasTimeRange = parameters.start !== undefined || parameters.end !== undefined
  const warnings = []
  if (hasTimeRange) {
    warnings.push(
      'alarm_events 当前由 alarm_snapshot（告警快照）提供；过去时间范围的 0 条结果只能说明当前快照中没有与该时间窗重叠的记录，不能证明该时间窗没有发生过历史告警。',
    )
  }
  return {
    requested_query: 'alarm_events',
    backing_metric: 'alarm_snapshot',
    backing_table: payload.table ?? 'ems_fault_alarm_snapshot',
    snapshot_only: true,
    time_filter_semantics: hasTimeRange ? 'current_snapshot_overlap' : 'current_snapshot',
    warnings,
  }
}

function limit(parameters) {
  const value = Number.parseInt(parameters.limit ?? 50, 10)
  if (!Number.isFinite(value) || value < 1) throw new Error('limit must be >= 1.')
  return Math.min(value, 200)
}
