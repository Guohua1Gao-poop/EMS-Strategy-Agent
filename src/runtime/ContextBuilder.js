import { SessionStateExtractor } from './SessionStateExtractor.js'
import { ToolResultSummarizer } from './ToolResultSummarizer.js'

const DEFAULTS = {
  simpleRecentMessages: 6,
  thinkingRecentMessages: 12,
  maxToolSummaries: 8,
  maxToolSummaryChars: 1200,
  simpleMaxInputChars: 16000,
  thinkingMaxInputChars: 32000,
}

export class ContextBuilder {
  constructor(options = {}) {
    this.options = {
      simpleRecentMessages: positive(options.simpleRecentMessages, DEFAULTS.simpleRecentMessages),
      thinkingRecentMessages: positive(options.thinkingRecentMessages, DEFAULTS.thinkingRecentMessages),
      maxToolSummaries: positive(options.maxToolSummaries, DEFAULTS.maxToolSummaries),
      maxToolSummaryChars: positive(options.maxToolSummaryChars, DEFAULTS.maxToolSummaryChars),
      simpleMaxInputChars: positive(options.simpleMaxInputChars, DEFAULTS.simpleMaxInputChars),
      thinkingMaxInputChars: positive(options.thinkingMaxInputChars, DEFAULTS.thinkingMaxInputChars),
    }
    this.toolSummarizer = options.toolSummarizer ?? new ToolResultSummarizer({
      maxChars: this.options.maxToolSummaryChars,
    })
    this.stateExtractor = options.stateExtractor ?? new SessionStateExtractor()
  }

  buildModelMessages({ session, mode = 'simple', currentInput = '', currentTurn = 1 } = {}) {
    const rawMessages = Array.isArray(session?.messages) ? session.messages : []
    const recentLimit =
      mode === 'thinking' ? this.options.thinkingRecentMessages : this.options.simpleRecentMessages
    const maxInputChars =
      mode === 'thinking' ? this.options.thinkingMaxInputChars : this.options.simpleMaxInputChars

    const currentChainStart = findCurrentToolChainStart(rawMessages, currentInput)
    const historical = currentChainStart > 0 ? rawMessages.slice(0, currentChainStart) : []
    const currentChain = currentChainStart >= 0 ? rawMessages.slice(currentChainStart) : rawMessages

    const state = mergeStates(session?.state, this.stateExtractor.extract(session))
    const summaries = collectToolSummaries({
      messages: historical,
      toolSummarizer: this.toolSummarizer,
      maxSummaries: this.options.maxToolSummaries,
      maxChars: this.options.maxToolSummaryChars,
    })

    const modelMessages = []
    const contextSummary = buildContextSummary({ state, summaries, mode })
    if (contextSummary) {
      modelMessages.push({
        role: 'user',
        content: contextSummary,
        metadata: { synthetic: true, kind: 'context_summary' },
      })
    }

    modelMessages.push(...buildRecentDialog(historical, recentLimit))
    modelMessages.push(...formatCurrentChain(currentChain))

    return enforceBudget(modelMessages, maxInputChars, recentLimit)
  }
}

function collectToolSummaries({ messages, toolSummarizer, maxSummaries, maxChars }) {
  return messages
    .filter(message => message.role === 'tool')
    .slice(-maxSummaries)
    .map(message => ({
      toolName: message.toolName,
      success: message.success,
      summary: toolSummarizer.summarizeMessage(message, { maxChars }),
    }))
    .filter(item => item.summary)
}

function buildContextSummary({ state, summaries, mode }) {
  const lines = ['# Conversation Working Context']
  lines.push('This is a compact summary of previous turns. Full raw tool outputs are stored for audit but intentionally omitted from model input.')
  lines.push(`mode=${mode}`)
  if (state?.current_site_id) lines.push(`current_site_id=${state.current_site_id}`)
  if (state?.current_site_name) lines.push(`current_site_name=${state.current_site_name}`)
  if (state?.current_topic) lines.push(`current_topic=${state.current_topic}`)
  if (Array.isArray(state?.last_findings) && state.last_findings.length) {
    lines.push('last_findings:')
    for (const finding of state.last_findings.slice(-6)) lines.push(`- ${finding}`)
  }
  if (Array.isArray(state?.pending_checks) && state.pending_checks.length) {
    lines.push(`pending_checks=${state.pending_checks.slice(-6).join('; ')}`)
  }
  if (summaries.length) {
    lines.push('recent_tool_summaries:')
    for (const item of summaries) {
      lines.push(`- ${item.toolName}${item.success === false ? ' failed' : ''}: ${item.summary}`)
    }
  }
  return lines.length > 3 ? lines.join('\n') : ''
}

