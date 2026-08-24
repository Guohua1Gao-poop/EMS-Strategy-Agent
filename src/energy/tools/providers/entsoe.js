import { invalidArgument } from './shared.js'

export const ENTSOE_QUERY_TYPES = ['day_ahead_prices']

export const ENTSOE_OUTPUT_UNITS = ['EUR_MWh', 'EUR_kWh']

export const ENTSOE_AREAS = {
  AT: {
    eic: '10YAT-APG------L',
    name: 'Austria',
    name_zh: '奥地利',
    timezone: 'Europe/Vienna',
    aliases: ['austria', '奥地利'],
  },
  BE: {
    eic: '10YBE----------2',
    name: 'Belgium',
    name_zh: '比利时',
    timezone: 'Europe/Brussels',
    aliases: ['belgium', '比利时'],
  },
  BG: {
    eic: '10YCA-BULGARIA-R',
    name: 'Bulgaria',
    name_zh: '保加利亚',
    timezone: 'Europe/Sofia',
    aliases: ['bulgaria', '保加利亚'],
  },
  CH: {
    eic: '10YCH-SWISSGRIDZ',
    name: 'Switzerland',
    name_zh: '瑞士',
    timezone: 'Europe/Zurich',
    aliases: ['switzerland', 'swiss', '瑞士'],
  },
  CZ: {
    eic: '10YCZ-CEPS-----N',
    name: 'Czech Republic',
    name_zh: '捷克',
    timezone: 'Europe/Prague',
    aliases: ['czech', 'czech republic', '捷克'],
  },
  DE_LU: {
    eic: '10Y1001A1001A82H',
    name: 'Germany-Luxembourg',
    name_zh: '德国-卢森堡',
    timezone: 'Europe/Berlin',
    aliases: ['germany', 'deutschland', 'luxembourg', 'de lu', 'de-lu', '德国', '卢森堡', '德国卢森堡', '德国-卢森堡'],
  },
  DK1: {
    eic: '10YDK-1--------W',
    name: 'Denmark DK1',
    name_zh: '丹麦 DK1',
    timezone: 'Europe/Copenhagen',
    aliases: ['denmark west', 'denmark dk1', '丹麦西部', '丹麦dk1'],
  },
  DK2: {
    eic: '10YDK-2--------M',
    name: 'Denmark DK2',
    name_zh: '丹麦 DK2',
    timezone: 'Europe/Copenhagen',
    aliases: ['denmark east', 'denmark dk2', '丹麦东部', '丹麦dk2'],
  },
  EE: {
    eic: '10Y1001A1001A39I',
    name: 'Estonia',
    name_zh: '爱沙尼亚',
    timezone: 'Europe/Tallinn',
    aliases: ['estonia', '爱沙尼亚'],
  },
  ES: {
    eic: '10YES-REE------0',
    name: 'Spain',
    name_zh: '西班牙',
    timezone: 'Europe/Madrid',
    aliases: ['spain', '西班牙'],
  },
  FI: {
    eic: '10YFI-1--------U',
    name: 'Finland',
    name_zh: '芬兰',
    timezone: 'Europe/Helsinki',
    aliases: ['finland', '芬兰'],
  },
  FR: {
    eic: '10YFR-RTE------C',
    name: 'France',
    name_zh: '法国',
    timezone: 'Europe/Paris',
    aliases: ['france', '法国'],
  },
  GR: {
    eic: '10YGR-HTSO-----Y',
    name: 'Greece',
    name_zh: '希腊',
    timezone: 'Europe/Athens',
    aliases: ['greece', '希腊'],
  },
  HR: {
    eic: '10YHR-HEP------M',
    name: 'Croatia',
    name_zh: '克罗地亚',
    timezone: 'Europe/Zagreb',
    aliases: ['croatia', '克罗地亚'],
  },
  HU: {
    eic: '10YHU-MAVIR----U',
    name: 'Hungary',
    name_zh: '匈牙利',
    timezone: 'Europe/Budapest',
    aliases: ['hungary', '匈牙利'],
  },
  IT_NORD: {
    eic: '10Y1001A1001A73I',
    name: 'Italy North',
    name_zh: '意大利北部',
    timezone: 'Europe/Rome',
    aliases: ['italy north', 'italy nord', '意大利北部', '意大利nord'],
  },
  IT_CNOR: {
    eic: '10Y1001A1001A70O',
    name: 'Italy Central North',
    name_zh: '意大利中北部',
    timezone: 'Europe/Rome',
    aliases: ['italy central north', 'italy cnor', '意大利中北部'],
  },
  IT_CSUD: {
    eic: '10Y1001A1001A71M',
    name: 'Italy Central South',
    name_zh: '意大利中南部',
    timezone: 'Europe/Rome',
    aliases: ['italy central south', 'italy csud', '意大利中南部'],
  },
  IT_SUD: {
    eic: '10Y1001A1001A788',
    name: 'Italy South',
    name_zh: '意大利南部',
    timezone: 'Europe/Rome',
    aliases: ['italy south', 'italy sud', '意大利南部'],
  },
  IT_SARD: {
    eic: '10Y1001A1001A74G',
    name: 'Italy Sardinia',
    name_zh: '意大利撒丁岛',
    timezone: 'Europe/Rome',
    aliases: ['sardinia', 'italy sardinia', '意大利撒丁岛', '撒丁岛'],
  },
  IT_SICI: {
    eic: '10Y1001A1001A75E',
    name: 'Italy Sicily',
    name_zh: '意大利西西里',
    timezone: 'Europe/Rome',
    aliases: ['sicily', 'italy sicily', '意大利西西里', '西西里'],
  },
  LT: {
    eic: '10YLT-1001A0008Q',
    name: 'Lithuania',
    name_zh: '立陶宛',
    timezone: 'Europe/Vilnius',
    aliases: ['lithuania', '立陶宛'],
  },
  LV: {
    eic: '10YLV-1001A00074',
    name: 'Latvia',
    name_zh: '拉脱维亚',
    timezone: 'Europe/Riga',
    aliases: ['latvia', '拉脱维亚'],
  },
  NL: {
    eic: '10YNL----------L',
    name: 'Netherlands',
    name_zh: '荷兰',
    timezone: 'Europe/Amsterdam',
    aliases: ['netherlands', 'holland', '荷兰'],
  },
  NO1: {
    eic: '10YNO-1--------2',
    name: 'Norway NO1',
    name_zh: '挪威 NO1',
    timezone: 'Europe/Oslo',
    aliases: ['norway no1', '挪威no1'],
  },
  NO2: {
    eic: '10YNO-2--------T',
    name: 'Norway NO2',
    name_zh: '挪威 NO2',
    timezone: 'Europe/Oslo',
    aliases: ['norway no2', '挪威no2'],
  },
  NO3: {
    eic: '10YNO-3--------J',
    name: 'Norway NO3',
    name_zh: '挪威 NO3',
    timezone: 'Europe/Oslo',
    aliases: ['norway no3', '挪威no3'],
  },
  NO4: {
    eic: '10YNO-4--------9',
    name: 'Norway NO4',
    name_zh: '挪威 NO4',
    timezone: 'Europe/Oslo',
    aliases: ['norway no4', '挪威no4'],
  },
  NO5: {
    eic: '10Y1001A1001A48H',
    name: 'Norway NO5',
    name_zh: '挪威 NO5',
    timezone: 'Europe/Oslo',
    aliases: ['norway no5', '挪威no5'],
  },
  PL: {
    eic: '10YPL-AREA-----S',
    name: 'Poland',
    name_zh: '波兰',
    timezone: 'Europe/Warsaw',
    aliases: ['poland', '波兰'],
  },
  PT: {
    eic: '10YPT-REN------W',
    name: 'Portugal',
    name_zh: '葡萄牙',
    timezone: 'Europe/Lisbon',
    aliases: ['portugal', '葡萄牙'],
  },
  RO: {
    eic: '10YRO-TEL------P',
    name: 'Romania',
    name_zh: '罗马尼亚',
    timezone: 'Europe/Bucharest',
    aliases: ['romania', '罗马尼亚'],
  },
  SE1: {
    eic: '10Y1001A1001A44P',
    name: 'Sweden SE1',
    name_zh: '瑞典 SE1',
    timezone: 'Europe/Stockholm',
    aliases: ['sweden se1', '瑞典se1'],
  },
  SE2: {
    eic: '10Y1001A1001A45N',
    name: 'Sweden SE2',
    name_zh: '瑞典 SE2',
    timezone: 'Europe/Stockholm',
    aliases: ['sweden se2', '瑞典se2'],
  },
  SE3: {
    eic: '10Y1001A1001A46L',
    name: 'Sweden SE3',
    name_zh: '瑞典 SE3',
    timezone: 'Europe/Stockholm',
    aliases: ['sweden se3', '瑞典se3'],
  },
  SE4: {
    eic: '10Y1001A1001A47J',
    name: 'Sweden SE4',
    name_zh: '瑞典 SE4',
    timezone: 'Europe/Stockholm',
    aliases: ['sweden se4', '瑞典se4'],
  },
  SI: {
    eic: '10YSI-ELES-----O',
    name: 'Slovenia',
    name_zh: '斯洛文尼亚',
    timezone: 'Europe/Ljubljana',
    aliases: ['slovenia', '斯洛文尼亚'],
  },
  SK: {
    eic: '10YSK-SEPS-----K',
    name: 'Slovakia',
    name_zh: '斯洛伐克',
    timezone: 'Europe/Bratislava',
    aliases: ['slovakia', '斯洛伐克'],
  },
}

