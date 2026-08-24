const DEFAULT_TIMEZONE = 'Asia/Shanghai'
const TIMEZONE_OFFSETS = {
  'Asia/Shanghai': 8 * 60,
  UTC: 0,
}

const CHINESE_NUMBERS = {
  零: 0,
  一: 1,
  两: 2,
  二: 2,
  三: 3,
  四: 4,
  五: 5,
  六: 6,
  七: 7,
  八: 8,
  九: 9,
}

export function normalizeTimeRange({
  start = null,
  end = null,
  now = new Date(),
  timezone = DEFAULT_TIMEZONE,
} = {}) {
  const context = buildContext(now, timezone)
  const startResult = resolveTimeExpression(start, 'start', context)
  const endResult = resolveTimeExpression(end, 'end', context)
  const hasStart = hasText(start)
  const hasEnd = hasText(end)

  let normalizedStart = startResult.value
  let normalizedEnd = endResult.value

  if (startResult.range && (!hasEnd || endResult.isSameRangeToken || !normalizedEnd)) {
    normalizedStart = startResult.range.start
    normalizedEnd = endResult.value ?? startResult.range.end
  }
  if (endResult.range && (!hasStart || startResult.isSameRangeToken || !normalizedStart)) {
    normalizedStart = startResult.value ?? endResult.range.start
    normalizedEnd = endResult.range.end
  }

  if (startResult.range && endResult.instantNow) normalizedStart = startResult.range.start
  if (endResult.range && startResult.instantNow) normalizedEnd = endResult.range.end

  return {
    start: normalizedStart,
    end: normalizedEnd,
    changed:
      startResult.changed ||
      endResult.changed ||
      normalizedStart !== clean(start) ||
      normalizedEnd !== clean(end),
    timezone: context.timezone,
  }
}

export function normalizeDateTime(value, options = {}) {
  return resolveTimeExpression(value, 'instant', buildContext(options.now, options.timezone)).value
}

function resolveTimeExpression(value, role, context) {
  const text = clean(value)
  if (!text) {
    return { value: null, range: null, changed: false, instantNow: false, isSameRangeToken: false }
  }

  const lower = text.toLowerCase()
  const compact = lower.replace(/\s+/g, '')

  if (isNow(compact)) {
    return {
      value: formatZoned(context.now, context.offsetMinutes),
      range: null,
      changed: true,
      instantNow: true,
      isSameRangeToken: false,
    }
  }

  const namedRange = namedRangeExpression(compact, context)
  if (namedRange) {
    return rangeResult(namedRange, role, true, true)
  }

  const durationRange = durationExpression(compact, context)
  if (durationRange) {
    return rangeResult(durationRange, role, true, false)
  }

  const parsed = parseDateLike(text, context)
  if (parsed?.range) return rangeResult(parsed.range, role, parsed.changed, true)
  if (parsed?.value) {
    return {
      value: parsed.value,
      range: null,
      changed: parsed.changed,
      instantNow: false,
      isSameRangeToken: false,
    }
  }

  return { value: text, range: null, changed: false, instantNow: false, isSameRangeToken: false }
}

function rangeResult(range, role, changed, isSameRangeToken) {
  return {
    value: role === 'end' ? range.end : range.start,
    range,
    changed,
    instantNow: false,
    isSameRangeToken,
  }
}

function namedRangeExpression(text, context) {
  if (['今天', '今日', '本日', 'today'].includes(text)) return dayRange(0, context)
  if (['昨天', '昨日', 'yesterday'].includes(text)) return dayRange(-1, context, { fullDay: true })
  if (['前天', 'thedaybeforeyesterday'].includes(text)) return dayRange(-2, context, { fullDay: true })
  if (['明天', 'tomorrow'].includes(text)) return dayRange(1, context, { fullDay: true })

  if (['本周', '这周', 'thisweek'].includes(text)) return weekRange(0, context)
  if (['上周', '上星期', 'lastweek', 'previousweek'].includes(text)) return weekRange(-1, context, { fullPeriod: true })
  if (['下周', '下星期', 'nextweek'].includes(text)) return weekRange(1, context, { fullPeriod: true })

  if (['本月', '这个月', 'thismonth'].includes(text)) return monthRange(0, context)
  if (['上月', '上个月', 'lastmonth', 'previousmonth'].includes(text)) return monthRange(-1, context, { fullPeriod: true })
  if (['下月', '下个月', 'nextmonth'].includes(text)) return monthRange(1, context, { fullPeriod: true })

  if (['今年', '本年', 'thisyear'].includes(text)) return yearRange(0, context)
  if (['去年', 'lastyear', 'previousyear'].includes(text)) return yearRange(-1, context, { fullPeriod: true })
  if (['明年', 'nextyear'].includes(text)) return yearRange(1, context, { fullPeriod: true })

  return null
}

