export class OpenAIProvider {
  constructor({
    apiKey,
    baseUrl = 'https://api.openai.com/v1',
    model = 'gpt-4.1-mini',
    simpleModel,
    thinkingModel,
    fallbackModels = [],
    stream = true,
    retryMax = 3,
    retryBaseMs = 800,
    timeoutMs = 120000,
  } = {}) {
    this.name = 'openai'
    this.apiKey = apiKey
    this.baseUrl = baseUrl?.replace(/\/$/, '')
    this.model = model
    this.simpleModel = simpleModel
    this.thinkingModel = thinkingModel
    this.fallbackModels = normalizeModels(fallbackModels)
    this.stream = Boolean(stream)
    this.retryMax = positive(retryMax, 3)
    this.retryBaseMs = positive(retryBaseMs, 800)
    this.timeoutMs = positive(timeoutMs, 120000)
    this.lastDiagnostics = []
  }

  async chat({ systemPrompt, messages, tools, agentMode = 'simple' }) {
    if (!this.apiKey) {
      throw new Error('OPENAI_API_KEY is required when AGENT_PROVIDER=openai')
    }
    const primaryModel =
      agentMode === 'thinking'
        ? this.thinkingModel || this.model
        : this.simpleModel || this.model
    const modelMessages = toOpenAIMessages(systemPrompt, messages)
    const modelCandidates = uniqueModels([primaryModel, ...this.fallbackModels])
    const failures = []
    this.lastDiagnostics = []

    for (const model of modelCandidates) {
      const payload = {
        model,
        messages: modelMessages,
        tools,
        tool_choice: 'auto',
        stream: this.stream,
      }

      try {
        return await this.requestChatCompletion(payload)
      } catch (error) {
        failures.push({ model, error })
        this.lastDiagnostics.push({
          model,
          ok: false,
          error: publicErrorText(error),
        })
        if (!shouldTryNextModel(error) || model === modelCandidates.at(-1)) {
          throw combineModelErrors(failures)
        }
      }
    }

    throw combineModelErrors(failures)
  }

  async requestChatCompletion(payload) {
    let response = await fetchWithRetry(`${this.baseUrl}/chat/completions`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${this.apiKey}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    }, {
      retryMax: this.retryMax,
      retryBaseMs: this.retryBaseMs,
      retryGatewayBadResponse: !payload.stream,
      timeoutMs: this.timeoutMs,
    })

    if (!response.ok) {
      const streamErrorText = await response.text()
      if (shouldFallbackToNonStreaming(response.status, streamErrorText, payload)) {
        const fallbackPayload = { ...payload, stream: false }
        response = await fetchWithRetry(`${this.baseUrl}/chat/completions`, {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${this.apiKey}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify(fallbackPayload),
        }, {
          retryMax: this.retryMax,
          retryBaseMs: this.retryBaseMs,
          retryGatewayBadResponse: true,
          timeoutMs: this.timeoutMs,
        })

        if (!response.ok) {
          throw apiError(response.status, await response.text())
        }
      } else {
        throw apiError(response.status, streamErrorText)
      }
    }

    const data = await parseOpenAICompatibleResponse(response)
    const message = data.choices?.[0]?.message ?? {}
    return {
      content: message.content ?? '',
      model: payload.model,
      toolCalls: (message.tool_calls ?? []).map(call => ({
        id: call.id,
        name: call.function?.name,
        input: safeJsonParse(call.function?.arguments ?? '{}'),
      })),
    }
  }
}

function apiError(status, text) {
  const error = new Error(`OpenAI-compatible API error ${status}: ${text}`)
  error.status = status
  error.retryable = isRetryableStatus(status) || isGatewayBadResponseError(text)
  return error
}

function shouldTryNextModel(error) {
  if (!error) return false
  if (error.name === 'AbortError') return true
  if (error.retryable === true) return true
  const status = Number(error.status)
  if ([401, 403, 404].includes(status)) return false
  if (isRetryableStatus(status)) return true
  return /fetch failed|network|timeout|bad_response_status_code|openai_error/i.test(String(error.message ?? ''))
}

function combineModelErrors(failures) {
  const last = failures.at(-1)?.error
  const models = failures.map(item => item.model).filter(Boolean).join(', ')
  const message = last?.message ?? 'model request failed'
  const error = new Error(models ? `${message} (models attempted: ${models})` : message)
  error.status = last?.status
  error.retryable = last?.retryable
  return error
}

function publicErrorText(error) {
  return String(error?.message ?? error ?? '').replace(/\s+/g, ' ').slice(0, 240)
}

function shouldFallbackToNonStreaming(status, errorText, payload) {
  if (!payload?.stream) return false
  if (status !== 400) return false
  return isGatewayBadResponseError(errorText)
}

function isGatewayBadResponseError(errorText) {
  return /bad_response_status_code|openai_error/i.test(String(errorText ?? ''))
}

