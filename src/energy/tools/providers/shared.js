import { existsSync } from 'node:fs'
import { spawn } from 'node:child_process'

export function invalidArgument(message, extra = {}) {
  return {
    status: 'invalid_argument',
    message,
    data: null,
    error: {
      code: 'InvalidArgument',
      detail: message,
    },
    warnings: [],
    ...extra,
  }
}

export function notConfigured(toolName, message, data = {}) {
  return {
    status: 'not_configured',
    message,
    data,
    source: {
      system: toolName,
      configured: false,
    },
    warnings: ['真实外部服务未配置，当前未返回实际业务执行结果。'],
  }
}

export function requireText(payload, field, { maxLength } = {}) {
  const value = String(payload?.[field] ?? '').trim()
  if (!value) throw new Error(`${field} is required.`)
  if (maxLength && value.length > maxLength) {
    throw new Error(`${field} must be ${maxLength} characters or fewer.`)
  }
  payload[field] = value
  return value
}

export function optionalText(payload, field, { maxLength } = {}) {
  if (!(field in payload) || payload[field] === null || payload[field] === undefined) return null
  const value = String(payload[field]).trim()
  if (maxLength && value.length > maxLength) {
    throw new Error(`${field} must be ${maxLength} characters or fewer.`)
  }
  payload[field] = value
  return value || null
}

export function ensureObject(value, name) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`${name} must be an object.`)
  }
  return value
}

export function validateIsoRange(start, end) {
  const startTime = Date.parse(String(start).replace('Z', '+00:00'))
  const endTime = Date.parse(String(end).replace('Z', '+00:00'))
  if (!Number.isFinite(startTime) || !Number.isFinite(endTime)) {
    throw new Error('start and end must be ISO-8601 datetime strings.')
  }
  if (startTime >= endTime) throw new Error('start must be earlier than end.')
}

export async function postJson({ baseUrl, endpointPath, apiKey, timeoutSeconds, body, headers = {} }) {
  const url = new URL(endpointPath.replace(/^\//, ''), baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`)
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), Math.max(1, timeoutSeconds) * 1000)
  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
        ...headers,
      },
      body: JSON.stringify(body),
      signal: controller.signal,
    })
    const text = await response.text()
    if (!response.ok) {
      return {
        ok: false,
        statusCode: response.status,
        errorText: text.slice(0, 1000),
      }
    }
    try {
      return { ok: true, json: text ? JSON.parse(text) : {} }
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

export async function callPythonToolkit({ settings, toolName, args, requestIdPrefix }) {
  if (!existsSync(settings.cloudDbToolkitDir)) {
    return toolkitUnavailable(
      toolName,
      args,
      `DataQueryToolkit directory not found: ${settings.cloudDbToolkitDir}`,
      settings,
    )
  }
  if (!existsSync(settings.cloudDbToolkitConfigPath)) {
    return toolkitUnavailable(
      toolName,
      args,
      `DataQueryToolkit config not found: ${settings.cloudDbToolkitConfigPath}`,
      settings,
    )
  }

  const script = `
import json, sys, uuid
sys.path.insert(0, ${JSON.stringify(settings.cloudDbToolkitDir)})
from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit
payload = json.loads(sys.stdin.read())
toolkit = DataQueryToolkit(load_config(${JSON.stringify(settings.cloudDbToolkitConfigPath)}))
request = ToolRequest(tool=payload["tool"], args=payload["args"], request_id=payload.get("request_id") or str(uuid.uuid4()))
print(json.dumps(toolkit.handle(request).to_dict(), ensure_ascii=False, default=str))
`
  const payload = {
    tool: toolName,
    args,
    request_id: `${requestIdPrefix}-${Date.now()}`,
  }

  const result = await runPython(settings.pythonExecutable, ['-c', script], JSON.stringify(payload))
  if (!result.ok) {
    return {
      status: 'error',
      message: 'DataQueryToolkit 调用失败。',
      data: null,
      error: {
        code: result.errorCode,
        detail: result.errorText,
      },
      source: toolkitSource(settings, toolName, args.metric),
    }
  }

  let response
  try {
    response = JSON.parse(result.stdout)
  } catch (error) {
    return {
      status: 'error',
      message: 'DataQueryToolkit returned non-JSON response.',
      data: null,
      error: {
        code: error.name,
        detail: result.stdout.slice(0, 1000),
      },
      source: toolkitSource(settings, toolName, args.metric),
    }
  }

  if (!response.ok) {
    const error = response.error ?? {}
    return {
      status: 'error',
      message: error.message ?? 'DataQueryToolkit query failed.',
      data: null,
      error: {
        code: error.code ?? 'ToolkitError',
        detail: error.message,
      },
      meta: response.meta ?? {},
      source: toolkitSource(settings, toolName, args.metric),
    }
  }

  return {
    status: 'ok',
    message: 'DataQueryToolkit query succeeded',
    data: response.data,
    meta: response.meta ?? {},
    source: toolkitSource(settings, toolName, args.metric),
  }
}

export function toolkitSource(settings, tool, metric, database = undefined, table = undefined) {
  return {
    system: 'DataQueryToolkit',
    tool,
    metric,
    source: 'tdengine_http',
    database,
    table,
    config_path: settings.cloudDbToolkitConfigPath,
  }
}

function toolkitUnavailable(toolName, args, detail, settings) {
  return {
    status: 'not_configured',
    message: 'DataQueryToolkit is not configured for this V8 runtime.',
    data: {
      toolkit_tool: toolName,
      toolkit_args: args,
    },
    error: {
      code: 'ToolkitNotConfigured',
      detail,
    },
    source: toolkitSource(settings, toolName, args.metric),
    warnings: ['未找到 DataQueryToolkit，无法查询真实业务/时序数据。'],
  }
}

function runPython(executable, args, stdin) {
  return new Promise(resolve => {
    const child = spawn(executable, args, {
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    })
    let stdout = ''
    let stderr = ''
    child.stdout.on('data', chunk => {
      stdout += chunk
    })
    child.stderr.on('data', chunk => {
      stderr += chunk
    })
    child.on('error', error => {
      resolve({
        ok: false,
        errorCode: error.name,
        errorText: error.message,
      })
    })
    child.on('close', code => {
      if (code === 0) {
        resolve({ ok: true, stdout })
      } else {
        resolve({
          ok: false,
          errorCode: `PYTHON_EXIT_${code}`,
          errorText: stderr || stdout,
        })
      }
    })
    child.stdin.end(stdin)
  })
}
