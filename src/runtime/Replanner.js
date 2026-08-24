export class Replanner {
  replan({ intent, plan, failedToolCall, failedResult, session }) {
    const reason = `Tool ${failedToolCall.name} failed: ${failedResult.error ?? failedResult.content}`
    const existingSteps = plan?.steps ?? []
    const nextSteps = existingSteps.map(step =>
      step.status === 'in_progress'
        ? { ...step, status: 'pending' }
        : step,
    )

    nextSteps.unshift({
      id: `recover_${Date.now()}`,
      content: `Recover from failed ${failedToolCall.name} call`,
      activeForm: `Recovering from failed ${failedToolCall.name} call`,
      status: 'in_progress',
      reason,
    })

    const replan = {
      id: `replan_${Date.now()}`,
      goal: intent.goal,
      reason,
      failedToolCall,
      nextActionHint: this.suggestNextAction(failedToolCall),
      steps: nextSteps,
    }

    session.setPlan(replan)
    session.setTodos(nextSteps)
    return replan
  }

  suggestNextAction(failedToolCall) {
    if (failedToolCall.name === 'readFile') return 'listFiles'
    if (failedToolCall.name === 'shell') return 'use a safer dedicated tool'
    return 'adjust arguments or gather more context'
  }
}

