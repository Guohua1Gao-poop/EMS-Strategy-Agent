export class ToolOrchestrator {
  constructor({ executor, maxConcurrency = 6 }) {
    this.executor = executor
    this.maxConcurrency = maxConcurrency
  }

  async *run(toolCalls, context) {
    const batches = this.partition(toolCalls, context)
    for (const batch of batches) {
      if (batch.concurrencySafe) {
        const results = await runLimited(
          batch.calls,
          this.maxConcurrency,
          call => this.executor.execute(call, context),
        )
        for (const result of results) yield result
      } else {
        for (const call of batch.calls) {
          yield await this.executor.execute(call, context)
        }
      }
    }
  }

  partition(toolCalls, context) {
    const batches = []
    for (const call of toolCalls) {
      const tool = context.registry.get(call.name)
      const concurrencySafe = Boolean(tool?.isConcurrencySafe?.(call.input ?? {}))
      const last = batches.at(-1)
      if (concurrencySafe && last?.concurrencySafe) {
        last.calls.push(call)
      } else {
        batches.push({ concurrencySafe, calls: [call] })
      }
    }
    return batches
  }
}

async function runLimited(items, limit, fn) {
  const results = new Array(items.length)
  let nextIndex = 0

  async function worker() {
    while (nextIndex < items.length) {
      const index = nextIndex++
      results[index] = await fn(items[index])
    }
  }

  const workers = Array.from(
    { length: Math.min(limit, items.length) },
    () => worker(),
  )
  await Promise.all(workers)
  return results
}

