const MINUTE_MS = 60 * 1000
const HOUR_MS = 60 * MINUTE_MS
const DAY_MS = 24 * HOUR_MS

export const TREND_SAMPLING_WARNING =
  '\u5df2\u6839\u636e\u67e5\u8be2\u65f6\u95f4\u8de8\u5ea6\u81ea\u52a8\u5e94\u7528\u8d8b\u52bf\u91c7\u6837\u7b56\u7565\u3002'

export const TREND_SAMPLING_POLICIES = [
  {
    name: 'within_1_day',
    maxSpanMs: DAY_MS,
    granularity: '5m',
    interval: '5m',
    intervalMs: 5 * MINUTE_MS,
    maxPoints: 288,
  },
  {
    name: 'within_1_week',
    maxSpanMs: 7 * DAY_MS,
    granularity: '15m',
    interval: '15m',
    intervalMs: 15 * MINUTE_MS,
    maxPoints: 672,
  },
  {
    name: 'within_1_month',
    maxSpanMs: 31 * DAY_MS,
    granularity: '1h',
    interval: '1h',
    intervalMs: HOUR_MS,
    maxPoints: 744,
  },
  {
    name: 'long_term',
    maxSpanMs: Number.POSITIVE_INFINITY,
    granularity: '1d',
    interval: '1d',
    intervalMs: DAY_MS,
    maxPoints: 1000,
  },
]

const GRANULARITY_SECONDS = {
  '1m': 60,
  '5m': 5 * 60,
  '15m': 15 * 60,
  '30m': 30 * 60,
  '1h': 60 * 60,
  '6h': 6 * 60 * 60,
  '12h': 12 * 60 * 60,
  '1d': 24 * 60 * 60,
}

export function resolveTrendSamplingPolicy({ start, end, filters = {} } = {}) {
  const spanMs = parseTimeSpanMs(start, end)
  const requestedGranularity = normalizeGranularity(filters.granularity)
  const requestedMaxPoints = positiveInteger(filters.max_points ?? filters.limit)
  const aggregate = normalizeAggregate(filters.aggregate) ?? 'avg'

  if (!Number.isFinite(spanMs) || spanMs <= 0) {
    const granularity = requestedGranularity && requestedGranularity !== 'auto'
      ? requestedGranularity
      : 'auto'
    return {
      name: 'unknown',
      spanMs: null,
      spanDays: null,
      granularity,
      interval: intervalForGranularity(granularity),
      intervalMs: null,
      aggregate,
      maxPoints: Math.min(requestedMaxPoints ?? 96, 1000),
      requestedGranularity,
      autoApplied: false,
      changed: false,
      warnings: [],
    }
  }

  const base = TREND_SAMPLING_POLICIES.find(policy => spanMs <= policy.maxSpanMs)
    ?? TREND_SAMPLING_POLICIES.at(-1)
  const requestedSeconds = requestedGranularitySeconds(requestedGranularity)
  const baseSeconds = Math.round(base.intervalMs / 1000)
  const useRequested =
    requestedSeconds !== null &&
    requestedSeconds >= baseSeconds

  const intervalSeconds = useRequested ? requestedSeconds : baseSeconds
  const granularity = useRequested ? requestedGranularity : base.granularity
  const interval = intervalForGranularity(granularity) ?? base.interval
  const expectedPoints = Math.max(1, Math.ceil(spanMs / (intervalSeconds * 1000)) + 1)
  const maxPoints = Math.min(
    requestedMaxPoints ?? base.maxPoints,
    base.maxPoints,
    expectedPoints,
    1000,
  )

  return {
    name: base.name,
    spanMs,
    spanDays: spanMs / DAY_MS,
    granularity,
    interval,
    intervalMs: intervalSeconds * 1000,
    aggregate,
    maxPoints,
    expectedPoints,
    requestedGranularity,
    autoApplied: !requestedGranularity || requestedGranularity === 'auto',
    changed:
      !requestedGranularity ||
      requestedGranularity === 'auto' ||
      requestedGranularity !== granularity ||
      (requestedMaxPoints !== null && requestedMaxPoints !== maxPoints),
    warnings: [TREND_SAMPLING_WARNING],
  }
}

export function normalizeGranularity(value) {
  if (value === null || value === undefined) return null
  const text = String(value).trim().toLowerCase().replace(/\s+/g, '')
  if (!text || text === 'auto') return 'auto'
  if (text in GRANULARITY_SECONDS) return text

  const match = text.match(/^([0-9]+)(min|mins|minute|minutes|m|hour|hours|h|day|days|d)$/)
  if (!match) return null
  const count = Number.parseInt(match[1], 10)
  if (!Number.isFinite(count) || count <= 0) return null
  const unit = match[2]
  if (['min', 'mins', 'minute', 'minutes', 'm'].includes(unit)) return `${count}m`
  if (['hour', 'hours', 'h'].includes(unit)) return `${count}h`
  if (['day', 'days', 'd'].includes(unit)) return `${count}d`
  return null
}

export function intervalForGranularity(granularity) {
  const normalized = normalizeGranularity(granularity)
  if (!normalized || normalized === 'auto') return null
  return normalized
}

function requestedGranularitySeconds(granularity) {
  if (!granularity || granularity === 'auto') return null
  if (granularity in GRANULARITY_SECONDS) return GRANULARITY_SECONDS[granularity]
  const match = granularity.match(/^([0-9]+)(m|h|d)$/)
  if (!match) return null
  const count = Number.parseInt(match[1], 10)
  if (!Number.isFinite(count) || count <= 0) return null
  if (match[2] === 'm') return count * 60
  if (match[2] === 'h') return count * 60 * 60
  if (match[2] === 'd') return count * 24 * 60 * 60
  return null
}

function parseTimeSpanMs(start, end) {
  const startMs = Date.parse(start)
  const endMs = Date.parse(end)
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return Number.NaN
  return endMs - startMs
}

function positiveInteger(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number.parseInt(value, 10)
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null
}

function normalizeAggregate(value) {
  if (value === null || value === undefined || value === '') return null
  const text = String(value).trim().toLowerCase()
  if (['avg', 'mean', 'average'].includes(text)) return 'avg'
  if (['last', 'first', 'min', 'max', 'sum'].includes(text)) return text
  return null
}
