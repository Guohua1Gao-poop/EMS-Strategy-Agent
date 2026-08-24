import { invalidArgument, postJson, validateIsoRange } from './shared.js'
import { normalizeToolTimeRange } from '../../time/requestTimeRange.js'

const ALLOWED_TYPES = new Set(['price', 'weather', 'load', 'renewable_generation'])
const DEFAULT_UNITS = {
  price: 'currency/MWh',
  weather: 'mixed',
  load: 'kW',
  renewable_generation: 'kW',
}

export class ForecastProvider {
  constructor(settings) {
    this.settings = settings
  }

  async query({ forecast_type: forecastType, site_id: siteId, start, end }, context = null) {
    let request
    try {
      request = buildRequest({
        forecastType,
        siteId,
        start,
        end,
        timezone: this.settings.defaultTimezone,
        context,
      })
    } catch (error) {
      return invalidArgument(error.message)
    }

    if (!this.settings.forecastServiceBaseUrl) {
      return {
        status: 'not_configured',
        message: 'forecast_query interface is ready, but forecast service is not configured.',
        data: {
          ...request,
          points: [],
          model: null,
          raw: null,
        },
        source: source(this.settings, false),
        warnings: ['未配置真实预测服务，不能提供预测数据。'],
      }
    }

    const response = await postJson({
      baseUrl: this.settings.forecastServiceBaseUrl,
      endpointPath: this.settings.forecastServiceEndpointPath,
      apiKey: this.settings.forecastServiceApiKey,
      timeoutSeconds: this.settings.forecastServiceTimeoutSeconds,
      body: request,
    })
    if (!response.ok) {
      return {
        status: 'error',
        message: response.statusCode
          ? `Forecast service returned HTTP ${response.statusCode}.`
          : 'Forecast service request failed.',
        data: request,
        error: {
          code: response.errorCode ?? `HTTP_${response.statusCode}`,
          detail: response.errorText,
        },
        source: source(this.settings, true),
        warnings: [],
      }
    }

    const raw = response.json
    const rawData = raw.data && typeof raw.data === 'object' ? raw.data : raw
    return {
      status: 'ok',
      message: 'forecast query succeeded',
      data: {
        ...request,
        unit: rawData.unit ?? request.unit,
        points: rawData.points ?? rawData.records ?? [],
        model: rawData.model ?? {
          name: rawData.model_name,
          version: rawData.model_version,
          generated_at: rawData.generated_at,
        },
        raw,
      },
      source: source(this.settings, true),
      warnings: [],
    }
  }
}

function buildRequest({ forecastType, siteId, start, end, timezone = 'Asia/Shanghai', context = null }) {
  const normalizedType = String(forecastType ?? '').trim()
  if (!normalizedType) throw new Error('forecast_type is required.')
  if (!ALLOWED_TYPES.has(normalizedType)) throw new Error(`unsupported forecast_type: ${normalizedType}`)

  const normalizedSiteId = String(siteId ?? '').trim()
  if (!normalizedSiteId) throw new Error('site_id is required.')
  const normalizedRange = normalizeToolTimeRange({ start, end, timezone, context })
  const startText = String(normalizedRange.start ?? '').trim()
  const endText = String(normalizedRange.end ?? '').trim()
  if (!startText || !endText) throw new Error('start and end are required for forecast_query.')
  validateIsoRange(startText, endText)
  const windowDays = (Date.parse(endText) - Date.parse(startText)) / 86400000
  if (windowDays > 14) throw new Error('forecast time window must be <= 14 days.')

  return {
    forecast_type: normalizedType,
    site_id: normalizedSiteId,
    start: startText,
    end: endText,
    unit: DEFAULT_UNITS[normalizedType],
    time_correction: normalizedRange.correction ?? null,
  }
}

function source(settings, configured) {
  return {
    system: 'forecast_service',
    configured,
    base_url: settings.forecastServiceBaseUrl || null,
    endpoint_path: settings.forecastServiceEndpointPath,
  }
}
