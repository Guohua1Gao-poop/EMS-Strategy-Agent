import http from 'node:http'
import { randomUUID } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { extname, join, resolve, sep } from 'node:path'
import { createRuntime } from '../createRuntime.js'
import { getEnergySettings } from '../energy/config/settings.js'

export function createApiServer(options = {}) {
  const settings = options.settings ?? getEnergySettings()
  const workspace = options.workspace ?? process.cwd()

  return http.createServer(async (req, res) => {
    try {
      if (req.method === 'OPTIONS') return sendOptions(req, res, settings)
      addCorsHeaders(req, res, settings)

      const url = new URL(req.url ?? '/', `http://${req.headers.host ?? 'localhost'}`)
      if (req.method === 'GET' && isStaticRequest(url.pathname)) {
        return serveStatic(res, workspace, url.pathname)
      }

      if (req.method === 'GET' && (url.pathname === '/health' || url.pathname === '/v1/health')) {
        const runtime = createRuntime({ workspace, provider: options.provider, persist: false, settings })
        return json(res, 200, {
          status: 'ok',
          llm_configured: Boolean(process.env.OPENAI_API_KEY || process.env.LLM_API_KEY),
          llm_provider: process.env.AGENT_PROVIDER ?? process.env.LLM_PROVIDER ?? 'mock',
          model: settings.simpleModel && settings.thinkingModel
            ? `simple:${settings.simpleModel} / thinking:${settings.thinkingModel}`
            : process.env.OPENAI_MODEL ?? process.env.AGENT_GPT_MODEL ?? process.env.LLM_MODEL ?? 'mock',
          tool_count: runtime.registry.list().length,
        })
      }

      if (req.method === 'GET' && (url.pathname === '/openapi.json' || url.pathname === '/v1/openapi.json')) {
        return serveWorkspaceFile(res, workspace, 'docs/openapi.v1.json', 'application/json; charset=utf-8')
      }

      if (req.method === 'GET' && (url.pathname === '/docs' || url.pathname === '/docs/rest-api-v1')) {
        return serveWorkspaceFile(res, workspace, 'docs/REST_API_V1.md', 'text/markdown; charset=utf-8')
      }

      if (!authorize(req, settings)) {
        return json(res, 401, { detail: 'Invalid or missing API key.' })
      }

      if (req.method === 'GET' && url.pathname === '/v1/tools') {
        const runtime = createRuntime({ workspace, provider: options.provider, persist: false, settings })
        return json(
          res,
          200,
          runtime.registry.list().map(tool => ({
            name: tool.name,
            description: tool.description,
            risk_level: tool.riskLevel ?? 'L1',
            enabled: tool.isEnabled?.() !== false,
          })),
        )
      }

      if (req.method === 'POST' && url.pathname === '/v1/chat') {
        const body = await readJson(req)
        const runtime = createRuntime({
          workspace,
          provider: options.provider,
          sessionId: body.conversation_id ?? body.conversationId ?? undefined,
          agentMode: body.agent_mode ?? body.agentMode ?? 'simple',
          settings,
        })
        const response = await runChat(runtime, body)
        return json(res, 200, response)
      }

      if (req.method === 'POST' && url.pathname === '/v1/chat/stream') {
        const body = await readJson(req)
        const runtime = createRuntime({
          workspace,
          provider: options.provider,
          sessionId: body.conversation_id ?? body.conversationId ?? undefined,
          agentMode: body.agent_mode ?? body.agentMode ?? 'simple',
          settings,
        })
        return streamChat(res, runtime, body)
      }

      if (req.method === 'POST' && url.pathname === '/v1/attachments') {
        const runtime = createRuntime({ workspace, provider: options.provider, persist: false, settings })
        const upload = await readUpload(req)
        const info = await runtime.attachmentService.saveContent(upload)
        return json(res, 200, info)
      }

      const attachmentMatch = url.pathname.match(/^\/v1\/attachments\/([^/]+)$/)
      if (attachmentMatch && req.method === 'GET') {
        const runtime = createRuntime({ workspace, provider: options.provider, persist: false, settings })
        const info = await runtime.attachmentService.getInfo(attachmentMatch[1])
        return info ? json(res, 200, info) : json(res, 404, { detail: 'Attachment not found.' })
      }
      if (attachmentMatch && req.method === 'DELETE') {
        const runtime = createRuntime({ workspace, provider: options.provider, persist: false, settings })
        const deleted = await runtime.attachmentService.delete(attachmentMatch[1])
        return deleted ? json(res, 200, { status: 'deleted' }) : json(res, 404, { detail: 'Attachment not found.' })
      }

      return json(res, 404, { detail: 'Not found.' })
    } catch (error) {
      return json(res, 500, {
        detail: publicApiErrorMessage(error),
        error_code: 'internal_error',
        request_id: randomUUID(),
      })
    }
  })
}