const QUERY_TYPE_SET = new Set(ENTSOE_QUERY_TYPES)
const OUTPUT_UNIT_SET = new Set(ENTSOE_OUTPUT_UNITS)
const AREA_ALIAS_MAP = buildAreaAliasMap()

export class EntsoePriceProvider {
  constructor(settings, { fetchImpl = globalThis.fetch, now = () => new Date() } = {}) {
    this.settings = settings
    this.fetchImpl = fetchImpl
    this.now = now
    this.cache = new Map()
  }

  async query(input = {}) {
    let request
    try {
      request = buildRequest(input, this.settings, this.now())
    } catch (error) {
      return invalidArgument(error.message)
    }

    if (!this.settings.entsoeSecurityToken) {
      return {
        status: 'not_configured',
        message: 'entsoe_price_query is ready, but ENTSO-E security token is not configured.',
        data: {
          ...request,
          results: [],
        },
        source: source(this.settings, false),
        warnings: [
          'ENTSO-E API token is not configured. Set ENTSOE_SECURITY_TOKEN on the backend.',
          'ENTSO-E API token 未配置。请在后端环境变量中设置 ENTSOE_SECURITY_TOKEN。',
        ],
      }
    }

    const results = []
    const errors = []
    for (const area of request.areas) {
      const response = await this.queryArea(request, area)
      if (response.status === 'ok') results.push(response.data)
      else errors.push(response)
    }

    if (!results.length && errors.length) return errors[0]

    const warnings = [
      ...results.flatMap(result => result.warnings ?? []),
      ...errors.map(error => `${error.data?.area?.code ?? 'area'}: ${error.message}`),
    ]
    const data = {
      query_type: request.query_type,
      market: 'day_ahead',
      period: request.period,
      results,
    }
    if (results.length === 1) {
      data.area = results[0].area
      data.unit = results[0].unit
      data.points = results[0].points
      data.stats = results[0].stats
    }

    return {
      status: errors.length ? 'partial_success' : 'ok',
      message: errors.length
        ? 'ENTSO-E price query partially succeeded'
        : 'ENTSO-E price query succeeded',
      data,
      source: source(this.settings, true),
      warnings,
    }
  }

