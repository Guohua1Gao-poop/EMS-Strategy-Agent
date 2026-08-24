export class Planner {
  createPlan(intent, session) {
    const steps = []

    if (intent.needsPlanning) {
      steps.push({
        id: 'understand',
        content: 'Understand the user request and available context',
        activeForm: 'Understanding the user request and available context',
        status: 'completed',
      })
    }

    if (intent.needsFiles) {
      steps.push({
        id: 'inspect',
        content: 'Inspect relevant files or directories',
        activeForm: 'Inspecting relevant files or directories',
        status: 'pending',
      })
    }

    if (intent.needsCalculation) {
      steps.push({
        id: 'calculate',
        content: 'Run the required calculation',
        activeForm: 'Running the required calculation',
        status: 'pending',
      })
    }

    if (intent.needsWrite) {
      steps.push({
        id: 'modify',
        content: 'Apply the requested file changes',
        activeForm: 'Applying the requested file changes',
        status: 'pending',
      })
    }

    if (intent.needsTools) {
      steps.push({
        id: 'finalize',
        content: 'Summarize the result and any verification',
        activeForm: 'Summarizing the result and any verification',
        status: 'pending',
      })
    }

    if (steps.length === 0) {
      steps.push({
        id: 'answer',
        content: 'Answer the user directly',
        activeForm: 'Answering the user directly',
        status: 'pending',
      })
    }

    const firstPending = steps.find(step => step.status === 'pending')
    if (firstPending) firstPending.status = 'in_progress'

    const plan = {
      id: `plan_${Date.now()}`,
      goal: intent.goal,
      mode: intent.needsWrite || intent.multiStep ? 'tracked' : 'lightweight',
      steps,
    }

    session.setPlan(plan)
    session.setTodos(steps.map(step => ({ ...step })))
    return plan
  }
}