function isStaticRequest(pathname) {
  return (
    pathname === '/' ||
    pathname === '/index.html' ||
    pathname === '/styles.css' ||
    pathname === '/app.js' ||
    pathname === '/config.js' ||
    pathname.startsWith('/assets/')
  )
}

async function serveStatic(res, workspace, pathname) {
  const publicDir = resolve(workspace, 'public')
  const relativePath = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '')
  const filePath = resolve(publicDir, relativePath)
  if (filePath !== publicDir && !filePath.startsWith(`${publicDir}${sep}`)) {
    return json(res, 403, { detail: 'Forbidden.' })
  }

  try {
    const body = await readFile(filePath)
    res.writeHead(200, {
      'Content-Type': mimeType(filePath),
      'Cache-Control': isFrontendShellAsset(filePath) ? 'no-store' : 'public, max-age=300',
    })
    res.end(body)
  } catch {
    return json(res, 404, { detail: 'Not found.' })
  }
}

async function serveWorkspaceFile(res, workspace, relativePath, contentType) {
  const workspaceRoot = resolve(workspace)
  const filePath = resolve(workspaceRoot, relativePath)
  if (filePath !== workspaceRoot && !filePath.startsWith(`${workspaceRoot}${sep}`)) {
    return json(res, 403, { detail: 'Forbidden.' })
  }

  try {
    const body = await readFile(filePath)
    res.writeHead(200, {
      'Content-Type': contentType,
      'Cache-Control': 'no-store',
    })
    res.end(body)
  } catch {
    return json(res, 404, { detail: 'Not found.' })
  }
}

function isFrontendShellAsset(filePath) {
  return ['.html', '.css', '.js'].includes(extname(filePath).toLowerCase())
}

function mimeType(filePath) {
  switch (extname(filePath).toLowerCase()) {
    case '.html':
      return 'text/html; charset=utf-8'
    case '.css':
      return 'text/css; charset=utf-8'
    case '.js':
      return 'text/javascript; charset=utf-8'
    case '.svg':
      return 'image/svg+xml'
    case '.png':
      return 'image/png'
    case '.jpg':
    case '.jpeg':
      return 'image/jpeg'
    case '.webp':
      return 'image/webp'
    default:
      return 'application/octet-stream'
  }
}

export async function runChat(runtime, request) {
  const events = []
  let final = ''
  try {
    for await (const event of runtime.run(request)) {
      events.push(event)
      if (event.type === 'final') final = event.output
      if (event.type === 'command') final = event.output
    }
  } catch (error) {
    return buildFailureChatResponse(runtime, request, events, error)
  }

  return buildChatResponse(runtime, request, events, final)
}

export async function streamChat(res, runtime, request) {
  const events = []
  let final = ''
  res.writeHead(200, {
    'Content-Type': 'application/x-ndjson; charset=utf-8',
    'Cache-Control': 'no-cache, no-transform',
    Connection: 'keep-alive',
    'X-Accel-Buffering': 'no',
  })

  const writeEvent = event => {
    res.write(`${JSON.stringify(event)}\n`)
  }

  try {
    writeEvent({
      type: 'session',
      conversation_id: runtime.session.sessionId,
      model: runtime.provider.model ?? runtime.provider.name,
    })

    for await (const event of runtime.run(request)) {
      events.push(event)
      if (event.type === 'final') final = event.output
      if (event.type === 'command') final = event.output
      const publicEvent = toPublicStreamEvent(event, runtime)
      if (publicEvent) writeEvent(publicEvent)
      // Emit chart_data when a tool result contains chartable data
      if (event.type === 'tool_result' && event.result?.raw?.data) {
        try {
          const chart = chartFromToolResult(event.result.toolName, event.result.raw.data)
          if (chart) writeEvent({ type: 'chart_data', chart })
        } catch (_) { /* chart is optional */ }
      }
    }

    writeEvent({
      type: 'response',
      response: buildChatResponse(runtime, request, events, final),
    })
  } catch (error) {
    const response = buildFailureChatResponse(runtime, request, events, error)
    writeEvent({
      type: 'activity',
      stage: 'fallback',
      title: '服务降级',
      detail: '模型或工具通道暂时不稳定，已返回安全降级结果。',
    })
    writeEvent({
      type: 'final',
      output: response.answer,
    })
    writeEvent({
      type: 'response',
      response,
    })
  } finally {
    res.end()
  }
}