  async queryArea(request, area) {
    const params = paramsForArea(request, area, this.settings.entsoeSecurityToken)
    const cacheKey = JSON.stringify({
      baseUrl: this.settings.entsoeApiBaseUrl,
      params: { ...params, securityToken: '<redacted>' },
    })
    const cached = this.getCached(cacheKey)
    if (cached) return cached

    const response = await fetchXml({
      fetchImpl: this.fetchImpl,
      baseUrl: this.settings.entsoeApiBaseUrl,
      params,
      timeoutSeconds: this.settings.entsoeTimeoutSeconds,
    })

    if (!response.ok) {
      return requestError(response, request, area, this.settings)
    }

    let parsed
    try {
      parsed = parseDayAheadPriceXml(response.text, {
        area,
        period: request.period,
        outputUnit: request.output_unit,
        includeStats: request.include_stats,
      })
    } catch (error) {
      return {
        status: 'error',
        message: 'ENTSO-E returned XML that could not be parsed.',
        data: {
          query_type: request.query_type,
          area: publicArea(area),
          period: request.period,
        },
        error: {
          code: error.name,
          detail: error.message,
        },
        source: source(this.settings, true),
        warnings: [],
      }
    }

    const result = {
      status: 'ok',
      data: parsed,
    }
    this.setCached(cacheKey, result)
    return result
  }

