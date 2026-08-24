#!/usr/bin/env node
import readline from 'node:readline/promises'
import { stdin as input, stdout as output } from 'node:process'
import { createRuntime } from './createRuntime.js'

function parseArgs(argv) {
  const args = { once: null, workspace: process.cwd(), provider: undefined }
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i]
    if (arg === '--once' || arg === '-p') args.once = argv[++i] ?? ''
    else if (arg === '--workspace') args.workspace = argv[++i] ?? process.cwd()
    else if (arg === '--provider') args.provider = argv[++i]
  }
  return args
}

async function printEvents(runtime, prompt) {
  let final = ''
  for await (const event of runtime.run(prompt)) {
    switch (event.type) {
      case 'intent':
        console.log(`[intent] ${event.intent.kind} · tools=${event.intent.needsTools}`)
        break
      case 'plan':
        console.log(`[plan] ${event.plan.steps.map(s => s.content).join(' -> ')}`)
        break
      case 'assistant':
        if (event.message.content) console.log(`Agent > ${event.message.content}`)
        if (event.message.toolCalls.length > 0) {
          for (const call of event.message.toolCalls) {
            console.log(`Tool  > ${call.name} ${JSON.stringify(call.input)}`)
          }
        }
        break
      case 'tool_result':
        console.log(`${event.result.success ? 'OK' : 'ERR'}   > ${event.result.toolName}: ${event.result.content}`)
        break
      case 'replan':
        console.log(`[replan] ${event.replan.reason}`)
        break
      case 'final':
        final = event.output
        console.log(`Final > ${event.output}`)
        break
      case 'command':
        final = event.output
        console.log(event.output)
        break
    }
  }
  return final
}

async function main() {
  const args = parseArgs(process.argv.slice(2))
  const runtime = createRuntime({
    workspace: args.workspace,
    provider: args.provider,
  })

  if (args.once !== null) {
    await printEvents(runtime, args.once)
    return
  }

  console.log('Full Agent Runtime')
  console.log('输入 /help 查看命令，输入 /exit 退出。')

  const rl = readline.createInterface({ input, output })
  try {
    while (true) {
      const prompt = await rl.question('\nYou > ')
      if (prompt.trim() === '/exit') break
      await printEvents(runtime, prompt)
    }
  } finally {
    rl.close()
  }
}

main().catch(error => {
  console.error(error)
  process.exitCode = 1
})

