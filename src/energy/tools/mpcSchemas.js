export const MPC_TOOL_SCHEMAS = {
  get_strategy: {
    description: 'Call the MPC Strategy Agent to get a precheck and constraint recommendations based on the user objective. Returns scenario classification, hard constraints, control periods, and industrial ledger justification.',
    riskLevel: 'low',
    inputSchema: {
      type: 'object',
      properties: {
        user_objective: { type: 'string', description: 'The user\'s energy strategy objective in natural language (Chinese or English)' },
        timezone: { type: 'string', description: 'Timezone for time interpretation', default: 'Asia/Shanghai' },
        response_language: { type: 'string', description: 'Response language', default: 'zh-CN' },
      },
      required: ['user_objective'],
    },
  },
  get_site_status: {
    description: 'Get current site configuration and capabilities including battery specs, grid limits, and forecast availability.',
    riskLevel: 'low',
    inputSchema: { type: 'object', properties: {} },
  },
  get_benchmark_summary: {
    description: 'Check if the Agent backend is running and get benchmark dataset summary.',
    riskLevel: 'low',
    inputSchema: { type: 'object', properties: {} },
  },
}
