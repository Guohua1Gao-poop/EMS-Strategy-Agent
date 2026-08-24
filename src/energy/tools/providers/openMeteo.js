import { invalidArgument } from './shared.js'

export const OPEN_METEO_QUERY_TYPES = [
  'current',
  'forecast',
  'history',
  'air_quality',
  'geocode',
]

export const OPEN_METEO_CURRENT_VARIABLES = [
  'temperature_2m',
  'relative_humidity_2m',
  'apparent_temperature',
  'is_day',
  'precipitation',
  'rain',
  'showers',
  'snowfall',
  'weather_code',
  'cloud_cover',
  'pressure_msl',
  'surface_pressure',
  'wind_speed_10m',
  'wind_direction_10m',
  'wind_gusts_10m',
]

export const OPEN_METEO_HOURLY_VARIABLES = [
  ...OPEN_METEO_CURRENT_VARIABLES,
  'dew_point_2m',
  'visibility',
  'evapotranspiration',
  'et0_fao_evapotranspiration',
  'vapour_pressure_deficit',
  'shortwave_radiation',
  'direct_radiation',
  'diffuse_radiation',
  'direct_normal_irradiance',
  'global_tilted_irradiance',
  'terrestrial_radiation',
  'shortwave_radiation_instant',
  'direct_radiation_instant',
  'diffuse_radiation_instant',
  'direct_normal_irradiance_instant',
  'global_tilted_irradiance_instant',
  'sunshine_duration',
]

export const OPEN_METEO_DAILY_VARIABLES = [
  'weather_code',
  'temperature_2m_max',
  'temperature_2m_min',
  'apparent_temperature_max',
  'apparent_temperature_min',
  'sunrise',
  'sunset',
  'daylight_duration',
  'sunshine_duration',
  'precipitation_sum',
  'rain_sum',
  'showers_sum',
  'snowfall_sum',
  'precipitation_hours',
  'wind_speed_10m_max',
  'wind_gusts_10m_max',
  'wind_direction_10m_dominant',
  'shortwave_radiation_sum',
  'et0_fao_evapotranspiration',
]

export const OPEN_METEO_AIR_QUALITY_VARIABLES = [
  'pm10',
  'pm2_5',
  'carbon_monoxide',
  'nitrogen_dioxide',
  'sulphur_dioxide',
  'ozone',
  'dust',
  'uv_index',
  'uv_index_clear_sky',
  'ammonia',
  'alder_pollen',
  'birch_pollen',
  'grass_pollen',
  'mugwort_pollen',
  'olive_pollen',
  'ragweed_pollen',
  'european_aqi',
  'us_aqi',
]

const QUERY_TYPE_SET = new Set(OPEN_METEO_QUERY_TYPES)
const CURRENT_SET = new Set(OPEN_METEO_CURRENT_VARIABLES)
const HOURLY_SET = new Set(OPEN_METEO_HOURLY_VARIABLES)
const DAILY_SET = new Set(OPEN_METEO_DAILY_VARIABLES)
const AIR_QUALITY_SET = new Set(OPEN_METEO_AIR_QUALITY_VARIABLES)

const DEFAULT_CURRENT = [
  'temperature_2m',
  'relative_humidity_2m',
  'apparent_temperature',
  'precipitation',
  'weather_code',
  'cloud_cover',
  'wind_speed_10m',
  'wind_direction_10m',
]

const DEFAULT_HOURLY = [
  'temperature_2m',
  'relative_humidity_2m',
  'cloud_cover',
  'shortwave_radiation',
  'direct_radiation',
  'diffuse_radiation',
  'global_tilted_irradiance',
]

const DEFAULT_DAILY = [
  'weather_code',
  'temperature_2m_max',
  'temperature_2m_min',
  'precipitation_sum',
  'sunshine_duration',
  'shortwave_radiation_sum',
]

const DEFAULT_AIR_QUALITY = ['pm10', 'pm2_5', 'ozone', 'us_aqi']

