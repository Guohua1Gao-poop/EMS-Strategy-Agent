import { AgentRuntime } from './runtime/AgentRuntime.js'
import { SessionMemory } from './runtime/SessionMemory.js'
import { InputProcessor } from './runtime/InputProcessor.js'
import { SystemPromptBuilder } from './runtime/SystemPromptBuilder.js'
import { IntentParser } from './runtime/IntentParser.js'
import { Planner } from './runtime/Planner.js'
import { Replanner } from './runtime/Replanner.js'
import { Finalizer } from './runtime/Finalizer.js'
import { ContextBuilder } from './runtime/ContextBuilder.js'
import { SessionStateExtractor } from './runtime/SessionStateExtractor.js'
import { ToolResultSummarizer } from './runtime/ToolResultSummarizer.js'
import { MockLLMProvider } from './providers/MockLLMProvider.js'
import { OpenAIProvider } from './providers/OpenAIProvider.js'
import { ToolRegistry } from './tools/ToolRegistry.js'
import { ToolExecutor } from './tools/ToolExecutor.js'
import { ToolOrchestrator } from './tools/ToolOrchestrator.js'
import { PermissionPolicy } from './tools/PermissionPolicy.js'
import { createBuiltinTools } from './tools/builtin/index.js'
import { getEnergySettings, modeProfile } from './energy/config/settings.js'
import { createEnergyStorageTools } from './energy/tools/createEnergyStorageTools.js'
import { createMpcAgentTools } from './energy/tools/createMpcAgentTools.js'
import { createAttachmentSearchTool } from './energy/tools/attachmentSearchTool.js'
import { AttachmentService } from './energy/attachments/AttachmentService.js'
import { SafetyGuard } from './energy/safety/SafetyGuard.js'

export function createRuntime(options = {}) {
  const settings = options.settings ?? getEnergySettings()
  const workspace = options.workspace ?? process.env.AGENT_WORKSPACE ?? process.cwd()
  const providerName = options.provider ?? process.env.AGENT_PROVIDER ?? 'mock'
  const requestMode = options.agentMode ?? options.requestContext?.agentMode ?? 'simple'
  const profile = modeProfile(settings, requestMode)
  const maxTurns = Number(options.maxTurns ?? profile.maxTurns ?? process.env.AGENT_MAX_TURNS ?? 12)

  const session = new SessionMemory({
    workspace,
    sessionId: options.sessionId,
    persist: options.persist ?? true,
  })

  const registry = new ToolRegistry()
  for (const tool of createBuiltinTools()) {
    registry.register(tool)
  }
  for (const tool of createEnergyStorageTools(settings)) {
    registry.register(tool)
  }
  for (const tool of createMpcAgentTools(settings)) {
    registry.register(tool)
  }

  const attachmentService = options.attachmentService ?? new AttachmentService(settings, { workspace })
  registry.register(createAttachmentSearchTool(attachmentService))

  const provider =
    providerName === 'openai'
      ? new OpenAIProvider({
        apiKey: process.env.OPENAI_API_KEY ?? process.env.LLM_API_KEY,
        baseUrl: process.env.OPENAI_BASE_URL ?? process.env.LLM_BASE_URL,
        model: process.env.OPENAI_MODEL ?? process.env.AGENT_GPT_MODEL ?? process.env.LLM_MODEL,
        simpleModel: settings.simpleModel,
        thinkingModel: settings.thinkingModel,
        fallbackModels: settings.fallbackModels,
        stream: settings.openaiStream,
        retryMax: settings.llmRetryMax,
        retryBaseMs: settings.llmRetryBaseMs,
        timeoutMs: settings.llmRequestTimeoutMs,
      })
      : new MockLLMProvider()

  const safetyGuard = new SafetyGuard({
    allowWriteTools: settings.allowWriteTools,
  })

  const permissionPolicy = new PermissionPolicy({
    shellAllowlist: process.env.AGENT_SHELL_ALLOWLIST,
    safetyGuard,
  })

  const executor = new ToolExecutor({
    registry,
    permissionPolicy,
  })

  const runtime = new AgentRuntime({
    session,
    registry,
    provider,
    inputProcessor: new InputProcessor(),
    promptBuilder: new SystemPromptBuilder(),
    intentParser: new IntentParser(),
    planner: new Planner(),
    replanner: new Replanner(),
    finalizer: new Finalizer(),
    orchestrator: new ToolOrchestrator({ executor }),
    attachmentService,
    contextBuilder: new ContextBuilder(settings.context ?? {}),
    sessionStateExtractor: new SessionStateExtractor(),
    toolResultSummarizer: new ToolResultSummarizer({
      maxChars: settings.context?.maxToolSummaryChars,
    }),
    attachmentContextTopK: profile.attachmentContextTopK,
    maxTurns,
  })
  runtime.settings = settings
  runtime.attachmentService = attachmentService
  runtime.safetyGuard = safetyGuard
  return runtime
}