function buildRecentDialog(messages, limit) {
  const dialog = messages
    .filter(message => message.role === 'user' || message.role === 'assistant')
    .map(message => ({
      role: message.role,
      content: compactDialogContent(message.content),
      metadata: { synthetic: false },
    }))
    .filter(message => message.content)
    .slice(-limit)

  return dialog
}

function formatCurrentChain(messages) {
  return messages.map(message => {
    if (message.role === 'tool') {
      return {
        role: 'tool',
        content: String(message.content ?? ''),
        toolName: message.toolName,
        toolCallId: message.toolCallId,
        success: message.success,
        error: message.error,
      }
    }
    return {
      role: message.role,
      content: message.content,
      toolCalls: message.toolCalls ?? [],
    }
  })
}

function findCurrentToolChainStart(messages, currentInput) {
  const normalizedInput = String(currentInput ?? '').trim()
  if (normalizedInput) {
    const matchedIndex = findLastIndex(
      messages,
      message => message.role === 'user' && String(message.content ?? '').trim() === normalizedInput,
    )
    return matchedIndex >= 0 ? matchedIndex : messages.length
  }

  const last = messages.at(-1)
  if (last?.role === 'user') return messages.length - 1
  return messages.length
}

function enforceBudget(messages, maxChars, recentLimit) {
  let result = [...messages]
  while (estimatedChars(result) > maxChars && result.length > 1) {
    const removableDialogIndex = result.findIndex((message, index) => {
      if (index === 0 && message.metadata?.kind === 'context_summary') return false
      return message.role === 'user' || message.role === 'assistant'
    })
    if (removableDialogIndex >= 0 && result.length > recentLimit + 1) {
      result.splice(removableDialogIndex, 1)
      continue
    }

    const summary = result.find(message => message.metadata?.kind === 'context_summary')
    if (summary && summary.content.length > 2000) {
      summary.content = `${summary.content.slice(0, 1800)}\n...[context summary truncated]`
      continue
    }
    break
  }
  return result
}

function estimatedChars(messages) {
  return messages.reduce((total, message) => {
    const toolChars = Array.isArray(message.toolCalls)
      ? JSON.stringify(message.toolCalls).length
      : 0
    return total + String(message.content ?? '').length + toolChars
  }, 0)
}

function mergeStates(...states) {
  const result = {
    current_site_id: null,
    current_site_name: null,
    current_topic: null,
    last_findings: [],
    pending_checks: [],
  }
  for (const state of states) {
    if (!state || typeof state !== 'object') continue
    for (const key of ['current_site_id', 'current_site_name', 'current_topic']) {
      if (state[key]) result[key] = state[key]
    }
    if (Array.isArray(state.last_findings)) {
      result.last_findings = unique([...result.last_findings, ...state.last_findings]).slice(-8)
    }
    if (Array.isArray(state.pending_checks)) {
      result.pending_checks = unique([...result.pending_checks, ...state.pending_checks]).slice(-8)
    }
  }
  return result
}

function compactDialogContent(content) {
  const text = String(content ?? '').trim()
  if (text.length <= 1800) return text
  return `${text.slice(0, 1600)}\n...[previous answer truncated]`
}

function findLastIndex(items, predicate) {
  for (let index = items.length - 1; index >= 0; index--) {
    if (predicate(items[index], index)) return index
  }
  return -1
}

function unique(items) {
  return [...new Set(items.filter(Boolean))]
}

function positive(value, fallback) {
  const number = Number.parseInt(value, 10)
  return Number.isFinite(number) && number > 0 ? number : fallback
}
