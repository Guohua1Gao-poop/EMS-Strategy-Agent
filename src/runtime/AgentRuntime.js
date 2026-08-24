export class AgentRuntime {
  constructor({
    session,
    registry,
    provider,
    inputProcessor,
    promptBuilder,
    intentParser,
    planner,
    replanner,
    finalizer,
    orchestrator,
    attachmentService,
    contextBuilder,
    sessionStateExtractor,
    toolResultSummarizer,
    attachmentContextTopK = 8,
    maxTurns = 12,
  }) {
    this.session = session
    this.registry = registry
    this.provider = provider
    this.inputProcessor = inputProcessor
    this.promptBuilder = promptBuilder
    this.intentParser = intentParser
    this.planner = planner
    this.replanner = replanner
    this.finalizer = finalizer
    this.orchestrator = orchestrator
    this.attachmentService = attachmentService
    this.contextBuilder = contextBuilder
    this.sessionStateExtractor = sessionStateExtractor
    this.toolResultSummarizer = toolResultSummarizer
    this.attachmentContextTopK = attachmentContextTopK
    this.maxTurns = maxTurns
  }

  async *run(input) {
    const processed = await this.inputProcessor.process(input, this.session)
    if (!processed.shouldQuery) {
      yield { type: 'command', output: processed.commandResult }
      return
    }

    for (const message of processed.messages) {
      await this.session.addMessage(message)
    }

    const userInput = processed.normalizedInput
    const requestContext = processed.requestContext ?? {}
    if (
      this.attachmentService &&
      requestContext.agentMode === 'thinking' &&
      requestContext.attachmentIds?.length
    ) {
      const topK = requestContext.attachmentContextTopK ?? this.attachmentContextTopK
      requestContext.attachmentReferences = await this.attachmentService.retrieve({
        attachmentIds: requestContext.attachmentIds,
        query: userInput,
        topK,
      })
      requestContext.attachmentContext = this.attachmentService.formatContext(
        requestContext.attachmentReferences,
      )
      yield {
        type: 'attachment_references',
        references: requestContext.attachmentReferences,
      }
    }
    const intent = this.intentParser.parse(userInput, this.session)
    yield { type: 'intent', intent }

    const plan = this.planner.createPlan(intent, this.session)
    yield { type: 'plan', plan }

    const boundaryResponse = createBoundaryResponse({
      input: userInput,
      session: this.session,
      requestContext,
      sessionStateExtractor: this.sessionStateExtractor,
    })
    if (boundaryResponse) {
      const assistantMessage = { content: boundaryResponse.content, toolCalls: [] }
      await this.session.addAssistant(
        assistantMessage.content,
        assistantMessage.toolCalls,
        {
          turn: 0,
          provider: 'runtime_guard',
        },
      )
      yield { type: 'assistant', message: assistantMessage, turn: 0 }
      const output = this.finalizer.finalize({
        assistantMessage,
        session: this.session,
        terminalReason: 'completed',
      })
      await this.session.snapshot()
      yield { type: 'final', output, reason: 'completed' }
      return
    }

    let lastAssistant = null
    let lastReplan = null

    for (let turn = 1; turn <= this.maxTurns; turn++) {
      this.session.usage.turns = turn
      const modelTools = selectModelVisibleTools({
        tools: this.registry.list(),
        intent,
        requestContext,
        input: userInput,
        session: this.session,
        sessionStateExtractor: this.sessionStateExtractor,
      })
      const systemPrompt = this.promptBuilder.build({
        session: this.session,
        tools: modelTools,
        intent,
        plan: this.session.plan,
        replan: lastReplan,
        requestContext,
      })

      const modelMessages = this.contextBuilder
        ? this.contextBuilder.buildModelMessages({
          session: this.session,
          mode: requestContext.agentMode ?? 'simple',
          currentInput: userInput,
          currentTurn: turn,
        })
        : this.session.getModelMessages()

      let response
      try {
        response = await this.provider.chat({
          systemPrompt,
          messages: modelMessages,
          tools: this.registry.schemas(modelTools),
          intent,
          plan: this.session.plan,
          turn,
          agentMode: requestContext.agentMode ?? 'simple',
          requestContext,
        })
      } catch (error) {
        const assistantMessage = createModelFailureAssistant({
          error,
          session: this.session,
          toolResultSummarizer: this.toolResultSummarizer,
        })
        lastAssistant = assistantMessage
        await this.session.addAssistant(
          assistantMessage.content,
          assistantMessage.toolCalls,
          {
            turn,
            provider: 'runtime_fallback',
            error: publicRuntimeError(error),
          },
        )
        yield {
          type: 'model_error',
          turn,
          recoverable: true,
          error: publicRuntimeError(error),
        }
        yield { type: 'assistant', message: assistantMessage, turn }
        const output = this.finalizer.finalize({
          assistantMessage,
          session: this.session,
          terminalReason: 'model_fallback',
        })
        await this.session.snapshot()
        yield { type: 'final', output, reason: 'model_fallback' }
        return
      }

      const assistantMessage = normalizeAssistantResponse(response)
      lastAssistant = assistantMessage
      await this.session.addAssistant(
        assistantMessage.content,
        assistantMessage.toolCalls,
        {
          turn,
          provider: this.provider.name,
        },
      )
      yield { type: 'assistant', message: assistantMessage, turn }

      if (assistantMessage.toolCalls.length === 0) {
        const output = this.finalizer.finalize({
          assistantMessage,
          session: this.session,
          terminalReason: 'completed',
        })
        await this.session.snapshot()
        yield { type: 'final', output, reason: 'completed' }
        return
      }

      const context = {
        session: this.session,
        registry: this.registry,
        intent,
        plan: this.session.plan,
        requestContext,
      }

      let sawFailure = false
      let firstFailedResult = null
      for await (const result of this.orchestrator.run(assistantMessage.toolCalls, context)) {
        this.session.usage.toolCalls++
        await this.session.addToolResult(result)
        const summary = this.toolResultSummarizer?.summarizeResult(result)
        if (summary && this.sessionStateExtractor) {
          this.sessionStateExtractor.updateFromToolResult(this.session, result, summary)
        }
        yield { type: 'tool_result', result, turn }

        if (!result.success) {
          sawFailure = true
          firstFailedResult ??= result
        }
      }

      if (sawFailure) {
        const failedCall =
          assistantMessage.toolCalls.find(call => call.id === firstFailedResult.toolCallId) ??
          assistantMessage.toolCalls.find(call => call.name === firstFailedResult.toolName) ??
          { name: firstFailedResult.toolName, input: firstFailedResult.input, id: firstFailedResult.toolCallId }

        lastReplan = this.replanner.replan({
          intent,
          plan: this.session.plan,
          failedToolCall: failedCall,
          failedResult: firstFailedResult,
          session: this.session,
        })
        yield { type: 'replan', replan: lastReplan, failedResult: firstFailedResult, turn }
        continue
      }
    }

    const output = this.finalizer.finalize({
      assistantMessage: lastAssistant,
      session: this.session,
      terminalReason: 'max_turns',
    })
    await this.session.snapshot()
    yield { type: 'final', output, reason: 'max_turns' }
  }
}