function durationExpression(text, context) {
  const chinese = text.match(/^(最近|近|过去|前)([0-9.]+|[零一二两三四五六七八九十半]+)?(分钟|分|小时|时|天|日|周|星期|个月|月|年)$/)
  if (chinese) {
    const count = parseCount(chinese[2] || '1')
    return durationRange(count, normalizeChineseUnit(chinese[3]), context)
  }

  const english = text.match(/^(last|past|previous|recent)([0-9.]+)?(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|h|d|w|m|y)$/)
  if (english) {
    const count = parseCount(english[2] || '1')
    return durationRange(count, normalizeEnglishUnit(english[3]), context)
  }

  const spacedEnglish = text.match(/^(last|past|previous|recent)([0-9.]+)(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)$/)
  if (spacedEnglish) {
    return durationRange(parseCount(spacedEnglish[2]), normalizeEnglishUnit(spacedEnglish[3]), context)
  }

  const short = text.match(/^([0-9.]+)(min|m|h|d|w)$/)
  if (short) return durationRange(parseCount(short[1]), normalizeEnglishUnit(short[2]), context)

  return null
}

function parseDateLike(text, context) {
  const trimmed = text.trim()
  if (/^\d{13}$/.test(trimmed)) {
    return { value: formatZoned(new Date(Number.parseInt(trimmed, 10)), context.offsetMinutes), changed: true }
  }
  if (/^\d{10}$/.test(trimmed)) {
    return { value: formatZoned(new Date(Number.parseInt(trimmed, 10) * 1000), context.offsetMinutes), changed: true }
  }

  const dateOnly = trimmed.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/)
  if (dateOnly) {
    return {
      range: dateRange(
        Number(dateOnly[1]),
        Number(dateOnly[2]),
        Number(dateOnly[3]),
        context,
      ),
      changed: true,
    }
  }

  const localDateTime = trimmed.match(
    /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?$/,
  )
  if (localDateTime) {
    const date = fromLocalParts(
      {
        year: Number(localDateTime[1]),
        month: Number(localDateTime[2]),
        day: Number(localDateTime[3]),
        hour: Number(localDateTime[4]),
        minute: Number(localDateTime[5]),
        second: Number(localDateTime[6] ?? 0),
      },
      context.offsetMinutes,
    )
    return { value: formatZoned(date, context.offsetMinutes), changed: true }
  }

  const parsed = Date.parse(trimmed)
  if (Number.isFinite(parsed)) {
    const hasTimezone = /(Z|[+-]\d\d:?\d\d)$/.test(trimmed)
    return { value: hasTimezone ? normalizeTimezoneText(trimmed) : formatZoned(new Date(parsed), context.offsetMinutes), changed: true }
  }

  return null
}

function normalizeTimezoneText(text) {
  const parsed = Date.parse(String(text).replace(/([+-]\d\d)(\d\d)$/, '$1:$2'))
  if (!Number.isFinite(parsed)) return text
  const match = String(text).match(/(Z|[+-]\d\d:?\d\d)$/)
  if (match?.[1] === 'Z') return new Date(parsed).toISOString().replace('.000Z', 'Z')
  const offsetText = match?.[1].replace(/^([+-]\d\d)(\d\d)$/, '$1:$2')
  const offsetMinutes = parseOffset(offsetText)
  return formatZoned(new Date(parsed), offsetMinutes)
}

