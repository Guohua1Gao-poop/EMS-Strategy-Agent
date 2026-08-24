import { existsSync, readFileSync } from 'node:fs'
import { mkdir, appendFile, writeFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { randomUUID } from 'node:crypto'

export class SessionMemory {
  constructor({ workspace, sessionId = randomUUID(), persist = true }) {
    this.workspace = resolve(workspace)
    this.sessionId = sessionId
    this.persist = persist
    this.messages = []
    this.todos = []
    this.plan = null
    this.state = {}
    this.usage = {
      turns: 0,
      toolCalls: 0,
    }
    this.transcriptDir = join(this.workspace, '.agent-runtime', 'sessions')
    this.transcriptPath = join(this.transcriptDir, `${this.sessionId}.jsonl`)
    this.snapshotPath = join(this.transcriptDir, `${this.sessionId}.snapshot.json`)
    this.loadWarnings = []

    if (this.persist) this.load()
  }

  load() {
    const snapshot = this.loadSnapshot()
    if (snapshot) {
      if (Array.isArray(snapshot.todos)) this.todos = snapshot.todos
      if (snapshot.plan !== undefined) this.plan = snapshot.plan
      if (snapshot.state && typeof snapshot.state === 'object') this.state = snapshot.state
      if (snapshot.usage && typeof snapshot.usage === 'object') {
        this.usage = {
          turns: Number(snapshot.usage.turns ?? this.usage.turns),
          toolCalls: Number(snapshot.usage.toolCalls ?? this.usage.toolCalls),
        }
      }
    }

    const transcriptMessages = this.loadTranscriptMessages()
    if (transcriptMessages.length) {
      this.messages = transcriptMessages
    } else if (Array.isArray(snapshot?.messages)) {
      this.messages = snapshot.messages
    }
  }

  loadSnapshot() {
    if (!existsSync(this.snapshotPath)) return null
    try {
      return JSON.parse(readFileSync(this.snapshotPath, 'utf8'))
    } catch (error) {
      this.loadWarnings.push(`snapshot_load_failed: ${error.message}`)
      return null
    }
  }

  loadTranscriptMessages() {
    if (!existsSync(this.transcriptPath)) return []
    try {
      return readFileSync(this.transcriptPath, 'utf8')
        .split(/\r?\n/)
        .map(line => line.trim())
        .filter(Boolean)
        .map(line => JSON.parse(line))
        .filter(message => message && typeof message === 'object' && typeof message.role === 'string')
    } catch (error) {
      this.loadWarnings.push(`transcript_load_failed: ${error.message}`)
      return []
    }
  }

  async addMessage(message) {
    const normalized = {
      id: message.id ?? randomUUID(),
      timestamp: message.timestamp ?? new Date().toISOString(),
      ...message,
    }
    this.messages.push(normalized)
    if (this.persist) {
      await mkdir(this.transcriptDir, { recursive: true })
      await appendFile(this.transcriptPath, `${JSON.stringify(normalized)}\n`, 'utf8')
    }
    return normalized
  }

  async addUser(content, metadata = {}) {
    return this.addMessage({ role: 'user', content, metadata })
  }

  async addAssistant(content, toolCalls = [], metadata = {}) {
    return this.addMessage({
      role: 'assistant',
      content,
      toolCalls,
      metadata,
    })
  }

  async addToolResult(result) {
    return this.addMessage({
      role: 'tool',
      content: result.content,
      toolName: result.toolName,
      toolCallId: result.toolCallId,
      success: result.success,
      error: result.error,
      metadata: {
        input: result.input,
        raw: result.raw,
        ...(result.metadata ?? {}),
      },
    })
  }

  setTodos(todos) {
    this.todos = todos
  }

  setPlan(plan) {
    this.plan = plan
  }

  setState(state) {
    this.state = state && typeof state === 'object' ? state : {}
  }

  async snapshot() {
    if (!this.persist) return
    await mkdir(this.transcriptDir, { recursive: true })
    await writeFile(
      this.snapshotPath,
      JSON.stringify(
        {
          sessionId: this.sessionId,
          workspace: this.workspace,
          messages: this.messages,
          todos: this.todos,
          plan: this.plan,
          state: this.state,
          usage: this.usage,
        },
        null,
        2,
      ),
      'utf8',
    )
  }

  getModelMessages() {
    return this.messages.map(message => {
      if (message.role === 'tool') {
        return {
          role: 'tool',
          content: message.content,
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
}
