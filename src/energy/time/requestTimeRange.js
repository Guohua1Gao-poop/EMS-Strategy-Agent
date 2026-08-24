import { normalizeTimeRange } from './normalizeTimeRange.js'

export const TOOL_TIME_RANGE_CORRECTION_WARNING =
  '\u5df2\u6839\u636e\u7528\u6237\u539f\u59cb\u65f6\u95f4\u8868\u8fbe\u91cd\u65b0\u6821\u51c6\u5de5\u5177\u65f6\u95f4\u8303\u56f4\u3002'

export function normalizeToolTimeRange({
  start = null,
  end = null,
  timezone = 'Asia/Shanghai',
  context = null,
  now = new Date(),
} = {}) {
  const normalized = normalizeTimeRange({ start, end, timezone, now })
  const requested = inferUserRequestedRange(context, timezone, now)
  if (!requested) return { ...normalized, warnings: [] }

  if (!sameRange(normalized, requested.range)) {
    return {
      ...requested.range,
      changed: true,
      corrected: true,
      correction: {
        reason: 'latest_user_time_expression',
        expression: requested.expression,
        previous: {
          start: normalized.start,
          end: normalized.end,
        },
      },
      timezone: requested.range.timezone,
      warnings: [TOOL_TIME_RANGE_CORRECTION_WARNING],
    }
  }

  return { ...normalized, warnings: [] }
}

export function inferUserRequestedRange(context, timezone = 'Asia/Shanghai', now = new Date()) {
  const text = latestUserText(context)
  if (!text) return null
  return inferRangeFromText(text, timezone, now)
}

export function inferRangeFromText(text, timezone = 'Asia/Shanghai', now = new Date()) {
  const source = String(text ?? '')
  const compact = source.toLowerCase().replace(/\s+/g, '')

  const named = inferNamedRange(source, compact, timezone, now)
  if (named) return named

  const duration = inferDurationRange(source, compact, timezone, now)
  if (duration) return duration

  return null
}

function inferNamedRange(source, compact, timezone, now) {
  const named = [
    { expression: 'day before yesterday', start: 'the day before yesterday', patterns: [/\bthe\s+day\s+before\s+yesterday\b/i, /\u524d\u5929/u] },
    { expression: 'yesterday', start: 'yesterday', patterns: [/\byesterday\b/i, /\u6628\u5929/u, /\u6628\u65e5/u] },
    { expression: 'today', start: 'today', end: 'now', patterns: [/\btoday\b/i, /\u4eca\u5929/u, /\u4eca\u65e5/u, /\u672c\u65e5/u] },
    { expression: 'tomorrow', start: 'tomorrow', patterns: [/\btomorrow\b/i, /\u660e\u5929/u] },
    { expression: 'last week', start: 'last week', patterns: [/\blast\s+week\b/i, /\bprevious\s+week\b/i, /\u4e0a\u5468/u, /\u4e0a\u661f\u671f/u] },
    { expression: 'this week', start: 'this week', patterns: [/\bthis\s+week\b/i, /\u672c\u5468/u, /\u8fd9\u5468/u, /\u8fd9\u4e2a\u661f\u671f/u] },
    { expression: 'next week', start: 'next week', patterns: [/\bnext\s+week\b/i, /\u4e0b\u5468/u, /\u4e0b\u661f\u671f/u] },
    { expression: 'last month', start: 'last month', patterns: [/\blast\s+month\b/i, /\bprevious\s+month\b/i, /\u4e0a\u6708/u, /\u4e0a\u4e2a\u6708/u] },
    { expression: 'this month', start: 'this month', patterns: [/\bthis\s+month\b/i, /\u672c\u6708/u, /\u8fd9\u4e2a\u6708/u] },
    { expression: 'next month', start: 'next month', patterns: [/\bnext\s+month\b/i, /\u4e0b\u6708/u, /\u4e0b\u4e2a\u6708/u] },
    { expression: 'last year', start: 'last year', patterns: [/\blast\s+year\b/i, /\bprevious\s+year\b/i, /\u53bb\u5e74/u] },
    { expression: 'this year', start: 'this year', patterns: [/\bthis\s+year\b/i, /\u4eca\u5e74/u, /\u672c\u5e74/u] },
    { expression: 'next year', start: 'next year', patterns: [/\bnext\s+year\b/i, /\u660e\u5e74/u] },
  ]

  for (const item of named) {
    if (item.patterns.some(pattern => pattern.test(source))) {
      return {
        expression: item.expression,
        range: normalizeTimeRange({
          start: item.start,
          end: item.end ?? null,
          timezone,
          now,
        }),
      }
    }
  }

  if (compact.includes('lastweek') || compact.includes('previousweek')) {
    return {
      expression: 'last week',
      range: normalizeTimeRange({ start: 'last week', timezone, now }),
    }
  }
  if (compact.includes('lastmonth') || compact.includes('previousmonth')) {
    return {
      expression: 'last month',
      range: normalizeTimeRange({ start: 'last month', timezone, now }),
    }
  }

  return null
}

