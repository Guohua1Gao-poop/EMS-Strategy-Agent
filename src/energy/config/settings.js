import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

let loadedEnv = false

export function loadEnvFile(path = resolve(process.cwd(), '.env')) {
  if (loadedEnv) return
  loadedEnv = true
  if (!existsSync(path)) return

  const text = readFileSync(path, 'utf8')
  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('#')) continue
    const index = trimmed.indexOf('=')
    if (index <= 0) continue
    const key = trimmed.slice(0, index).trim()
    let value = trimmed.slice(index + 1).trim()
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1)
    }
    if (!(key in process.env)) process.env[key] = value
  }
}

export function getEnergySettings() {
  loadEnvFile()
  const defaultToolkitDir = resolve(process.cwd(), '..', '储能系统云端数据访问')
  const toolkitDir = env('CLOUD_DB_TOOLKIT_DIR', defaultToolkitDir)
  return {
    llmProvider: env('LLM_PROVIDER', env('AGENT_PROVIDER', 'mock')),
    simpleModel: env('SIMPLE_LLM_MODEL', ''),
    thinkingModel: env('THINKING_LLM_MODEL', ''),
    fallbackModels: csvEnv('LLM_FALLBACK_MODELS', env('OPENAI_FALLBACK_MODELS', '')),
    openaiStream: boolEnv('OPENAI_STREAM', boolEnv('LLM_STREAM', true)),
    maxTurns: intEnv('AGENT_MAX_TURNS', intEnv('MAX_TOOL_ROUNDS', 12)),
    simpleMaxTurns: intEnv('SIMPLE_MAX_TOOL_ROUNDS', 3),
    thinkingMaxTurns: intEnv('THINKING_MAX_TOOL_ROUNDS', 10),
    allowWriteTools: boolEnv('ALLOW_WRITE_TOOLS', false),
    defaultTimezone: env('DEFAULT_TIMEZONE', 'Asia/Shanghai'),
    attachmentStorageDir: env('ATTACHMENT_STORAGE_DIR', 'var/attachments'),
    attachmentMaxBytes: intEnv('ATTACHMENT_MAX_BYTES', 20 * 1024 * 1024),
    attachmentChunkChars: intEnv('ATTACHMENT_CHUNK_CHARS', 1200),
    attachmentContextTopK: intEnv('ATTACHMENT_CONTEXT_TOP_K', 8),
    attachmentOcrCommand: env('ATTACHMENT_OCR_COMMAND', ''),
    attachmentOcrTimeoutMs: intEnv('ATTACHMENT_OCR_TIMEOUT_MS', 60000),
    simpleAttachmentContextTopK: intEnv('SIMPLE_ATTACHMENT_CONTEXT_TOP_K', 3),
    thinkingAttachmentContextTopK: intEnv('THINKING_ATTACHMENT_CONTEXT_TOP_K', 8),
    simpleRagTopK: intEnv('SIMPLE_RAG_TOP_K', 3),
    thinkingRagTopK: intEnv('THINKING_RAG_TOP_K', 8),
    context: {
      simpleRecentMessages: intEnv('CONTEXT_SIMPLE_RECENT_MESSAGES', 6),
      thinkingRecentMessages: intEnv('CONTEXT_THINKING_RECENT_MESSAGES', 12),
      maxToolSummaries: intEnv('CONTEXT_MAX_TOOL_SUMMARIES', 8),
      maxToolSummaryChars: intEnv('CONTEXT_MAX_TOOL_SUMMARY_CHARS', 1200),
      simpleMaxInputChars: intEnv('CONTEXT_MAX_MODEL_INPUT_CHARS_SIMPLE', 16000),
      thinkingMaxInputChars: intEnv('CONTEXT_MAX_MODEL_INPUT_CHARS_THINKING', 32000),
    },
    llmRetryMax: intEnv('LLM_RETRY_MAX', 3),
    llmRetryBaseMs: intEnv('LLM_RETRY_BASE_MS', 800),
    llmRequestTimeoutMs: intEnv('LLM_REQUEST_TIMEOUT_MS', 120000),
    publicApiKey: env('PUBLIC_API_KEY', ''),
    corsAllowedOrigins: env('CORS_ALLOWED_ORIGINS', ''),
    apiHost: env('AGENT_API_HOST', '0.0.0.0'),
    apiPort: intEnv('AGENT_API_PORT', 8000),
    cloudDbToolkitDir: resolve(toolkitDir),
    cloudDbToolkitConfigPath: resolve(
      env('CLOUD_DB_TOOLKIT_CONFIG_PATH', resolve(toolkitDir, 'toolkit_config.json')),
    ),
    pythonExecutable: env('PYTHON_EXECUTABLE', env('PYTHON', 'python')),
    ragApiBaseUrl: env('RAG_API_BASE_URL', 'http://127.0.0.1:8001'),
    ragApiTimeoutSeconds: numberEnv('RAG_API_TIMEOUT_SECONDS', 90),
    forecastServiceBaseUrl: env('FORECAST_SERVICE_BASE_URL', ''),
    forecastServiceApiKey: env('FORECAST_SERVICE_API_KEY', ''),
    forecastServiceTimeoutSeconds: numberEnv('FORECAST_SERVICE_TIMEOUT_SECONDS', 30),
    forecastServiceEndpointPath: env('FORECAST_SERVICE_ENDPOINT_PATH', '/forecast/query'),
    openMeteoForecastBaseUrl: env('OPEN_METEO_FORECAST_BASE_URL', 'https://api.open-meteo.com'),
    openMeteoGeocodingBaseUrl: env('OPEN_METEO_GEOCODING_BASE_URL', 'https://geocoding-api.open-meteo.com'),
    openMeteoArchiveBaseUrl: env('OPEN_METEO_ARCHIVE_BASE_URL', 'https://archive-api.open-meteo.com'),
    openMeteoAirQualityBaseUrl: env('OPEN_METEO_AIR_QUALITY_BASE_URL', 'https://air-quality-api.open-meteo.com'),
    openMeteoTimeoutSeconds: numberEnv('OPEN_METEO_TIMEOUT_SECONDS', 15),
    openMeteoApiKey: env('OPEN_METEO_API_KEY', ''),
    entsoeSecurityToken: env('ENTSOE_SECURITY_TOKEN', ''),
    entsoeApiBaseUrl: env('ENTSOE_API_BASE_URL', 'https://web-api.tp.entsoe.eu/api'),
    entsoeTimeoutSeconds: numberEnv('ENTSOE_TIMEOUT_SECONDS', 30),
    entsoeDefaultArea: env('ENTSOE_DEFAULT_AREA', 'DE_LU'),
    entsoeCacheTtlSeconds: numberEnv('ENTSOE_CACHE_TTL_SECONDS', 600),
    entsoeMaxAreasPerQuery: intEnv('ENTSOE_MAX_AREAS_PER_QUERY', 8),
    workflowServiceBaseUrl: env('WORKFLOW_SERVICE_BASE_URL', ''),
    workflowServiceApiKey: env('WORKFLOW_SERVICE_API_KEY', ''),
    workflowServiceTimeoutSeconds: numberEnv('WORKFLOW_SERVICE_TIMEOUT_SECONDS', 30),
    workflowServiceEndpointPath: env('WORKFLOW_SERVICE_ENDPOINT_PATH', '/workflow/action'),
    controlApprovalServiceBaseUrl: env('CONTROL_APPROVAL_SERVICE_BASE_URL', ''),
    controlApprovalServiceApiKey: env('CONTROL_APPROVAL_SERVICE_API_KEY', ''),
    controlApprovalServiceTimeoutSeconds: numberEnv('CONTROL_APPROVAL_SERVICE_TIMEOUT_SECONDS', 30),
    controlApprovalServiceEndpointPath: env('CONTROL_APPROVAL_SERVICE_ENDPOINT_PATH', '/control/approval'),
  }
}

