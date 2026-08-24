export class MockLLMProvider {
  constructor() {
    this.name = 'mock'
    this.calls = []
  }

  async chat({ messages, intent, agentMode = 'simple' }) {
    this.calls.push({ messages, intent, agentMode })
    const latestUserIndex = messages.findLastIndex(message => message.role === 'user')
    const currentTurnMessages =
      latestUserIndex === -1 ? messages : messages.slice(latestUserIndex + 1)
    const toolMessages = currentTurnMessages.filter(message => message.role === 'tool')
    const lastTool = toolMessages.at(-1)
    const failedTool = [...toolMessages].reverse().find(message => message.success === false)
    const successfulToolNames = new Set(
      toolMessages.filter(message => message.success).map(message => message.toolName),
    )
    const userText = [...messages].reverse().find(message => message.role === 'user')?.content ?? ''

    if (lastTool?.success === false) {
      return this.afterFailure({ failedTool, successfulToolNames, userText })
    }

    if (intent.wantsReplanDemo && !toolMessages.length) {
      return {
        content: '我会先尝试读取一个不存在的文件，用于演示失败后的 replan。',
        toolCalls: [
          {
            id: 'call_missing_readme',
            name: 'readFile',
            input: { path: 'NOT_EXISTS.md' },
          },
        ],
      }
    }

    if (/(rte|往返效率|充放电效率)/i.test(userText) && !successfulToolNames.has('calculate_metric')) {
      return {
        content: '我会使用 calculate_metric 计算 RTE。',
        toolCalls: [
          {
            id: 'call_calculate_rte',
            name: 'calculate_metric',
            input: {
              metric_name: 'rte',
              inputs: {
                charge_energy: 1000,
                discharge_energy: 875,
                unit: 'kWh',
              },
            },
          },
        ],
      }
    }

    if (intent.needsCalculation && !successfulToolNames.has('calculator')) {
      return {
        content: '我会使用 calculator 完成计算。',
        toolCalls: [
          {
            id: 'call_calculator',
            name: 'calculator',
            input: { expression: extractExpression(userText) },
          },
        ],
      }
    }

    if (/(列出|list|目录|dir)/i.test(userText) && !successfulToolNames.has('listFiles')) {
      return {
        content: '我会先列出相关目录。',
        toolCalls: [
          {
            id: 'call_list_files',
            name: 'listFiles',
            input: { path: '.' },
          },
        ],
      }
    }

    if (/(readme|读取|read)/i.test(userText) && !successfulToolNames.has('readFile')) {
      return {
        content: '我会读取 README.md。',
        toolCalls: [
          {
            id: 'call_read_readme',
            name: 'readFile',
            input: { path: 'README.md', maxChars: 4000 },
          },
        ],
      }
    }

    if (
      agentMode === 'thinking' &&
      /(附件|attachment|uploaded)/i.test(userText) &&
      !successfulToolNames.has('attachment_search')
    ) {
      return {
        content: '我会检索已上传附件。',
        toolCalls: [
          {
            id: 'call_attachment_search',
            name: 'attachment_search',
            input: {
              query: userText,
            },
          },
        ],
      }
    }

    if (/(创建工单|workflow dry run)/i.test(userText) && !successfulToolNames.has('workflow_action')) {
      return {
        content: '我会尝试创建工单。',
        toolCalls: [
          {
            id: 'call_workflow_action',
            name: 'workflow_action',
            input: {
              action: 'create_work_order',
              payload: {
                site_id: 'HFHYZHEMSV3',
                title: 'Inspect PCS issue',
                description: 'Dry-run work order creation test.',
                priority: 'P2',
              },
            },
          },
        ],
      }
    }

    if (/todo|任务|规划/.test(userText) && !successfulToolNames.has('todoWrite')) {
      return {
        content: '我会记录任务清单。',
        toolCalls: [
          {
            id: 'call_todo',
            name: 'todoWrite',
            input: {
              todos: [
                {
                  id: 'inspect',
                  content: 'Inspect context',
                  activeForm: 'Inspecting context',
                  status: 'in_progress',
                },
                {
                  id: 'finalize',
                  content: 'Summarize result',
                  activeForm: 'Summarizing result',
                  status: 'pending',
                },
              ],
            },
          },
        ],
      }
    }

    return {
      content: summarize(messages, toolMessages),
      toolCalls: [],
    }
  }

  afterFailure({ failedTool, successfulToolNames, userText }) {
    if (failedTool?.toolName === 'readFile' && !successfulToolNames.has('listFiles')) {
      return {
        content: '读取文件失败。我先列出目录，确认可用文件后再继续。',
        toolCalls: [
          {
            id: 'call_replan_list',
            name: 'listFiles',
            input: { path: '.' },
          },
        ],
      }
    }

    if (failedTool?.toolName === 'readFile' && successfulToolNames.has('listFiles')) {
      return {
        content: '已经调整策略：先确认目录，再向用户报告文件不存在。',
        toolCalls: [],
      }
    }

    return {
      content: `工具失败后已停止盲目重试。失败原因：${failedTool?.error ?? failedTool?.content ?? 'unknown'}`,
      toolCalls: [],
    }
  }
}

function extractExpression(text) {
  const match = text.match(/[\d\s+\-*/().%]+/)
  return match ? match[0].trim() : '0'
}

function summarize(messages, currentTools) {
  const tools = currentTools ?? messages.filter(message => message.role === 'tool')
  if (tools.length === 0) {
    const user = [...messages].reverse().find(message => message.role === 'user')?.content ?? ''
    return `收到：${user}`
  }

  const lines = ['已完成。工具结果摘要：']
  for (const tool of tools.slice(-6)) {
    const content = String(tool.content ?? '').replace(/\s+/g, ' ').slice(0, 500)
    lines.push(`- ${tool.toolName}: ${tool.success ? content : `失败：${tool.error}`}`)
  }
  return lines.join('\n')
}