function inferDurationRange(source, compact, timezone, now) {
  const chinese = source.match(
    /(?:\u6700\u8fd1|\u8fd1|\u8fc7\u53bb|\u524d)\s*([0-9.]+|[\u96f6\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u534a]+)?\s*(\u5206\u949f|\u5206|\u5c0f\u65f6|\u65f6|\u5929|\u65e5|\u5468|\u661f\u671f|\u4e2a\u661f\u671f|\u4e2a\u6708|\u6708|\u5e74)/u,
  )
  if (chinese) {
    return durationResult(chinese[1] || '1', chinese[2], timezone, now)
  }

  const standaloneChinese = source.match(
    /([0-9.]+|[\u96f6\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u534a]+)\s*(\u5206\u949f|\u5206|\u5c0f\u65f6|\u65f6|\u5929|\u65e5|\u5468|\u661f\u671f|\u4e2a\u661f\u671f|\u4e2a\u6708|\u6708|\u5e74)/u,
  )
  if (standaloneChinese) {
    return durationResult(standaloneChinese[1], standaloneChinese[2], timezone, now)
  }

  const english = source.match(
    /\b(?:last|past|recent|previous)\s*([0-9.]+|one|a|an)?\s*(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\b/i,
  )
  if (english && !/\b(?:last|previous)\s+(?:week|month|year)\b/i.test(english[0])) {
    return durationResult(english[1] || '1', english[2], timezone, now)
  }

  const standaloneEnglish = source.match(
    /\b([0-9.]+|one|a|an)\s*(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\b/i,
  )
  if (standaloneEnglish) {
    return durationResult(standaloneEnglish[1], standaloneEnglish[2], timezone, now)
  }

  const short = compact.match(/\b([0-9.]+)(min|h|d|w|y)\b/i)
  if (short) return durationResult(short[1], short[2], timezone, now)

  return null
}

function durationResult(countText, unitText, timezone, now) {
  const count = normalizeCount(countText)
  const unit = normalizeUnit(unitText)
  if (!Number.isFinite(count) || !unit) return null
  return {
    expression: `last ${count} ${unit}`,
    range: normalizeTimeRange({
      start: `last ${count} ${unit}`,
      end: null,
      timezone,
      now,
    }),
  }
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

function sameRange(left, right) {
  return left?.start === right?.start && left?.end === right?.end
}

function normalizeUnit(unitText) {
  const text = String(unitText ?? '').trim().toLowerCase()
  if (['minute', 'minutes', 'min', 'mins', '\u5206\u949f', '\u5206'].includes(text)) return 'minutes'
  if (['hour', 'hours', 'hr', 'hrs', 'h', '\u5c0f\u65f6', '\u65f6'].includes(text)) return 'hours'
  if (['day', 'days', 'd', '\u5929', '\u65e5'].includes(text)) return 'days'
  if (['week', 'weeks', 'w', '\u5468', '\u661f\u671f', '\u4e2a\u661f\u671f'].includes(text)) return 'weeks'
  if (['month', 'months', '\u6708', '\u4e2a\u6708'].includes(text)) return 'months'
  if (['year', 'years', 'y', '\u5e74'].includes(text)) return 'years'
  return null
}

function normalizeCount(countText) {
  const text = String(countText ?? '').trim().toLowerCase()
  if (!text || ['a', 'an', 'one'].includes(text)) return 1
  const numeric = Number.parseFloat(text)
  if (Number.isFinite(numeric)) return numeric
  if (text === '\u534a') return 0.5
  if (text === '\u5341') return 10

  const digits = {
    '\u96f6': 0,
    '\u4e00': 1,
    '\u4e8c': 2,
    '\u4e24': 2,
    '\u4e09': 3,
    '\u56db': 4,
    '\u4e94': 5,
    '\u516d': 6,
    '\u4e03': 7,
    '\u516b': 8,
    '\u4e5d': 9,
  }
  if (digits[text] !== undefined) return digits[text]

  const tenIndex = text.indexOf('\u5341')
  if (tenIndex >= 0) {
    const left = text.slice(0, tenIndex)
    const right = text.slice(tenIndex + 1)
    const tens = left ? digits[left] ?? 0 : 1
    const ones = right ? digits[right] ?? 0 : 0
    return tens * 10 + ones
  }
  return Number.NaN
}