function buildChatResponse(runtime, request, events, final) {
  const agentMode = request.agent_mode ?? request.agentMode ?? 'simple'
  const answer = agentMode === 'simple' ? stripSimpleEvidenceSections(final) : final
  const toolResults = events.filter(event => event.type === 'tool_result').map(event => event.result)
  const attachmentReferences = events
    .filter(event => event.type === 'attachment_references')
    .flatMap(event => event.references ?? [])
  const toolCalls = toolResults.map(result => ({
    name: result.toolName,
    arguments: result.input ?? {},
    status: result.raw?.status ?? (result.success ? 'ok' : 'error'),
    risk_level: runtime.registry.get(result.toolName)?.riskLevel ?? result.metadata?.riskLevel ?? 'L1',
    summary: result.raw?.message ?? result.error ?? summarizeContent(result.content),
  }))
  const riskLevel = maxRisk(toolCalls.map(call => call.risk_level))
  const requiresApproval =
    ['L3', 'L4'].includes(riskLevel) ||
    toolCalls.some(call => ['blocked', 'submitted'].includes(call.status))
  const display = composeDisplay(answer, toolCalls, riskLevel, requiresApproval)
  const charts = extractCharts(events)

  return {
    conversation_id: runtime.session.sessionId,
    answer,
    agent_mode: agentMode,
    display,
    charts,
    ops_report: null,
    risk_level: riskLevel,
    requires_approval: requiresApproval,
    tool_calls: toolCalls,
    attachment_references: [...attachmentReferences, ...extractAttachmentReferences(toolResults)],
    audit_id: runtime.session.sessionId,
    model: runtime.provider.model ?? runtime.provider.name,
  }
}

function buildFailureChatResponse(runtime, request, events, error) {
  const response = buildChatResponse(runtime, request, events, safeFallbackAnswer(events))
  response.degraded = true
  response.error = {
    category: modelErrorCategory(error),
    recoverable: true,
    message: 'A safe degraded response was returned.',
  }
  response.display = {
    ...response.display,
    status: 'degraded',
    title: '服务降级',
    summary: firstReadableLine(response.answer),
    warnings: [
      ...(response.display?.warnings ?? []),
      '模型或工具通道暂时不稳定，已返回安全降级结果。',
    ],
  }
  return response
}

function safeFallbackAnswer(events) {
  const toolEvents = events.filter(event => event.type === 'tool_result').slice(-4)
  if (toolEvents.length) {
    return [
      '模型通道暂时不稳定，我先基于已经完成的数据查询给出保守结果。',
      '',
      '已完成查询摘要：',
      ...toolEvents.map(event => {
        const result = event.result
        const summary = result.raw?.message ?? result.error ?? summarizeContent(result.content)
        return `- ${result.toolName}: ${summary}`
      }),
      '',
      '没有执行任何高风险控制动作。',
    ].join('\n')
  }

  return [
    '模型通道暂时不稳定，本次没有完成可靠的模型推理。',
    '请稍后重试；展会演示时建议补充站点/site_id并使用稳定问题集。',
    '没有执行任何高风险控制动作。',
  ].join('\n')
}

function modelErrorCategory(error) {
  const status = Number(error?.status)
  return status ? `model_gateway_${status}` : 'runtime_failure'
}

function publicApiErrorMessage(error) {
  if (/invalid or missing api key/i.test(String(error?.message ?? ''))) return 'Invalid or missing API key.'
  return 'Service temporarily unavailable. Please retry shortly.'
}

