export const todoWriteTool = {
  name: 'todoWrite',
  description: 'Create or update the session todo list for multi-step tasks.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['todos'],
    properties: {
      todos: {
        type: 'array',
        description: 'Todos with id, content, activeForm, and status',
      },
    },
  },
  isConcurrencySafe() {
    return false
  },
  isDestructive() {
    return false
  },
  async execute({ todos }, context) {
    context.session.setTodos(todos)
    return `Todos updated: ${todos.map(todo => `${todo.status}:${todo.content}`).join(' | ')}`
  },
}

