const TOPIC_PATTERNS = [
  ['PCS', /\bpcs\b|PCS|变流器|逆变器/i],
  ['BMS', /\bbms\b|BMS|电池管理/i],
  ['SOC', /\bsoc\b|SOC|荷电/i],
  ['alarm', /告警|报警|故障|fault|alarm/i],
  ['temperature', /温度|temperature|temp/i],
  ['power', /功率|power|充放电/i],
]

// MPC-specific state fields to track across turns
const MPC_STATE_FIELDS = [
  'current_scenario',
  'current_mode',
  'current_reserve_pct',
  'current_discharge_pct',
  'current_grid_connected',
  'current_soc_bucket',
  'current_site_id',
]

export class SessionStateExtractor {
  extract(session) {
    const messages = Array.isArray(session?.messages) ? session.messages : []
    const state = {
      current_site_id: null,
      current_site_name: null,
      current_topic: null,
      last_findings: [],
      pending_checks: [],
      // MPC state
      current_scenario: null,
      current_mode: null,
      current_reserve_pct: null,
      current_discharge_pct: null,
      current_grid_connected: null,
      current_soc_bucket: null,
    }

    for (const message of messages) {
      mergeState(state, extractFromMessage(message))
    }

    return state
  }

  updateFromToolResult(session, result, summary) {
    const current = session.state && typeof session.state === 'object' ? session.state : {}
    const next = {
      current_site_id: current.current_site_id ?? null,
      current_site_name: current.current_site_name ?? null,
      current_topic: current.current_topic ?? null,
      last_findings: Array.isArray(current.last_findings) ? [...current.last_findings] : [],
      pending_checks: Array.isArray(current.pending_checks) ? [...current.pending_checks] : [],
      current_scenario: current.current_scenario ?? null,
      current_mode: current.current_mode ?? null,
      current_reserve_pct: current.current_reserve_pct ?? null,
      current_discharge_pct: current.current_discharge_pct ?? null,
      current_grid_connected: current.current_grid_connected ?? null,
      current_soc_bucket: current.current_soc_bucket ?? null,
    }
    mergeState(next, extractFromToolResult(result, summary))
    session.setState?.(next)
    return next
  }

  /** Build a compact state line for injecting into the system prompt. */
  buildStateLine(state) {
    const parts = []
    if (state?.current_scenario) parts.push(`scenario=${state.current_scenario}`)
    if (state?.current_mode) parts.push(`mode=${state.current_mode}`)
    if (state?.current_reserve_pct != null) parts.push(`reserve=${state.current_reserve_pct}%`)
    if (state?.current_discharge_pct != null) parts.push(`discharge=${state.current_discharge_pct}%`)
    if (state?.current_grid_connected != null) parts.push(`grid=${state.current_grid_connected ? 'connected' : 'disconnected'}`)
    if (state?.current_site_id) parts.push(`site=${state.current_site_id}`)
    return parts.length ? `[Current State] ${parts.join(' | ')}` : ''
  }
}

export function extractSessionState(messages) {
  const extractor = new SessionStateExtractor()
  return extractor.extract({ messages })
}

function extractFromMessage(message) {
  const state = {}
  const text = String(message?.content ?? '')
  mergeSiteFromText(state, text)
  mergeTopicFromText(state, text)

  if (message?.role === 'tool') {
    mergeState(state, extractFromRaw(message.metadata?.raw))
  }

  if (message?.role === 'assistant' && text) {
    state.last_findings = splitFindings(text).slice(-4)
  }

  return state
}

function extractFromToolResult(result, summary) {
  const state = {}
  mergeSiteFromText(state, JSON.stringify(result?.input ?? {}))
  mergeSiteFromText(state, String(summary ?? ''))
  mergeTopicFromText(state, JSON.stringify(result?.input ?? {}))
  mergeState(state, extractFromRaw(result?.raw))
  if (summary) state.last_findings = splitFindings(summary).slice(-4)
  return state
}

function extractFromRaw(raw) {
  const state = {}
  const data = raw?.data
  if (!data || typeof data !== 'object') return state

  if (typeof data.site_id === 'string') state.current_site_id = data.site_id
  if (typeof data.site_name === 'string') state.current_site_name = data.site_name

  const rows = Array.isArray(data.rows) ? data.rows : []
  const siteRows = rows.filter(row => row && typeof row === 'object')
  for (const row of siteRows) {
    const siteId = row.site_id ?? row.siteId ?? row.id
    const siteName = row.site_name ?? row.siteName ?? row.name
    if (typeof siteId === 'string') state.current_site_id = siteId
    if (typeof siteName === 'string') state.current_site_name = siteName
  }

  const metric = data.metric
  if (typeof metric === 'string') mergeTopicFromText(state, metric)
  return state
}

function mergeSiteFromText(state, text) {
  const siteId = String(text).match(/\bHFHYZHEMSV[0-9A-Z]*\b/i)?.[0]
  if (siteId) state.current_site_id = siteId
  if (/XinJiang\s*-\s*Battery\s*\+\s*PV/i.test(text)) {
    state.current_site_name = 'XinJiang - Battery + PV'
    state.current_site_id ??= 'HFHYZHEMSV3'
  }
  if (/Hefei\s*-\s*Battery\s*\+\s*PV/i.test(text)) {
    state.current_site_name = 'Hefei - Battery + PV'
  }
}

function mergeTopicFromText(state, text) {
  for (const [topic, pattern] of TOPIC_PATTERNS) {
    if (pattern.test(String(text))) {
      state.current_topic = topic
      return
    }
  }
}

function mergeState(target, source) {
  if (!source || typeof source !== 'object') return target
  for (const key of ['current_site_id', 'current_site_name', 'current_topic']) {
    if (source[key]) target[key] = source[key]
  }
  if (Array.isArray(source.last_findings) && source.last_findings.length) {
    target.last_findings = unique([...target.last_findings ?? [], ...source.last_findings]).slice(-8)
  }
  if (Array.isArray(source.pending_checks) && source.pending_checks.length) {
    target.pending_checks = unique([...target.pending_checks ?? [], ...source.pending_checks]).slice(-8)
  }
  return target
}

function splitFindings(text) {
  return String(text)
    .split(/\r?\n|。|；|;/)
    .map(line => line.replace(/^[-*\d.\s]+/, '').trim())
    .filter(line => line.length >= 4)
    .slice(0, 12)
}

function unique(items) {
  return [...new Set(items.filter(Boolean))]
}