function toPublicStreamEvent(event, runtime) {
  if (event.type === 'model_error') {
    return {
      type: 'activity',
      stage: 'fallback',
      title: '服务降级',
      detail: '模型通道暂时不稳定，已切换为安全降级回答。',
    }
  }
  if (event.type === 'intent') {
    return {
      type: 'activity',
      stage: 'intent',
      title: '理解问题',
      detail: event.intent?.kind ?? 'conversation',
    }
  }
  if (event.type === 'plan') {
    const steps = event.plan?.steps ?? []
    return {
      type: 'activity',
      stage: 'plan',
      title: '准备执行',
      detail: steps.length ? `${steps.length} 个步骤` : '已生成执行路径',
    }
  }
  if (event.type === 'attachment_references') {
    return {
      type: 'activity',
      stage: 'attachments',
      title: '读取附件',
      detail: `${event.references?.length ?? 0} 条相关片段`,
    }
  }
  if (event.type === 'assistant') {
    const calls = event.message?.toolCalls ?? []
    if (calls.length) {
      return {
        type: 'tool_calls',
        calls: calls.map(call => ({
          name: call.name,
          arguments: call.input ?? {},
        })),
      }
    }
    return {
      type: 'activity',
      stage: 'answer',
      title: '整理回答',
      detail: firstReadableLine(event.message?.content ?? '') || '正在生成最终答复',
    }
  }
  if (event.type === 'tool_result') {
    const result = event.result
    return {
      type: 'tool_result',
      tool: {
        name: result.toolName,
        arguments: result.input ?? {},
        status: result.raw?.status ?? (result.success ? 'ok' : 'error'),
        risk_level: runtime.registry.get(result.toolName)?.riskLevel ?? result.metadata?.riskLevel ?? 'L1',
        summary: result.raw?.message ?? result.error ?? summarizeContent(result.content),
      },
    }
  }
  if (event.type === 'replan') {
    return {
      type: 'activity',
      stage: 'replan',
      title: '调整执行',
      detail: event.replan?.reason ?? '工具返回后调整下一步',
    }
  }
  if (event.type === 'final') {
    return {
      type: 'final',
      output: event.output,
    }
  }
  if (event.type === 'command') {
    return {
      type: 'final',
      output: event.output,
    }
  }
  return null
}

// ---- Metric display names ----

const METRIC_NAMES = {
  soc: 'SOC (荷电状态)', soh: 'SOH (健康状态)',
  power: '功率', ems_power: 'EMS功率', pcs_power: 'PCS功率',
  pv_power: '光伏功率', pvcon_power: '光伏变流器功率',
  pcs_temperature: 'PCS温度', battery_voltage: '电池电压',
  battery_current: '电池电流', battery_power: '电池功率',
  charge_energy: '充电电量', discharge_energy: '放电电量',
  cell_voltage_max: '电芯最高电压', cell_voltage_min: '电芯最低电压',
  cell_temp_max: '电芯最高温度', cell_temp_min: '电芯最低温度',
  cell_temp_avg: '电芯平均温度', grid_power: '电网功率',
  grid_voltage: '电网电压', grid_current: '电网电流',
  frequency: '频率', tms_outlet_temp: '热管理出口温度',
  tms_inlet_temp: '热管理进口温度', fault_code: '故障码',
}

function metricLabel(key) {
  const k = String(key ?? '').toLowerCase()
  return METRIC_NAMES[k] ?? k.toUpperCase()
}

// ---- Chart extraction ----

function chartFromToolResult(toolName, data) {
  if (!data) return null

  switch (toolName) {
    case 'timeseries_trend_query':
      return chartFromTrend(data)
    case 'timeseries_query':
      return chartFromTimeseries(data)
    case 'entsoe_price_query':
      return chartFromEntsoe(data)
    case 'forecast_query':
      return chartFromForecast(data)
    case 'open_meteo_query':
      return chartFromOpenMeteo(data)
    case 'business_db_query':
      return chartFromBusinessDb(data)
    default:
      return null
  }
}

function chartFromTrend(data) {
  const points = data.points
  if (!points?.length || points.length < 2) return null

  // Validate at least 2 points have real numeric values
  const valid = points.filter(p => p != null && typeof p.value === 'number' && Number.isFinite(p.value) && p.timestamp)
  if (valid.length < 2) return null

  const metric = data.metric ?? 'metric'
  const site = data.site_id ?? ''
  const unit = data.unit ?? ''
  const label = metricLabel(metric)
  const summary = data.summary

  const seriesData = valid.map(p => [p.timestamp, Number(p.value)])

  return {
    type: 'line',
    title: `${label} 趋势`,
    subtitle: site ? `${site} · ${valid.length} 个数据点` : `${valid.length} 个数据点`,
    unit,
    metric: label,
    site,
    xAxisType: 'time',
    series: [{
      name: label,
      type: 'line',
      data: seriesData,
      areaStyle: { opacity: 0.12 },
      showSymbol: valid.length <= 60,
      symbolSize: 5,
      smooth: valid.length <= 288,
      lineStyle: { width: 2 },
    }],
    summary: summary ? {
      min: summary.min, max: summary.max, avg: summary.avg, delta: summary.delta,
    } : computeSummary(valid.map(p => p.value)),
    height: 300,
  }
}