  getCached(cacheKey) {
    const ttlSeconds = Number(this.settings.entsoeCacheTtlSeconds ?? 0)
    if (!Number.isFinite(ttlSeconds) || ttlSeconds <= 0) return null
    const item = this.cache.get(cacheKey)
    if (!item) return null
    if (Date.now() - item.createdAt > ttlSeconds * 1000) {
      this.cache.delete(cacheKey)
      return null
    }
    return item.value
  }

  setCached(cacheKey, value) {
    const ttlSeconds = Number(this.settings.entsoeCacheTtlSeconds ?? 0)
    if (!Number.isFinite(ttlSeconds) || ttlSeconds <= 0) return
    this.cache.set(cacheKey, {
      createdAt: Date.now(),
      value,
    })
  }
}

export function buildRequest(input = {}, settings = {}, now = new Date()) {
  const queryType = String(input.query_type ?? 'day_ahead_prices').trim()
  if (!QUERY_TYPE_SET.has(queryType)) throw new Error(`unsupported query_type: ${queryType}`)

  const outputUnit = String(input.output_unit ?? 'EUR_MWh').trim()
  if (!OUTPUT_UNIT_SET.has(outputUnit)) throw new Error(`unsupported output_unit: ${outputUnit}`)

  const includeStats = input.include_stats === null || input.include_stats === undefined
    ? true
    : Boolean(input.include_stats)
  const areas = normalizeAreas(input, settings)
  const timezone = normalizeTimezone(input.timezone ?? areas[0]?.timezone ?? settings.defaultTimezone ?? 'UTC')
  const period = normalizePeriod(input, timezone, now)

  return {
    query_type: queryType,
    areas,
    timezone,
    date: period.date,
    period,
    output_unit: outputUnit,
    include_stats: includeStats,
  }
}

export function paramsForArea(request, area, securityToken = '') {
  return {
    securityToken,
    documentType: 'A44',
    processType: 'A01',
    in_Domain: area.eic,
    out_Domain: area.eic,
    periodStart: request.period.periodStart,
    periodEnd: request.period.periodEnd,
  }
}

