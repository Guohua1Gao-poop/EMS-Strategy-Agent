export const calculatorTool = {
  name: 'calculator',
  description: 'Evaluate a basic arithmetic expression.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['expression'],
    properties: {
      expression: { type: 'string', description: 'Arithmetic expression to evaluate' },
    },
  },
  isConcurrencySafe() {
    return true
  },
  isDestructive() {
    return false
  },
  async execute({ expression }) {
    if (!/^[\d\s+\-*/().%]+$/.test(expression)) {
      throw new Error('Calculator only accepts arithmetic characters')
    }
    // The expression is restricted to arithmetic characters above.
    const value = Function(`"use strict"; return (${expression})`)()
    return String(value)
  },
}

