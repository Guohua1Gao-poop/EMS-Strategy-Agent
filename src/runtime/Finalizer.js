export class Finalizer {
  finalize({ assistantMessage, session, terminalReason }) {
    const content = assistantMessage?.content?.trim()
    if (content) return content

    const lastTool = [...session.messages].reverse().find(message => message.role === 'tool')
    if (lastTool) {
      return lastTool.success
        ? summarizeSuccessfulTool(lastTool)
        : `任务停止。最后一个工具 ${lastTool.toolName} 失败：${lastTool.error ?? lastTool.content}`
    }

    return `任务结束：${terminalReason ?? 'completed'}`
  }
}

function summarizeSuccessfulTool(tool) {
  const raw = tool.metadata?.raw
  const data = raw?.data
  if (tool.toolName === 'planMode') {
    return '已进入计划模式，但还没有完成业务查询。请直接继续执行查询，或重新提问具体指标。'
  }
  if (tool.toolName === 'timeseries_query') return summarizeTimeseriesQuery(data)
  if (tool.toolName === 'timeseries_trend_query') return summarizeTimeseriesTrend(data)
  if (tool.toolName === 'business_db_query') {
    return `完成。${tool.toolName} 查询成功，返回 ${data?.row_count ?? data?.rows?.length ?? 0} 条记录。`
  }

  const message = raw?.message ? `：${raw.message}` : ''
  return `完成。${tool.toolName} 已成功返回${message}。`
}

function summarizeTimeseriesQuery(data) {
  const metric = data?.metric ?? 'metric'
  const siteId = data?.site_id ?? 'site'
  const rows = data?.rows ?? []
  if (!rows.length) {
    return `完成。未查询到 ${siteId} 的 ${formatMetric(metric)} 数据。`
  }

  const columns = data?.columns ?? []
  const valueIndex = columns.findIndex(column => column !== 'ts')
  const row = rows[0]
  const timestamp = row[0]
  const value = valueIndex >= 0 ? row[valueIndex] : row.at(-1)
  const prefix = data?.query_mode === 'latest' ? '当前' : '查询结果中最新'
  return `${prefix} ${siteId} 的 ${formatMetric(metric)} 为 ${formatNumber(value)}${unitFor(metric)}，数据时间：${timestamp}。`
}

function summarizeTimeseriesTrend(data) {
  const metric = data?.metric ?? 'metric'
  const siteId = data?.site_id ?? 'site'
  const summary = data?.summary ?? {}
  const rowCount = data?.row_count ?? 0
  if (!rowCount) {
    return `完成。${siteId} 在该时间范围内没有查询到 ${formatMetric(metric)} 趋势数据。`
  }

  return [
    `完成。${siteId} 的 ${formatMetric(metric)} 趋势查询返回 ${rowCount} 个点。`,
    `首值 ${formatNumber(summary.first)}${unitFor(metric)}，末值 ${formatNumber(summary.last)}${unitFor(metric)}，`,
    `最小值 ${formatNumber(summary.min)}${unitFor(metric)}，最大值 ${formatNumber(summary.max)}${unitFor(metric)}。`,
  ].join('')
}

function formatMetric(metric) {
  return String(metric ?? '').toUpperCase()
}

function formatNumber(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return String(value ?? '-')
  if (Number.isInteger(number)) return String(number)
  return String(Math.round(number * 1000) / 1000)
}

function unitFor(metric) {
  const text = String(metric ?? '')
  if (['soc', 'soh'].includes(text)) return '%'
  if (text.includes('temp')) return 'degC'
  if (text.includes('voltage')) return 'V'
  if (text.includes('current')) return 'A'
  if (text.includes('energy')) return 'kWh'
  if (text.includes('power')) return 'kW'
  return ''
}