function dayRange(offsetDays, context, { fullDay = false } = {}) {
  const today = context.parts
  const start = addLocalDays(startOfLocalDay(today, context.offsetMinutes), offsetDays)
  const end = addLocalDays(endOfLocalDay(today, context.offsetMinutes), offsetDays)
  return {
    start: formatZoned(start, context.offsetMinutes),
    end: formatZoned(fullDay ? end : minDate(context.now, end), context.offsetMinutes),
  }
}

function dateRange(year, month, day, context) {
  const start = fromLocalParts({ year, month, day, hour: 0, minute: 0, second: 0 }, context.offsetMinutes)
  const end = fromLocalParts({ year, month, day, hour: 23, minute: 59, second: 59 }, context.offsetMinutes)
  const current = sameLocalDate(zonedParts(context.now, context.offsetMinutes), { year, month, day })
  return {
    start: formatZoned(start, context.offsetMinutes),
    end: formatZoned(current ? minDate(context.now, end) : end, context.offsetMinutes),
  }
}

function weekRange(offsetWeeks, context, { fullPeriod = false } = {}) {
  const parts = context.parts
  const mondayOffset = -((parts.weekday + 6) % 7) + offsetWeeks * 7
  const start = addLocalDays(startOfLocalDay(parts, context.offsetMinutes), mondayOffset)
  const end = addLocalDays(endOfLocalDay(parts, context.offsetMinutes), mondayOffset + 6)
  return {
    start: formatZoned(start, context.offsetMinutes),
    end: formatZoned(fullPeriod ? end : minDate(context.now, end), context.offsetMinutes),
  }
}

function monthRange(offsetMonths, context, { fullPeriod = false } = {}) {
  const base = addMonths(context.parts.year, context.parts.month, offsetMonths)
  const start = fromLocalParts({ year: base.year, month: base.month, day: 1, hour: 0, minute: 0, second: 0 }, context.offsetMinutes)
  const lastDay = daysInMonth(base.year, base.month)
  const end = fromLocalParts({ year: base.year, month: base.month, day: lastDay, hour: 23, minute: 59, second: 59 }, context.offsetMinutes)
  return {
    start: formatZoned(start, context.offsetMinutes),
    end: formatZoned(fullPeriod ? end : minDate(context.now, end), context.offsetMinutes),
  }
}

function yearRange(offsetYears, context, { fullPeriod = false } = {}) {
  const year = context.parts.year + offsetYears
  const start = fromLocalParts({ year, month: 1, day: 1, hour: 0, minute: 0, second: 0 }, context.offsetMinutes)
  const end = fromLocalParts({ year, month: 12, day: 31, hour: 23, minute: 59, second: 59 }, context.offsetMinutes)
  return {
    start: formatZoned(start, context.offsetMinutes),
    end: formatZoned(fullPeriod ? end : minDate(context.now, end), context.offsetMinutes),
  }
}

function durationRange(count, unit, context) {
  if (!Number.isFinite(count) || count <= 0 || !unit) return null
  const ms = {
    minute: 60 * 1000,
    hour: 60 * 60 * 1000,
    day: 24 * 60 * 60 * 1000,
    week: 7 * 24 * 60 * 60 * 1000,
    month: 30 * 24 * 60 * 60 * 1000,
    year: 365 * 24 * 60 * 60 * 1000,
  }[unit]
  if (!ms) return null
  return {
    start: formatZoned(new Date(context.now.getTime() - count * ms), context.offsetMinutes),
    end: formatZoned(context.now, context.offsetMinutes),
  }
}

function buildContext(now = new Date(), timezone = DEFAULT_TIMEZONE) {
  const safeNow = now instanceof Date && Number.isFinite(now.getTime()) ? now : new Date()
  const safeTimezone = timezone || DEFAULT_TIMEZONE
  const offsetMinutes = TIMEZONE_OFFSETS[safeTimezone] ?? TIMEZONE_OFFSETS[DEFAULT_TIMEZONE]
  return {
    now: safeNow,
    timezone: safeTimezone,
    offsetMinutes,
    parts: zonedParts(safeNow, offsetMinutes),
  }
}

function startOfLocalDay(parts, offsetMinutes) {
  return fromLocalParts({ ...parts, hour: 0, minute: 0, second: 0 }, offsetMinutes)
}