const WORKSPACE_TOOL_NAMES = new Set([
  'listFiles',
  'readFile',
  'writeFile',
  'editFile',
  'shell',
  'todoWrite',
  'planMode',
])

const PCS_DIAGNOSTIC_TOOL_NAMES = new Set([
  'business_db_query',
  'timeseries_query',
  'timeseries_trend_query',
  'calculator',
])

const PCS_SITE_CLARIFICATION = [
  '\u8fd9\u4e2a\u95ee\u9898\u9700\u8981\u5148\u660e\u786e\u7ad9\u70b9\u6216 site_id\u3002',
  'PCS \u6570\u636e\u4e00\u76f4\u4e3a 0 / \u65e0\u6570\u636e\uff0c\u53ef\u80fd\u662f\u7a7a\u95f2\u5f85\u673a\u3001\u672a\u63a5\u5165\u3001\u901a\u8baf\u4e2d\u65ad\u3001\u91c7\u96c6\u5f02\u5e38\u6216\u8bbe\u5907\u79bb\u7ebf\u3002',
  '\u8bf7\u63d0\u4f9b\u7ad9\u70b9\u540d\u79f0\u6216 site_id\uff0c\u6211\u518d\u67e5\u5f53\u524d\u544a\u8b66\u3001PCS \u529f\u7387\u3001PCS \u6e29\u5ea6\u548c\u5fc5\u8981\u7684\u529f\u7387\u8d8b\u52bf\uff0c\u5224\u65ad\u662f\u672a\u63a5\u5165\u3001\u6389\u7ebf\u8fd8\u662f\u8fd0\u884c\u72b6\u6001\u5bfc\u81f4\uff0c\u5e76\u5b9a\u4f4d\u4ece\u4ec0\u4e48\u65f6\u5019\u5f00\u59cb\u6ca1\u6570\u636e\u3002',
].join('\n')

function selectModelVisibleTools({ tools, intent, requestContext, input, session, sessionStateExtractor }) {
  let visibleTools = shouldExposeWorkspaceTools(intent, requestContext)
    ? tools
    : tools.filter(tool => !WORKSPACE_TOOL_NAMES.has(tool.name))

  if (
    isPcsZeroOrNoDataQuestion(input) &&
    hasResolvedSite({ input, session, requestContext, sessionStateExtractor })
  ) {
    visibleTools = visibleTools.filter(tool => PCS_DIAGNOSTIC_TOOL_NAMES.has(tool.name))
  }

  return visibleTools
}

function shouldExposeWorkspaceTools(intent, requestContext) {
  if (requestContext?.allowWorkspaceTools === true) return true
  return Boolean(
    intent?.needsFiles ||
    intent?.needsWrite ||
    intent?.wantsReplanDemo,
  )
}

