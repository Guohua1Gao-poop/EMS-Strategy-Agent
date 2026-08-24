#!/usr/bin/env node
import readline from 'node:readline'
import { createRuntime } from '../createRuntime.js'
import { getEnergySettings } from '../energy/config/settings.js'

const settings = getEnergySettings()
const runtime = createRuntime({
  workspace: process.env.AGENT_WORKSPACE ?? process.cwd(),
  provider: 'mock',
  persist: false,
  settings,
})

const rl = readline.createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
})

rl.on('line', async line => {
  if (!line.trim()) return
  let request
  try {
    request = JSON.parse(line)
  } catch (error) {
    return writeError(null, -32700, 'Parse error', error.message)
  }

  try {
    const response = await handleRequest(request)
    if (response) process.stdout.write(`${JSON.stringify(response)}\n`)
  } catch (error) {
    writeError(request.id ?? null, -32603, 'Internal error', error.message)
  }
})

async function handleRequest(request) {
  const { id, method, params } = request
  if (method === 'initialize') {
    return {
      jsonrpc: '2.0',
      id,
      result: {
        protocolVersion: '2025-06-18',
        capabilities: {
          tools: {},
        },
        serverInfo: {
          name: 'energy-storage-agent-v8',
          version: '0.1.0',
        },
      },
    }
  }

  if (method === 'notifications/initialized') return null

  if (method === 'tools/list') {
    return {
      jsonrpc: '2.0',
      id,
      result: {
        tools: runtime.registry.list().map(tool => ({
          name: tool.name,
          description: tool.description,
          inputSchema: tool.inputSchema ?? { type: 'object' },
        })),
      },
    }
  }

  if (method === 'tools/call') {
    const name = params?.name
    const input = params?.arguments ?? {}
    const result = await runtime.orchestrator.executor.execute(
      {
        id: `mcp_${Date.now()}`,
        name,
        input,
      },
      {
        session: runtime.session,
        registry: runtime.registry,
        requestContext: params?.requestContext ?? {
          dryRun: true,
          agentMode: 'simple',
          siteScope: [],
          userContext: {},
        },
      },
    )
    return {
      jsonrpc: '2.0',
      id,
      result: {
        content: [
          {
            type: 'text',
            text: result.content,
          },
        ],
        structuredContent: result.raw ?? {
          status: result.success ? 'ok' : 'error',
          message: result.error,
        },
        isError: !result.success,
      },
    }
  }

  return {
    jsonrpc: '2.0',
    id,
    error: {
      code: -32601,
      message: `Method not found: ${method}`,
    },
  }
}

function writeError(id, code, message, data) {
  process.stdout.write(
    `${JSON.stringify({
      jsonrpc: '2.0',
      id,
      error: { code, message, data },
    })}\n`,
  )
}