export function parseDayAheadPriceXml(xml, { area, period, outputUnit = 'EUR_MWh', includeStats = true }) {
  const currency = normalizeCurrency(tagText(xml, 'currency_Unit.name') || 'EUR')
  const measureUnit = normalizeMeasureUnit(tagText(xml, 'price_Measure_Unit.name') || 'MWH')
  const points = []

  for (const timeSeriesXml of tagBlocks(xml, 'TimeSeries')) {
    const seriesCurrency = normalizeCurrency(tagText(timeSeriesXml, 'currency_Unit.name') || currency)
    const seriesMeasureUnit = normalizeMeasureUnit(tagText(timeSeriesXml, 'price_Measure_Unit.name') || measureUnit)
    for (const periodXml of tagBlocks(timeSeriesXml, 'Period')) {
      const intervalXml = tagBlocks(periodXml, 'timeInterval')[0] ?? periodXml
      const start = tagText(intervalXml, 'start')
      const end = tagText(intervalXml, 'end')
      const resolution = tagText(periodXml, 'resolution') || 'PT60M'
      const resolutionMs = parseDurationMs(resolution)
      const periodStart = Date.parse(start)
      if (!Number.isFinite(periodStart)) continue

      for (const pointXml of tagBlocks(periodXml, 'Point')) {
        const position = Number.parseInt(tagText(pointXml, 'position') ?? '', 10)
        const price = Number.parseFloat(tagText(pointXml, 'price.amount') ?? '')
        if (!Number.isFinite(position) || !Number.isFinite(price)) continue
        const intervalStart = new Date(periodStart + (position - 1) * resolutionMs)
        const intervalEnd = new Date(intervalStart.getTime() + resolutionMs)
        points.push(formatPoint({
          start: intervalStart,
          end: intervalEnd,
          price,
          currency: seriesCurrency,
          measureUnit: seriesMeasureUnit,
          outputUnit,
          position,
          resolution,
        }))
      }

      if (!points.length && start && end) {
        break
      }
    }
  }

  points.sort((left, right) => Date.parse(left.start) - Date.parse(right.start))
  const warnings = points.length
    ? []
    : [
      'No price points were returned. The requested market data may not be published yet or the area/date combination may be unavailable.',
      '未返回电价点位。可能是该日期尚未发布，或该区域/日期组合不可用。',
    ]

  return {
    area: publicArea(area),
    market: 'day_ahead',
    unit: `${currency}/${measureUnit}`,
    currency,
    measure_unit: measureUnit,
    period,
    point_count: points.length,
    points,
    stats: includeStats ? summarizePoints(points, outputUnit) : null,
    warnings,
  }
}

function normalizeAreas(input, settings) {
  const eic = String(input.eic ?? '').trim()
  if (eic) {
    if (!isLikelyEic(eic)) throw new Error('eic must be a 16-character ENTSO-E EIC code.')
    const areaCode = String(input.area ?? 'CUSTOM').trim() || 'CUSTOM'
    return [
      {
        code: areaCode.toUpperCase(),
        eic: eic.toUpperCase(),
        name: areaCode,
        name_zh: areaCode,
        timezone: normalizeTimezone(input.timezone ?? settings.defaultTimezone ?? 'UTC'),
        custom: true,
      },
    ]
  }

  const areaInputs = Array.isArray(input.areas) && input.areas.length
    ? input.areas
    : [input.area ?? settings.entsoeDefaultArea ?? 'DE_LU']
  const maxAreas = positiveInteger(settings.entsoeMaxAreasPerQuery, 8)
  if (areaInputs.length > maxAreas) throw new Error(`areas must contain ${maxAreas} items or fewer.`)

  const areas = []
  for (const item of areaInputs) {
    const area = resolveArea(item)
    if (!area) throw new Error(`unsupported ENTSO-E area: ${String(item ?? '').trim()}`)
    if (!areas.some(existing => existing.code === area.code)) areas.push(area)
  }
  return areas
}

