export const planModeTool = {
  name: 'planMode',
  description: 'Store an implementation plan before high-impact or ambiguous work.',
  modelVisible: false,
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['plan'],
    properties: {
      plan: {
        type: 'string',
        description: 'Concrete implementation plan to store',
      },
    },
  },
  isConcurrencySafe() {
    return false
  },
  isDestructive() {
    return false
  },
  async execute({ plan }, context) {
    const data = {
      id: `plan_${Date.now()}`,
      mode: 'approval-ready',
      content: plan,
    }
    context.session.setPlan(data)
    return `Plan stored:\n${plan}`
  },
}