function chartFromTimeseries(data) {
  const points = data.points
  if (!points?.length || points.length < 2) return null

  const columns = data.columns ?? []
  const valueCols = columns.filter(c => c !== 'ts')
  if (!valueCols.length) return null

  const site = data.site_id ?? ''
  const metric = data.metric ?? valueCols[0]

  const series = valueCols.map(col => {
    const validData = points
      .filter(p => p != null && p.timestamp && typeof p.values?.[col] === 'number' && Number.isFinite(p.values[col]))
      .map(p => [p.timestamp, Number(p.values[col])])
    return {
      name: metricLabel(col),
      type: 'line',
      data: validData,
      showSymbol: points.length <= 60,
      symbolSize: 5,
      smooth: points.length <= 288,
    }
  }).filter(s => s.data.length >= 2)

  if (!series.length) return null

  return {
    type: valueCols.length > 1 ? 'multi-line' : 'line',
    title: valueCols.length > 1 ? `多指标查询` : `${metricLabel(metric)} 查询`,
    subtitle: site ? `${site} · ${points.length} 个数据点` : `${points.length} 个数据点`,
    unit: series[0]?.name ?? '',
    metric: metricLabel(metric),
    site,
    xAxisType: 'time',
    series,
    summary: null,
    height: 300,
  }
}

function chartFromEntsoe(data) {
  const points = data.points
  if (!points?.length) return null

  const unit = data.unit ?? 'EUR/MWh'
  const area = data.area?.code ?? data.area?.name ?? ''
  const stats = data.stats

  const seriesData = points.map(p => ({
    value: [p.start, p.value],
    itemStyle: p.value < 0 ? { color: '#ef4444' } : undefined,
  }))

  return {
    type: 'bar',
    title: `电价查询`,
    subtitle: area ? `${area} · ${unit} · ${points.length} 个时段` : `${unit} · ${points.length} 个时段`,
    xAxisType: 'time',
    series: [{
      name: `价格 (${unit})`,
      type: 'bar',
      data: seriesData,
      unit,
    }],
    summary: stats ? {
      avg: stats.average,
      min: stats.min,
      max: stats.max,
    } : null,
    height: 280,
  }
}

function chartFromForecast(data) {
  const points = data.points
  if (!points?.length) return null

  const forecastType = data.forecast_type ?? 'forecast'
  const unit = data.unit ?? ''
  const site = data.site_id ?? ''

  const seriesData = points.map(p => {
    const ts = p.timestamp ?? p.time ?? p.start ?? ''
    const val = p.value ?? p.prediction ?? p.forecast ?? null
    return [ts, val]
  }).filter(d => d[0] && d[1] != null)

  if (seriesData.length < 2) return null

  return {
    type: 'line',
    title: `${forecastType} 预测`,
    subtitle: site ? `${site} · ${seriesData.length} 个预测点` : `${seriesData.length} 个预测点`,
    xAxisType: 'time',
    series: [{
      name: `预测值${unit ? ` (${unit})` : ''}`,
      type: 'line',
      data: seriesData,
      unit,
      lineStyle: { type: 'dashed', width: 2 },
      showSymbol: false,
    }],
    summary: null,
    height: 280,
  }
}

function chartFromOpenMeteo(data) {
  const result = data.result
  if (!result?.hourly) return null

  const hourly = result.hourly
  const times = hourly.time
  if (!times?.length) return null

  const unitMap = result.hourly_units ?? {}
  // Pick numeric series (skip 'time')
  const numericKeys = Object.keys(hourly).filter(k => k !== 'time' && Array.isArray(hourly[k]) && typeof hourly[k][0] === 'number')

  // Limit to top 4 most relevant metrics
  const priorityKeys = ['temperature_2m', 'shortwave_radiation', 'relative_humidity_2m', 'wind_speed_10m',
    'precipitation', 'cloud_cover', 'apparent_temperature', 'pressure_msl']
  const picked = []
  for (const pk of priorityKeys) {
    if (numericKeys.includes(pk) && picked.length < 4) picked.push(pk)
  }
  // Fill remaining
  for (const k of numericKeys) {
    if (!picked.includes(k) && picked.length < 4) picked.push(k)
  }

  if (!picked.length) return null

  const series = picked.map(key => ({
    name: key.replace(/_/g, ' '),
    type: 'line',
    data: times.map((t, i) => [t, hourly[key][i]]),
    unit: unitMap[key] ?? '',
    showSymbol: false,
    smooth: true,
  }))

  return {
    type: 'multi-line',
    title: '天气数据',
    subtitle: `${times.length} 个时段 · ${data.location?.name ?? ''}`,
    xAxisType: 'time',
    series,
    summary: null,
    height: 300,
  }
}