export class OpenMeteoProvider {
  constructor(settings, { fetchImpl = globalThis.fetch } = {}) {
    this.settings = settings
    this.fetchImpl = fetchImpl
  }

  async query(input = {}) {
    let request
    try {
      request = buildRequest(input, this.settings)
    } catch (error) {
      return invalidArgument(error.message)
    }

    if (request.query_type === 'geocode') {
      return this.queryGeocode(request)
    }

    let location = request.location
    if (!hasCoordinates(location)) {
      const geocode = await this.resolveLocation(location.name)
      if (geocode.status !== 'ok') return geocode
      location = geocode.data.location
    }

    const endpoint = endpointForQueryType(request.query_type, this.settings)
    const params = paramsForRequest(request, location)
    const response = await fetchJson({
      fetchImpl: this.fetchImpl,
      baseUrl: endpoint.baseUrl,
      endpointPath: endpoint.path,
      params,
      apiKey: this.settings.openMeteoApiKey,
      timeoutSeconds: this.settings.openMeteoTimeoutSeconds,
    })

    if (!response.ok) return requestError(response, request, endpoint, location)

    return {
      status: 'ok',
      message: 'Open-Meteo query succeeded',
      data: {
        query_type: request.query_type,
        location,
        request: {
          ...request,
          location,
        },
        result: compactOpenMeteoResult(response.json),
        raw: response.json,
      },
      source: source(endpoint),
      warnings: [],
    }
  }

  async queryGeocode(request) {
    const name = request.location.name
    if (!name) return invalidArgument('location is required for geocode.')

    const endpoint = {
      system: 'open_meteo_geocoding',
      baseUrl: this.settings.openMeteoGeocodingBaseUrl,
      path: '/v1/search',
    }
    const response = await fetchJson({
      fetchImpl: this.fetchImpl,
      baseUrl: endpoint.baseUrl,
      endpointPath: endpoint.path,
      params: {
        name,
        count: request.count,
        language: request.language,
        format: 'json',
      },
      apiKey: this.settings.openMeteoApiKey,
      timeoutSeconds: this.settings.openMeteoTimeoutSeconds,
    })

    if (!response.ok) return requestError(response, request, endpoint, request.location)

    const results = (response.json.results ?? []).map(item => ({
      name: item.name,
      country: item.country,
      admin1: item.admin1,
      admin2: item.admin2,
      latitude: item.latitude,
      longitude: item.longitude,
      timezone: item.timezone,
      population: item.population,
    }))

    return {
      status: 'ok',
      message: 'Open-Meteo geocoding succeeded',
      data: {
        query_type: 'geocode',
        query: name,
        count: results.length,
        results,
        raw: response.json,
      },
      source: source(endpoint),
      warnings: results.length ? [] : [`No geocoding result found for ${name}.`],
    }
  }

  async resolveLocation(name) {
    const response = await this.queryGeocode({
      query_type: 'geocode',
      location: { name },
      count: 1,
      language: 'zh',
    })
    if (response.status !== 'ok') return response
    const first = response.data.results?.[0]
    if (!first) {
      return {
        status: 'invalid_argument',
        message: `Could not resolve location: ${name}`,
        data: null,
        error: {
          code: 'LocationNotFound',
          detail: `Could not resolve location: ${name}`,
        },
        warnings: [],
      }
    }
    return {
      status: 'ok',
      data: {
        location: {
          name: first.name,
          country: first.country,
          admin1: first.admin1,
          latitude: first.latitude,
          longitude: first.longitude,
          timezone: first.timezone,
        },
      },
    }
  }
}