async function parseOpenAICompatibleResponse(response) {
  const text = await response.text()
  const trimmed = text.trimStart()
  if (response.headers.get('content-type')?.includes('text/event-stream') || trimmed.startsWith('data:')) {
    return parseStreamingChatCompletion(text)
  }
  return JSON.parse(text)
}

function parseStreamingChatCompletion(text) {
  const content = []
  const toolCalls = new Map()

  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line || line.startsWith(':')) continue
    if (!line.startsWith('data:')) continue

    const payload = line.slice(5).trim()
    if (!payload || payload === '[DONE]') continue

    const chunk = safeJsonParse(payload)
    const choice = chunk.choices?.[0]
    const delta = choice?.delta ?? choice?.message ?? {}
    appendContent(content, delta.content)

    for (const call of delta.tool_calls ?? []) {
      const index = call.index ?? toolCalls.size
      const current = toolCalls.get(index) ?? {
        id: call.id,
        type: call.type ?? 'function',
        function: { name: '', arguments: '' },
      }
      current.id = call.id ?? current.id
      current.type = call.type ?? current.type
      current.function.name += call.function?.name ?? ''
      current.function.arguments += call.function?.arguments ?? ''
      toolCalls.set(index, current)
    }
  }

  return {
    choices: [
      {
        message: {
          content: content.join(''),
          tool_calls: [...toolCalls.values()],
        },
      },
    ],
  }
}

function appendContent(parts, value) {
  if (!value) return
  if (typeof value === 'string') {
    parts.push(value)
    return
  }
  if (Array.isArray(value)) {
    for (const item of value) {
      if (typeof item === 'string') parts.push(item)
      else if (item?.text) parts.push(item.text)
    }
  }
}

function toOpenAIMessages(systemPrompt, messages) {
  const result = [{ role: 'system', content: systemPrompt }]
  for (const message of messages) {
    if (message.role === 'tool') {
      result.push({
        role: 'tool',
        tool_call_id: message.toolCallId,
        content: message.content,
      })
    } else if (message.role === 'assistant') {
      const assistant = {
        role: 'assistant',
        content: message.content || null,
      }
      if (message.toolCalls?.length) {
        assistant.tool_calls = message.toolCalls.map(call => ({
          id: call.id,
          type: 'function',
          function: {
            name: call.name,
            arguments: JSON.stringify(call.input ?? {}),
          },
        }))
      }
      result.push(assistant)
    } else {
      result.push({
        role: 'user',
        content: message.content,
      })
    }
  }
  return result
}

function safeJsonParse(text) {
  try {
    return JSON.parse(text)
  } catch {
    return {}
  }
}

async function fetchWithRetry(url, init, {
  retryMax,
  retryBaseMs,
  retryGatewayBadResponse = false,
  timeoutMs = 120000,
}) {
  let lastResponse = null
  let lastError = null
  for (let attempt = 1; attempt <= retryMax; attempt++) {
    let response
    try {
      response = await fetchWithTimeout(url, init, timeoutMs)
    } catch (error) {
      lastError = error
      if (attempt === retryMax) throw error
      await sleep(backoffMs(retryBaseMs, attempt))
      continue
    }

    if (!isRetryableStatus(response.status) && !retryGatewayBadResponse) return response
    if (attempt === retryMax) return response

    if (retryGatewayBadResponse && response.status === 400) {
      const text = await response.text()
      if (!isGatewayBadResponseError(text)) return responseFromText(response, text)
      await sleep(backoffMs(retryBaseMs, attempt))
      continue
    }

    if (!isRetryableStatus(response.status)) return response
    lastResponse = response
    await drainResponse(response)
    await sleep(backoffMs(retryBaseMs, attempt))
  }
  if (lastError) throw lastError
  return lastResponse
}

async function fetchWithTimeout(url, init, timeoutMs) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, {
      ...init,
      signal: init?.signal ?? controller.signal,
    })
  } finally {
    clearTimeout(timeout)
  }
}

function isRetryableStatus(status) {
  return [408, 409, 429, 500, 502, 503, 504].includes(status)
}

function responseFromText(response, text) {
  return new Response(text, {
    status: response.status,
    statusText: response.statusText,
    headers: response.headers,
  })
}

async function drainResponse(response) {
  try {
    await response.text()
  } catch {
    // Ignore drain errors before retrying.
  }
}

function backoffMs(baseMs, attempt) {
  const jitter = Math.floor(Math.random() * Math.max(100, baseMs))
  return baseMs * (2 ** (attempt - 1)) + jitter
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

function positive(value, fallback) {
  const number = Number.parseInt(value, 10)
  return Number.isFinite(number) && number > 0 ? number : fallback
}

function normalizeModels(value) {
  if (Array.isArray(value)) return value.map(item => String(item).trim()).filter(Boolean)
  return String(value ?? '')
    .split(',')
    .map(item => item.trim())
    .filter(Boolean)
}

function uniqueModels(models) {
  return [...new Set(models.map(item => String(item ?? '').trim()).filter(Boolean))]
}