function chartFromBusinessDb(data) {
  const columns = data.columns ?? []
  const rows = data.rows ?? []
  if (!rows.length || columns.length < 2) return null

  // Find the first string column for labels and first numeric column for values
  const strIdx = columns.findIndex((_, i) => rows.every(r => typeof r[i] !== 'number'))
  const numIdx = columns.findIndex((_, i) => rows.every(r => typeof r[i] === 'number' || r[i] == null))

  if (strIdx < 0 || numIdx < 0) return null

  const categories = rows.map(r => String(r[strIdx] ?? '').slice(0, 30))
  const values = rows.map(r => Number(r[numIdx]) || 0)

  return {
    type: 'bar',
    title: data.query_name ? `${data.query_name} 结果` : '数据查询',
    subtitle: `${rows.length} 条记录`,
    xAxisType: 'category',
    xAxisData: categories,
    series: [{
      name: columns[numIdx],
      type: 'bar',
      data: values,
      unit: '',
    }],
    summary: null,
    height: rows.length > 20 ? 400 : 280,
  }
}

function computeSummary(values) {
  if (!values?.length) return null
  const nums = values.filter(v => typeof v === 'number' && Number.isFinite(v))
  if (nums.length < 2) return null
  let min = nums[0], max = nums[0], sum = 0
  for (const v of nums) {
    if (v < min) min = v
    if (v > max) max = v
    sum += v
  }
  return {
    min: Math.round(min * 1000) / 1000,
    max: Math.round(max * 1000) / 1000,
    avg: Math.round(sum / nums.length * 1000) / 1000,
    delta: Math.round((nums[nums.length - 1] - nums[0]) * 1000) / 1000,
  }
}

function extractCharts(events) {
  const charts = []
  for (const event of events) {
    if (event.type !== 'tool_result') continue
    const result = event.result
    const raw = result?.raw
    if (!raw?.data) continue

    try {
      const chart = chartFromToolResult(result.toolName, raw.data)
      if (chart) charts.push(chart)
    } catch (_) {
      // Silently skip bad data — chart is optional
    }
  }
  return charts
}

// ---- Display composition ----

function composeDisplay(answer, toolCalls, riskLevel, requiresApproval) {
  const primary = toolCalls.at(-1)
  const status = primary?.status ?? 'answered'
  const warnings = []
  if (riskLevel === 'L4') warnings.push('这是高风险控制意图，系统不会自动执行真实控制命令。')
  if (primary && ['blocked', 'invalid_argument', 'error'].includes(status)) warnings.push(primary.summary)
  if (status === 'not_configured') warnings.push('相关外部服务尚未配置，当前不是实际业务执行结果。')
  return {
    status,
    title: primary ? `已处理（${primary.name}）` : '已生成回答',
    summary: firstReadableLine(answer) || primary?.summary || '请求已处理。',
    key_points: [
      `风险等级：${riskLevel}`,
      `是否需要审批：${requiresApproval ? '是' : '否'}`,
      `工具调用次数：${toolCalls.length}`,
      ...(primary ? [`关键工具：${primary.name}`] : []),
    ],
    evidence: toolCalls.slice(0, 5).map(call => `${call.name}: ${call.status} - ${call.summary}`),
    warnings,
    next_actions: status === 'blocked' ? ['确认是否需要真实执行或提交审批。'] : [],
    detail: answer,
  }
}

