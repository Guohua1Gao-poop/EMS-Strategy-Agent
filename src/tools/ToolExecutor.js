import { randomUUID } from 'node:crypto'

export class ToolExecutor {
  constructor({ registry, permissionPolicy, hooks = {} }) {
    this.registry = registry
    this.permissionPolicy = permissionPolicy
    this.hooks = {
      preToolUse: hooks.preToolUse ?? [],
      postToolUse: hooks.postToolUse ?? [],
    }
  }

  async execute(toolCall, context) {
    const toolName = toolCall.name
    const toolCallId = toolCall.id ?? randomUUID()
    const tool = this.registry.get(toolName)

    if (!tool) {
      return this.errorResult({
        toolCall,
        toolCallId,
        toolName,
        input: toolCall.input,
        error: `No such tool available: ${toolName}`,
      })
    }

    const input = toolCall.input ?? {}
    const validation = this.validate(tool, input)
    if (!validation.ok) {
      return this.errorResult({
        toolCall,
        toolCallId,
        toolName,
        input,
        error: validation.error,
      })
    }

    const permission = await this.permissionPolicy.canUse(tool, input, context)
    if (permission.behavior !== 'allow') {
      return this.errorResult({
        toolCall,
        toolCallId,
        toolName,
        input,
        error: permission.reason ?? `Permission denied for ${toolName}`,
        metadata: {
          riskLevel: permission.riskLevel,
          requiresApproval: permission.requiresApproval,
          status: 'blocked',
        },
      })
    }

    try {
      for (const hook of this.hooks.preToolUse) {
        await hook({ tool, input, context, toolCallId })
      }

      const startedAt = Date.now()
      const raw = await tool.execute(input, context)
      const durationMs = Date.now() - startedAt
      const content = tool.mapResult ? tool.mapResult(raw) : stringifyToolOutput(raw)
      const success = toolResultSuccess(raw)

      const result = {
        type: 'tool_result',
        toolCallId,
        toolName,
        input,
        success,
        content,
        raw,
        durationMs,
      }

      for (const hook of this.hooks.postToolUse) {
        await hook({ tool, input, result, context, toolCallId })
      }

      return result
    } catch (error) {
      return this.errorResult({
        toolCall,
        toolCallId,
        toolName,
        input,
        error: error instanceof Error ? error.message : String(error),
      })
    }
  }

  validate(tool, input) {
    const schema = tool.inputSchema ?? { type: 'object' }
    if (schema.type === 'object') {
      const required = schema.required ?? []
      for (const key of required) {
        if (!(key in input)) return { ok: false, error: `Missing required field: ${key}` }
      }

      const properties = schema.properties ?? {}
      for (const [key, value] of Object.entries(input)) {
        if (!properties[key] && schema.additionalProperties === false) {
          return { ok: false, error: `Unknown input field: ${key}` }
        }
        const expected = properties[key]?.type
        if (expected && !matchesJsonType(value, expected)) {
          return {
            ok: false,
            error: `Invalid type for ${key}: expected ${expected}, got ${Array.isArray(value) ? 'array' : typeof value}`,
          }
        }
      }
    }
    return { ok: true }
  }

  errorResult({ toolCallId, toolName, input, error, metadata = {} }) {
    return {
      type: 'tool_result',
      toolCallId,
      toolName,
      input,
      success: false,
      content: `<tool_use_error>${error}</tool_use_error>`,
      error,
      raw: metadata.status
        ? {
            status: metadata.status,
            message: error,
            risk_level: metadata.riskLevel,
            requires_approval: metadata.requiresApproval,
            data: null,
          }
        : undefined,
      metadata,
    }
  }
}

function matchesJsonType(value, expected) {
  if (Array.isArray(expected)) return expected.some(type => matchesJsonType(value, type))
  if (expected === 'array') return Array.isArray(value)
  if (expected === 'null') return value === null
  if (expected === 'integer') return Number.isInteger(value)
  return typeof value === expected
}

function stringifyToolOutput(value) {
  if (typeof value === 'string') return value
  return JSON.stringify(value, null, 2)
}

function toolResultSuccess(raw) {
  const status = typeof raw === 'object' && raw ? raw.status : null
  if (!status) return true
  return ![
    'invalid_argument',
    'permission_denied',
    'timeout',
    'error',
    'blocked',
    'unknown_tool',
  ].includes(status)
}