function resolveArea(value) {
  const raw = String(value ?? '').trim()
  if (!raw) return null
  const code = raw.toUpperCase().replace(/[-\s]+/g, '_')
  if (ENTSOE_AREAS[code]) return areaFromCode(code)
  const aliasCode = AREA_ALIAS_MAP.get(aliasKey(raw))
  return aliasCode ? areaFromCode(aliasCode) : null
}

function areaFromCode(code) {
  const area = ENTSOE_AREAS[code]
  return {
    code,
    eic: area.eic,
    name: area.name,
    name_zh: area.name_zh,
    timezone: area.timezone,
  }
}

function normalizePeriod(input, timezone, now) {
  if (input.start || input.end) {
    if (!input.start || !input.end) throw new Error('start and end must be provided together.')
    const startUtc = parseInputDateTime(input.start, timezone, 'start')
    const endUtc = parseInputDateTime(input.end, timezone, 'end')
    if (startUtc >= endUtc) throw new Error('start must be earlier than end.')
    return periodFromUtc(startUtc, endUtc, null, timezone)
  }

  const date = optionalDate(input.date, 'date') ?? formatDateInTimeZone(now, timezone)
  const startUtc = zonedDateTimeToUtc(date, '00:00', timezone)
  const endUtc = zonedDateTimeToUtc(addDaysToDateText(date, 1), '00:00', timezone)
  return periodFromUtc(startUtc, endUtc, date, timezone)
}

function periodFromUtc(startUtc, endUtc, date, timezone) {
  return {
    date,
    timezone,
    start_utc: startUtc.toISOString(),
    end_utc: endUtc.toISOString(),
    periodStart: formatEntsoeUtc(startUtc),
    periodEnd: formatEntsoeUtc(endUtc),
  }
}

function parseInputDateTime(value, timezone, field) {
  const text = String(value ?? '').trim()
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
    return zonedDateTimeToUtc(text, field === 'end' ? '23:59' : '00:00', timezone)
  }
  const localMatch = text.match(/^(\d{4}-\d{2}-\d{2})[T\s](\d{2}:\d{2})(?::\d{2})?$/)
  if (localMatch) return zonedDateTimeToUtc(localMatch[1], localMatch[2], timezone)

  const parsed = Date.parse(text)
  if (!Number.isFinite(parsed)) throw new Error(`${field} must be ISO-8601 datetime or YYYY-MM-DD.`)
  return new Date(parsed)
}

function optionalDate(value, field) {
  if (value === null || value === undefined || value === '') return null
  const text = String(value).trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) throw new Error(`${field} must be YYYY-MM-DD.`)
  return text
}

async function fetchXml({ fetchImpl, baseUrl, params, timeoutSeconds }) {
  if (!fetchImpl) {
    return {
      ok: false,
      errorCode: 'FetchUnavailable',
      errorText: 'fetch is not available in this runtime.',
    }
  }

  const url = new URL(baseUrl)
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') continue
    url.searchParams.set(key, String(value))
  }

  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), Math.max(1, timeoutSeconds ?? 30) * 1000)
  try {
    const response = await fetchImpl(url, { method: 'GET', signal: controller.signal })
    const text = await response.text()
    if (!response.ok) {
      return {
        ok: false,
        statusCode: response.status,
        errorText: text.slice(0, 1000),
      }
    }
    return {
      ok: true,
      url: redactToken(url.toString()),
      text,
    }
  } catch (error) {
    return {
      ok: false,
      errorCode: error.name,
      errorText: error.message,
    }
  } finally {
    clearTimeout(timer)
  }
}

function requestError(response, request, area, settings) {
  const statusCode = response.statusCode
  const message = statusCode
    ? `ENTSO-E returned HTTP ${statusCode}.`
    : 'ENTSO-E request failed.'
  const code = statusCode === 401 || statusCode === 403
    ? 'AuthFailed'
    : statusCode === 429
      ? 'RateLimited'
      : response.errorCode ?? `HTTP_${statusCode}`
  return {
    status: 'error',
    message,
    data: {
      query_type: request.query_type,
      area: publicArea(area),
      period: request.period,
    },
    error: {
      code,
      detail: redactToken(response.errorText),
    },
    source: source(settings, true),
    warnings: [],
  }
}