export function modeProfile(settings, agentMode = 'simple') {
  if (agentMode === 'thinking') {
    return {
      agentMode: 'thinking',
      responseMode: 'auto',
      maxTurns: positive(settings.thinkingMaxTurns, settings.maxTurns),
      attachmentContextTopK: positive(
        settings.thinkingAttachmentContextTopK,
        settings.attachmentContextTopK,
      ),
      ragTopK: positive(settings.thinkingRagTopK, 8),
    }
  }

  return {
    agentMode: 'simple',
    responseMode: 'chat',
    maxTurns: positive(settings.simpleMaxTurns, 3),
    attachmentContextTopK: positive(settings.simpleAttachmentContextTopK, 3),
    ragTopK: positive(settings.simpleRagTopK, 3),
  }
}

function env(key, fallback) {
  const value = process.env[key]
  return value === undefined || value === '' ? fallback : value
}

function intEnv(key, fallback) {
  const parsed = Number.parseInt(process.env[key] ?? '', 10)
  return Number.isFinite(parsed) ? parsed : fallback
}

function numberEnv(key, fallback) {
  const parsed = Number.parseFloat(process.env[key] ?? '')
  return Number.isFinite(parsed) ? parsed : fallback
}

function boolEnv(key, fallback) {
  const value = process.env[key]
  if (value === undefined || value === '') return fallback
  return ['1', 'true', 'yes', 'on'].includes(String(value).toLowerCase())
}

function csvEnv(key, fallback) {
  return String(env(key, fallback) ?? '')
    .split(',')
    .map(item => item.trim())
    .filter(Boolean)
}

function positive(value, fallback) {
  const parsed = Number.parseInt(value, 10)
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback
}
