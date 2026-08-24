export class ToolRegistry {
  constructor() {
    this.tools = new Map()
  }

  register(tool) {
    if (!tool?.name) throw new Error('Tool must have a name')
    this.tools.set(tool.name, tool)
  }

  get(name) {
    return this.tools.get(name)
  }

  list() {
    return [...this.tools.values()].filter(tool => tool.isEnabled?.() !== false)
  }

  schemas(tools = this.list()) {
    return tools.filter(tool => tool.modelVisible !== false).map(tool => ({
      type: 'function',
      function: {
        name: tool.name,
        description: tool.description,
        parameters: tool.inputSchema,
      },
    }))
  }
}