function formatPoint({
  start,
  end,
  price,
  currency,
  measureUnit,
  outputUnit,
  position,
  resolution,
}) {
  const isEurMwh = currency.toUpperCase() === 'EUR' && measureUnit.toUpperCase() === 'MWH'
  const priceEurMwh = isEurMwh ? round(price, 6) : null
  const priceEurKwh = isEurMwh ? round(price / 1000, 9) : null
  return {
    start: start.toISOString(),
    end: end.toISOString(),
    value: outputUnit === 'EUR_kWh' ? priceEurKwh : priceEurMwh,
    unit: outputUnit === 'EUR_kWh' ? 'EUR/kWh' : 'EUR/MWh',
    price,
    price_eur_mwh: priceEurMwh,
    price_eur_kwh: priceEurKwh,
    currency,
    measure_unit: measureUnit,
    position,
    resolution,
  }
}

function summarizePoints(points, outputUnit) {
  const values = points
    .map(point => outputUnit === 'EUR_kWh' ? point.price_eur_kwh : point.price_eur_mwh)
    .filter(value => Number.isFinite(value))
  if (!values.length) {
    return {
      count: 0,
      average: null,
      min: null,
      max: null,
      negative_intervals: 0,
      cheapest_point: null,
      most_expensive_point: null,
    }
  }

  let cheapestPoint = null
  let mostExpensivePoint = null
  for (const point of points) {
    const value = outputUnit === 'EUR_kWh' ? point.price_eur_kwh : point.price_eur_mwh
    if (!Number.isFinite(value)) continue
    if (!cheapestPoint || value < cheapestPoint.value) cheapestPoint = { ...point, value }
    if (!mostExpensivePoint || value > mostExpensivePoint.value) mostExpensivePoint = { ...point, value }
  }

  return {
    count: values.length,
    unit: outputUnit === 'EUR_kWh' ? 'EUR/kWh' : 'EUR/MWh',
    average: round(values.reduce((sum, value) => sum + value, 0) / values.length, 6),
    min: round(Math.min(...values), 6),
    max: round(Math.max(...values), 6),
    negative_intervals: values.filter(value => value < 0).length,
    cheapest_point: slimPoint(cheapestPoint),
    most_expensive_point: slimPoint(mostExpensivePoint),
  }
}

function slimPoint(point) {
  if (!point) return null
  return {
    start: point.start,
    end: point.end,
    value: point.value,
    unit: point.unit,
    price_eur_mwh: point.price_eur_mwh,
    price_eur_kwh: point.price_eur_kwh,
  }
}

function tagBlocks(xml, tag) {
  const escaped = escapeRegExp(tag)
  const pattern = new RegExp(`<(?:[\\w.-]+:)?${escaped}(?:\\s[^>]*)?>([\\s\\S]*?)<\\/(?:[\\w.-]+:)?${escaped}>`, 'gi')
  const blocks = []
  let match
  while ((match = pattern.exec(xml))) blocks.push(match[1])
  return blocks
}

function tagText(xml, tag) {
  const block = tagBlocks(String(xml ?? ''), tag)[0]
  return block === undefined ? null : decodeXml(block.trim())
}

function parseDurationMs(value) {
  const text = String(value ?? '').trim().toUpperCase()
  const match = text.match(/^PT(?:(\d+)H)?(?:(\d+)M)?$/)
  if (!match) return 60 * 60 * 1000
  const hours = Number.parseInt(match[1] ?? '0', 10)
  const minutes = Number.parseInt(match[2] ?? '0', 10)
  const total = (hours * 60 + minutes) * 60 * 1000
  return total > 0 ? total : 60 * 60 * 1000
}