export function buildRequest(input = {}, settings = {}) {
  const queryType = String(input.query_type ?? '').trim() || 'current'
  if (!QUERY_TYPE_SET.has(queryType)) throw new Error(`unsupported query_type: ${queryType}`)

  const location = normalizeLocation(input)
  const timezone = String(input.timezone ?? settings.defaultTimezone ?? 'auto').trim() || 'auto'
  const request = {
    query_type: queryType,
    location,
    timezone,
    language: normalizeLanguage(input.language),
    count: boundedInteger(input.count, 1, 10, 5),
    forecast_days: boundedInteger(input.forecast_days, 1, 16, queryType === 'current' ? 1 : 3),
    past_days: boundedInteger(input.past_days, 0, 92, 0),
    start_date: optionalDate(input.start_date, 'start_date'),
    end_date: optionalDate(input.end_date, 'end_date'),
    current: normalizeVariableList(input.current ?? input.variables, CURRENT_SET, DEFAULT_CURRENT, 'current'),
    hourly: normalizeVariableList(input.hourly, HOURLY_SET, DEFAULT_HOURLY, 'hourly'),
    daily: normalizeVariableList(input.daily, DAILY_SET, DEFAULT_DAILY, 'daily'),
    air_quality_hourly: normalizeVariableList(
      input.air_quality_hourly,
      AIR_QUALITY_SET,
      DEFAULT_AIR_QUALITY,
      'air_quality_hourly',
    ),
    tilt: optionalNumber(input.tilt, 'tilt', -90, 90),
    azimuth: optionalNumber(input.azimuth, 'azimuth', -180, 180),
  }

  if (queryType !== 'geocode' && !hasCoordinates(location) && !location.name) {
    throw new Error('location or latitude/longitude is required.')
  }
  if (queryType === 'geocode' && !location.name) throw new Error('location is required for geocode.')
  if (queryType === 'history' && (!request.start_date || !request.end_date)) {
    throw new Error('start_date and end_date are required for history.')
  }
  if (request.start_date && request.end_date && request.start_date > request.end_date) {
    throw new Error('start_date must be earlier than or equal to end_date.')
  }

  return request
}

function normalizeLocation(input) {
  const latitude = optionalNumber(input.latitude, 'latitude', -90, 90)
  const longitude = optionalNumber(input.longitude, 'longitude', -180, 180)
  const name = String(input.location ?? '').trim()
  if ((latitude === null) !== (longitude === null)) {
    throw new Error('latitude and longitude must be provided together.')
  }
  return {
    name: name || null,
    latitude,
    longitude,
  }
}

function paramsForRequest(request, location) {
  const base = {
    latitude: location.latitude,
    longitude: location.longitude,
    timezone: request.timezone,
  }

  if (request.query_type === 'air_quality') {
    return {
      ...base,
      hourly: request.air_quality_hourly.join(','),
      ...(request.start_date ? { start_date: request.start_date } : {}),
      ...(request.end_date ? { end_date: request.end_date } : {}),
      ...(request.forecast_days ? { forecast_days: request.forecast_days } : {}),
    }
  }

  if (request.query_type === 'history') {
    return {
      ...base,
      hourly: request.hourly.join(','),
      daily: request.daily.join(','),
      start_date: request.start_date,
      end_date: request.end_date,
      ...(request.tilt !== null ? { tilt: request.tilt } : {}),
      ...(request.azimuth !== null ? { azimuth: request.azimuth } : {}),
    }
  }

  return {
    ...base,
    current: request.current.join(','),
    hourly: request.hourly.join(','),
    daily: request.daily.join(','),
    forecast_days: request.forecast_days,
    past_days: request.past_days,
    ...(request.start_date ? { start_date: request.start_date } : {}),
    ...(request.end_date ? { end_date: request.end_date } : {}),
    ...(request.tilt !== null ? { tilt: request.tilt } : {}),
    ...(request.azimuth !== null ? { azimuth: request.azimuth } : {}),
  }
}

function endpointForQueryType(queryType, settings) {
  if (queryType === 'history') {
    return {
      system: 'open_meteo_archive',
      baseUrl: settings.openMeteoArchiveBaseUrl,
      path: '/v1/archive',
    }
  }
  if (queryType === 'air_quality') {
    return {
      system: 'open_meteo_air_quality',
      baseUrl: settings.openMeteoAirQualityBaseUrl,
      path: '/v1/air-quality',
    }
  }
  return {
    system: 'open_meteo_forecast',
    baseUrl: settings.openMeteoForecastBaseUrl,
    path: '/v1/forecast',
  }
}

