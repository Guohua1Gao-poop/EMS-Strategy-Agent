export class InputProcessor {
  async process(input, session) {
    const request = normalizeRequest(input)
    const text = request.message
    const trimmed = text.trim()

    if (trimmed.startsWith('/')) {
      return this.processCommand(trimmed, session)
    }

    const allowAttachments = request.agentMode === 'thinking'
    const inlineAttachments = allowAttachments ? this.extractAttachments(text) : []
    const attachments = [
      ...inlineAttachments,
      ...request.attachmentIds.map(id => ({ raw: id, attachment_id: id })),
    ]
    return {
      shouldQuery: true,
      messages: [
        {
          role: 'user',
          content: text,
          metadata: {
            attachments,
            requestContext: request,
          },
        },
      ],
      normalizedInput: text,
      requestContext: request,
      commandResult: null,
    }
  }

  processCommand(commandText, session) {
    const [command, ...rest] = commandText.split(/\s+/)
    const args = rest.join(' ')

    if (command === '/help') {
      return {
        shouldQuery: false,
        messages: [],
        normalizedInput: commandText,
        commandResult:
          [
            'Commands:',
            '/help - show help',
            '/memory - show conversation message count',
            '/todos - show current todos',
            '/plan - show current plan',
            '/clear - clear conversation memory',
            '/exit - exit CLI',
          ].join('\n'),
      }
    }

    if (command === '/memory') {
      return {
        shouldQuery: false,
        messages: [],
        normalizedInput: commandText,
        commandResult: `messages=${session.messages.length}, session=${session.sessionId}`,
      }
    }

    if (command === '/todos') {
      return {
        shouldQuery: false,
        messages: [],
        normalizedInput: commandText,
        commandResult: JSON.stringify(session.todos, null, 2),
      }
    }

    if (command === '/plan') {
      return {
        shouldQuery: false,
        messages: [],
        normalizedInput: commandText,
        commandResult: session.plan ? JSON.stringify(session.plan, null, 2) : 'No plan',
      }
    }

    if (command === '/clear') {
      session.messages.length = 0
      session.todos = []
      session.plan = null
      return {
        shouldQuery: false,
        messages: [],
        normalizedInput: commandText,
        commandResult: 'Conversation memory cleared',
      }
    }

    return {
      shouldQuery: true,
      messages: [
        {
          role: 'user',
          content: args ? `${commandText}\n\nCommand was not handled locally.` : commandText,
          metadata: { unknownCommand: command },
        },
      ],
      normalizedInput: commandText,
      commandResult: null,
    }
  }

  extractAttachments(text) {
    const matches = [...text.matchAll(/@([^\s]+)/g)]
    return matches.map(match => ({
      raw: match[0],
      path: match[1],
    }))
  }
}

function normalizeRequest(input) {
  if (typeof input === 'string') {
    return {
      message: input,
      conversationId: null,
      history: [],
      userContext: {},
      siteScope: [],
      timeRange: null,
      dryRun: true,
      agentMode: 'simple',
      responseMode: 'auto',
      attachmentIds: [],
    }
  }

  const data = input && typeof input === 'object' ? input : { message: String(input ?? '') }
  const agentMode = data.agent_mode ?? data.agentMode ?? 'simple'
  const normalizedAgentMode = agentMode === 'thinking' ? 'thinking' : 'simple'
  const attachmentIds = Array.isArray(data.attachment_ids)
    ? data.attachment_ids
    : Array.isArray(data.attachmentIds)
      ? data.attachmentIds
      : []
  return {
    message: String(data.message ?? data.content ?? ''),
    conversationId: data.conversation_id ?? data.conversationId ?? null,
    history: Array.isArray(data.history) ? data.history : [],
    userContext: data.user_context ?? data.userContext ?? {},
    siteScope: data.site_scope ?? data.siteScope ?? [],
    timeRange: data.time_range ?? data.timeRange ?? null,
    dryRun: data.dry_run ?? data.dryRun ?? true,
    agentMode: normalizedAgentMode,
    responseMode: data.response_mode ?? data.responseMode ?? 'auto',
    attachmentIds: normalizedAgentMode === 'thinking' ? attachmentIds : [],
  }
}