function zonedDateTimeToUtc(dateText, timeText, timezone) {
  const [year, month, day] = dateText.split('-').map(Number)
  const [hour, minute] = timeText.split(':').map(Number)
  let utcMs = Date.UTC(year, month - 1, day, hour, minute, 0)
  for (let index = 0; index < 3; index++) {
    const offset = timezoneOffsetMs(new Date(utcMs), timezone)
    const nextUtcMs = Date.UTC(year, month - 1, day, hour, minute, 0) - offset
    if (nextUtcMs === utcMs) break
    utcMs = nextUtcMs
  }
  return new Date(utcMs)
}

function timezoneOffsetMs(date, timezone) {
  const formatter = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  })
  const parts = Object.fromEntries(formatter.formatToParts(date).map(part => [part.type, part.value]))
  const localAsUtc = Date.UTC(
    Number(parts.year),
    Number(parts.month) - 1,
    Number(parts.day),
    Number(parts.hour),
    Number(parts.minute),
    Number(parts.second),
  )
  return localAsUtc - date.getTime()
}

function formatDateInTimeZone(date, timezone) {
  const formatter = new Intl.DateTimeFormat('en-CA', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
  const parts = Object.fromEntries(formatter.formatToParts(date).map(part => [part.type, part.value]))
  return `${parts.year}-${parts.month}-${parts.day}`
}

function addDaysToDateText(dateText, days) {
  const [year, month, day] = dateText.split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + days))
  return date.toISOString().slice(0, 10)
}

function formatEntsoeUtc(date) {
  const pad = value => String(value).padStart(2, '0')
  return [
    date.getUTCFullYear(),
    pad(date.getUTCMonth() + 1),
    pad(date.getUTCDate()),
    pad(date.getUTCHours()),
    pad(date.getUTCMinutes()),
  ].join('')
}

function normalizeTimezone(value) {
  const timezone = String(value ?? 'UTC').trim() || 'UTC'
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: timezone }).format(new Date())
  } catch {
    throw new Error(`unsupported timezone: ${timezone}`)
  }
  return timezone
}

function publicArea(area) {
  return {
    code: area.code,
    eic: area.eic,
    name: area.name,
    name_zh: area.name_zh,
    timezone: area.timezone,
    custom: area.custom === true,
  }
}

function normalizeCurrency(value) {
  return String(value ?? 'EUR').trim().toUpperCase() || 'EUR'
}

function normalizeMeasureUnit(value) {
  const text = String(value ?? 'MWH').trim()
  return text.toUpperCase() === 'MWH' ? 'MWh' : text
}

function source(settings, configured) {
  return {
    system: 'entsoe_transparency_platform',
    configured,
    base_url: settings.entsoeApiBaseUrl || null,
    document_type: 'A44',
    process_type: 'A01',
    token: configured ? 'redacted' : null,
  }
}

function buildAreaAliasMap() {
  const map = new Map()
  for (const [code, area] of Object.entries(ENTSOE_AREAS)) {
    map.set(aliasKey(code), code)
    map.set(aliasKey(area.name), code)
    map.set(aliasKey(area.name_zh), code)
    for (const alias of area.aliases ?? []) map.set(aliasKey(alias), code)
  }
  return map
}

function aliasKey(value) {
  return String(value ?? '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\s._\-\/]+/g, '')
}

function isLikelyEic(value) {
  return /^[0-9A-Z-]{16}$/i.test(String(value ?? '').trim())
}

function positiveInteger(value, fallback) {
  const number = Number.parseInt(value, 10)
  return Number.isFinite(number) && number > 0 ? number : fallback
}

function decodeXml(value) {
  return String(value)
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&amp;/g, '&')
}

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function round(value, digits) {
  const factor = 10 ** digits
  return Math.round(value * factor) / factor
}

function redactToken(value) {
  return String(value ?? '').replace(/securityToken=([^&\s]+)/gi, 'securityToken=<redacted>')
}