async function fetchJson({
  fetchImpl,
  baseUrl,
  endpointPath,
  params,
  apiKey,
  timeoutSeconds,
}) {
  if (!fetchImpl) {
    return {
      ok: false,
      errorCode: 'FetchUnavailable',
      errorText: 'fetch is not available in this runtime.',
    }
  }

  const url = new URL(endpointPath.replace(/^\//, ''), baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`)
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') continue
    url.searchParams.set(key, String(value))
  }
  if (apiKey) url.searchParams.set('apikey', apiKey)

  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), Math.max(1, timeoutSeconds ?? 15) * 1000)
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
    try {
      return {
        ok: true,
        url: url.toString(),
        json: text ? JSON.parse(text) : {},
      }
    } catch (error) {
      return {
        ok: false,
        statusCode: response.status,
        errorCode: error.name,
        errorText: text.slice(0, 1000),
      }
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

function requestError(response, request, endpoint, location) {
  return {
    status: 'error',
    message: response.statusCode
      ? `Open-Meteo returned HTTP ${response.statusCode}.`
      : 'Open-Meteo request failed.',
    data: {
      query_type: request.query_type,
      location,
      request,
    },
    error: {
      code: response.errorCode ?? `HTTP_${response.statusCode}`,
      detail: response.errorText,
    },
    source: source(endpoint),
    warnings: [],
  }
}

function compactOpenMeteoResult(raw) {
  return {
    latitude: raw.latitude,
    longitude: raw.longitude,
    generationtime_ms: raw.generationtime_ms,
    timezone: raw.timezone,
    timezone_abbreviation: raw.timezone_abbreviation,
    elevation: raw.elevation,
    current_units: raw.current_units,
    current: raw.current,
    hourly_units: raw.hourly_units,
    hourly: sliceSeries(raw.hourly, 24),
    daily_units: raw.daily_units,
    daily: sliceSeries(raw.daily, 16),
  }
}

function sliceSeries(series, maxRows) {
  if (!series || typeof series !== 'object') return series ?? null
  const result = {}
  for (const [key, value] of Object.entries(series)) {
    result[key] = Array.isArray(value) ? value.slice(0, maxRows) : value
  }
  return result
}

function normalizeVariableList(value, allowedSet, fallback, field) {
  const list = Array.isArray(value)
    ? value
    : String(value ?? '')
      .split(',')
      .map(item => item.trim())
      .filter(Boolean)
  const selected = list.length ? list : fallback
  const normalized = []
  for (const item of selected) {
    const text = String(item ?? '').trim()
    if (!allowedSet.has(text)) throw new Error(`unsupported ${field} variable: ${text}`)
    normalized.push(text)
  }
  return [...new Set(normalized)]
}

function optionalDate(value, field) {
  if (value === null || value === undefined || value === '') return null
  const text = String(value).trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) throw new Error(`${field} must be YYYY-MM-DD.`)
  return text
}

function optionalNumber(value, field, min, max) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  if (!Number.isFinite(number)) throw new Error(`${field} must be a finite number.`)
  if (number < min || number > max) throw new Error(`${field} must be between ${min} and ${max}.`)
  return number
}

function boundedInteger(value, min, max, fallback) {
  if (value === null || value === undefined || value === '') return fallback
  const number = Number(value)
  if (!Number.isInteger(number)) throw new Error(`value must be an integer.`)
  if (number < min || number > max) throw new Error(`value must be between ${min} and ${max}.`)
  return number
}

function normalizeLanguage(value) {
  const text = String(value ?? 'zh').trim() || 'zh'
  if (!/^[a-z]{2}$/i.test(text)) throw new Error('language must be a two-letter language code.')
  return text.toLowerCase()
}

function hasCoordinates(location) {
  return location.latitude !== null && location.longitude !== null
}

function source(endpoint) {
  return {
    system: endpoint.system,
    configured: true,
    base_url: endpoint.baseUrl,
    endpoint_path: endpoint.path,
  }
}