function stripSimpleEvidenceSections(answer) {
  const lines = String(answer ?? '').split(/\r?\n/)
  const kept = []
  let skipping = false

  for (const line of lines) {
    const trimmed = line.trim()
    const isEvidenceHeading =
      /^#{0,3}\s*(证据|依据|工具证据|数据证据|查询证据|Evidence)\s*[:：]?\s*$/i.test(trimmed) ||
      /^(证据|依据|工具证据|数据证据|查询证据|Evidence)\s*[:：]\s*$/i.test(trimmed)
    const isSectionHeading =
      /^#{1,3}\s*\S+/.test(trimmed) ||
      /^(结论|总结|建议|下一步|补充|注意|异常判断|处理建议|Conclusion|Summary|Next steps|Recommendation)\s*[:：]?\s*$/i.test(trimmed)

    if (isEvidenceHeading) {
      skipping = true
      continue
    }
    if (skipping && isSectionHeading) {
      skipping = false
    }
    if (!skipping) kept.push(line)
  }

  return kept.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}

function extractAttachmentReferences(toolResults) {
  return toolResults.flatMap(result => result.raw?.data?.references ?? [])
}

function maxRisk(levels) {
  const order = { L1: 1, L2: 2, L3: 3, L4: 4 }
  return levels.reduce((max, level) => (order[level] > order[max] ? level : max), 'L1')
}

function summarizeContent(content) {
  return String(content ?? '').replace(/\s+/g, ' ').slice(0, 160)
}

function firstReadableLine(text) {
  return String(text ?? '')
    .split(/\r?\n/)
    .map(line => line.trim().replace(/^#+\s*/, '').replace(/^\*\s*/, ''))
    .find(Boolean) ?? ''
}

function authorize(req, settings) {
  if (!settings.publicApiKey) return true
  const bearer = String(req.headers.authorization ?? '').match(/^Bearer\s+(.+)$/i)?.[1]
  return req.headers['x-api-key'] === settings.publicApiKey || bearer === settings.publicApiKey
}

function addCorsHeaders(req, res, settings) {
  const origins = String(settings.corsAllowedOrigins ?? '').split(',').map(item => item.trim()).filter(Boolean)
  const origin = req.headers.origin
  if (origins.includes('*')) res.setHeader('Access-Control-Allow-Origin', '*')
  else if (origin && origins.includes(origin)) res.setHeader('Access-Control-Allow-Origin', origin)
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, X-API-Key, Authorization')
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
}

function sendOptions(req, res, settings) {
  addCorsHeaders(req, res, settings)
  res.writeHead(204)
  res.end()
}

function json(res, status, body) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' })
  res.end(JSON.stringify(body))
}

async function readJson(req) {
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  const text = Buffer.concat(chunks).toString('utf8')
  return text ? JSON.parse(text) : {}
}

async function readUpload(req) {
  const contentType = req.headers['content-type'] ?? ''
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  const body = Buffer.concat(chunks)
  if (contentType.startsWith('application/json')) {
    const jsonBody = JSON.parse(body.toString('utf8') || '{}')
    return {
      filename: jsonBody.filename ?? 'attachment.txt',
      contentType: jsonBody.content_type ?? 'text/plain',
      content: Buffer.from(jsonBody.content_base64 ?? jsonBody.content ?? '', jsonBody.content_base64 ? 'base64' : 'utf8'),
    }
  }

  const parsed = parseMultipart(body, contentType)
  return parsed ?? {
    filename: req.headers['x-filename'] ?? 'attachment.txt',
    contentType,
    content: body,
  }
}

function parseMultipart(body, contentType) {
  const boundaryMatch = contentType.match(/boundary=(?:"([^"]+)"|([^;]+))/)
  if (!boundaryMatch) return null
  const boundary = Buffer.from(`--${boundaryMatch[1] ?? boundaryMatch[2]}`)
  const start = body.indexOf(boundary)
  if (start < 0) return null
  const headerStart = start + boundary.length + 2
  const headerEnd = body.indexOf(Buffer.from('\r\n\r\n'), headerStart)
  if (headerEnd < 0) return null
  const headers = body.slice(headerStart, headerEnd).toString('utf8')
  const filename = headers.match(/filename="([^"]+)"/)?.[1] ?? 'attachment'
  const fileContentType = headers.match(/Content-Type:\s*([^\r\n]+)/i)?.[1] ?? ''
  const contentStart = headerEnd + 4
  const nextBoundary = body.indexOf(Buffer.from(`\r\n--${boundaryMatch[1] ?? boundaryMatch[2]}`), contentStart)
  const content = nextBoundary >= 0 ? body.slice(contentStart, nextBoundary) : body.slice(contentStart)
  return { filename, contentType: fileContentType, content }
}