function createBoundaryResponse({ input, session, requestContext, sessionStateExtractor }) {
  if (!isPcsZeroOrNoDataQuestion(input)) return null
  if (hasResolvedSite({ input, session, requestContext, sessionStateExtractor })) return null
  return { content: PCS_SITE_CLARIFICATION }
}

function isPcsZeroOrNoDataQuestion(input) {
  const text = String(input ?? '')
  if (!/\bpcs\b/i.test(text)) return false
  return /0|zero|no\s*data|offline|not\s*connected|disconnect|always\s*zero|\u4e00\u76f4\u662f\s*0|\u4e3a\s*0|\u662f\s*0|\u6ca1\u6570\u636e|\u6ca1\u6709\u6570\u636e|\u65e0\u6570\u636e|\u672a\u63a5\u5165|\u6ca1\u6709\u63a5\u5165|\u6389\u7ebf|\u79bb\u7ebf|\u901a\u8baf\u4e2d\u65ad/i.test(text)
}

function hasResolvedSite({ input, session, requestContext, sessionStateExtractor }) {
  if (extractSiteIdFromText(input)) return true
  if (firstNonEmpty(requestContext?.siteScope)) return true
  if (requestContext?.userContext?.site_id || requestContext?.userContext?.siteId) return true
  const storedState = session?.state
  const extractedState = sessionStateExtractor?.extract?.(session)
  return Boolean(
    storedState?.current_site_id ||
    storedState?.current_site_name ||
    extractedState?.current_site_id ||
    extractedState?.current_site_name,
  )
}

function extractSiteIdFromText(text) {
  const value = String(text ?? '')
  return (
    value.match(/\bHFHYZHEMSV[0-9A-Z_]*\b/i)?.[0] ??
    value.match(/\bsite[_\s-]*id\s*[:=]\s*([A-Za-z0-9_]+)/i)?.[1] ??
    value.match(/\b[A-Z][A-Z0-9_]*\d[A-Z0-9_]{3,}\b/)?.[0] ??
    null
  )
}

function firstNonEmpty(value) {
  if (!Array.isArray(value)) return value || null
  return value.find(item => String(item ?? '').trim()) ?? null
}

function createModelFailureAssistant({ error, session, toolResultSummarizer }) {
  const toolMessages = (session?.messages ?? [])
    .filter(message => message.role === 'tool')
    .slice(-4)
  const summaries = toolMessages
    .map(message => toolResultSummarizer?.summarizeMessage?.(message, { maxChars: 800 }))
    .filter(Boolean)

  const content = summaries.length
    ? [
      '\u6a21\u578b\u901a\u9053\u6682\u65f6\u4e0d\u7a33\u5b9a\uff0c\u6211\u5148\u57fa\u4e8e\u5df2\u5b8c\u6210\u7684\u6570\u636e\u67e5\u8be2\u7ed9\u51fa\u4fdd\u5b88\u7ed3\u679c\u3002',
      '',
      '\u5df2\u5b8c\u6210\u8bc1\u636e\u6458\u8981\uff1a',
      ...summaries.map(summary => `- ${summary}`),
      '',
      '\u6ca1\u6709\u6267\u884c\u4efb\u4f55\u9ad8\u98ce\u9669\u63a7\u5236\u52a8\u4f5c\u3002',
    ].join('\n')
    : [
      '\u6a21\u578b\u901a\u9053\u6682\u65f6\u4e0d\u7a33\u5b9a\uff0c\u672c\u6b21\u6ca1\u6709\u5b8c\u6210\u53ef\u9760\u7684\u6a21\u578b\u63a8\u7406\u3002',
      '\u8bf7\u7a0d\u540e\u91cd\u8bd5\uff1b\u5c55\u4f1a\u6f14\u793a\u65f6\u5efa\u8bae\u8865\u5145\u7ad9\u70b9/site_id\u5e76\u4f7f\u7528\u7a33\u5b9a\u95ee\u9898\u96c6\u3002',
      '\u6ca1\u6709\u6267\u884c\u4efb\u4f55\u9ad8\u98ce\u9669\u63a7\u5236\u52a8\u4f5c\u3002',
    ].join('\n')

  return {
    content,
    toolCalls: [],
    error: publicRuntimeError(error),
  }
}

function publicRuntimeError(error) {
  const status = Number(error?.status)
  const category = status ? `model_gateway_${status}` : 'model_gateway_error'
  return {
    category,
    recoverable: true,
    message: 'Model gateway temporarily unavailable. A safe fallback answer was returned.',
  }
}

function normalizeAssistantResponse(response) {
  return {
    content: response.content ?? '',
    toolCalls: (response.toolCalls ?? []).map((call, index) => ({
      id: call.id ?? `call_${Date.now()}_${index}`,
      name: call.name,
      input: call.input ?? {},
    })),
  }
}