function endOfLocalDay(parts, offsetMinutes) {
  return fromLocalParts({ ...parts, hour: 23, minute: 59, second: 59 }, offsetMinutes)
}

function fromLocalParts({ year, month, day, hour = 0, minute = 0, second = 0 }, offsetMinutes) {
  return new Date(Date.UTC(year, month - 1, day, hour, minute, second) - offsetMinutes * 60 * 1000)
}

function zonedParts(date, offsetMinutes) {
  const local = new Date(date.getTime() + offsetMinutes * 60 * 1000)
  return {
    year: local.getUTCFullYear(),
    month: local.getUTCMonth() + 1,
    day: local.getUTCDate(),
    hour: local.getUTCHours(),
    minute: local.getUTCMinutes(),
    second: local.getUTCSeconds(),
    weekday: local.getUTCDay(),
  }
}

function formatZoned(date, offsetMinutes) {
  const parts = zonedParts(date, offsetMinutes)
  return `${pad(parts.year, 4)}-${pad(parts.month)}-${pad(parts.day)}T${pad(parts.hour)}:${pad(parts.minute)}:${pad(parts.second)}${formatOffset(offsetMinutes)}`
}

function formatOffset(offsetMinutes) {
  const sign = offsetMinutes >= 0 ? '+' : '-'
  const abs = Math.abs(offsetMinutes)
  return `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`
}

function parseOffset(value) {
  const match = String(value).match(/^([+-])(\d\d):?(\d\d)$/)
  if (!match) return 0
  const minutes = Number(match[2]) * 60 + Number(match[3])
  return match[1] === '-' ? -minutes : minutes
}

function addLocalDays(date, days) {
  return new Date(date.getTime() + days * 24 * 60 * 60 * 1000)
}

function addMonths(year, month, offset) {
  const date = new Date(Date.UTC(year, month - 1 + offset, 1))
  return { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1 }
}

function daysInMonth(year, month) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

function minDate(a, b) {
  return a.getTime() < b.getTime() ? a : b
}

function sameLocalDate(a, b) {
  return a.year === b.year && a.month === b.month && a.day === b.day
}

function isNow(text) {
  return ['现在', '当前', '此刻', '如今', 'now', 'current', 'currently'].includes(text)
}

function normalizeChineseUnit(unit) {
  if (['分钟', '分'].includes(unit)) return 'minute'
  if (['小时', '时'].includes(unit)) return 'hour'
  if (['天', '日'].includes(unit)) return 'day'
  if (['周', '星期'].includes(unit)) return 'week'
  if (['个月', '月'].includes(unit)) return 'month'
  if (unit === '年') return 'year'
  return null
}

function normalizeEnglishUnit(unit) {
  const text = String(unit).toLowerCase()
  if (['minute', 'minutes', 'min', 'mins'].includes(text)) return 'minute'
  if (['hour', 'hours', 'hr', 'hrs', 'h'].includes(text)) return 'hour'
  if (['day', 'days', 'd'].includes(text)) return 'day'
  if (['week', 'weeks', 'w'].includes(text)) return 'week'
  if (['month', 'months', 'm'].includes(text)) return 'month'
  if (['year', 'years', 'y'].includes(text)) return 'year'
  return null
}

function parseCount(value) {
  const text = String(value ?? '').trim()
  if (!text) return 1
  if (text === '半') return 0.5
  const number = Number.parseFloat(text)
  if (Number.isFinite(number)) return number
  if (text === '十') return 10
  const tenIndex = text.indexOf('十')
  if (tenIndex >= 0) {
    const left = text.slice(0, tenIndex)
    const right = text.slice(tenIndex + 1)
    const tens = left ? CHINESE_NUMBERS[left] ?? 0 : 1
    const ones = right ? CHINESE_NUMBERS[right] ?? 0 : 0
    return tens * 10 + ones
  }
  return CHINESE_NUMBERS[text] ?? Number.NaN
}

function clean(value) {
  if (value === null || value === undefined) return null
  const text = String(value).trim()
  return text || null
}

function hasText(value) {
  return clean(value) !== null
}

function pad(value, length = 2) {
  return String(value).padStart(length, '0')
}
