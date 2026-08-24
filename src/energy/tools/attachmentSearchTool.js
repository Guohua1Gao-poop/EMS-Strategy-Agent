export function createAttachmentSearchTool(attachmentService) {
  return {
    name: 'attachment_search',
    description: 'Search uploaded attachment chunks by query. Use when the user asks about uploaded files or attachment content.',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string' },
        attachment_ids: {
          type: 'array',
          items: { type: 'string' },
        },
        top_k: { type: 'integer', minimum: 1, maximum: 20 },
      },
      required: ['query'],
      additionalProperties: false,
    },
    riskLevel: 'L1',
    isConcurrencySafe() {
      return true
    },
    isDestructive() {
      return false
    },
    async execute(input, context) {
      if (context.requestContext?.agentMode !== 'thinking') {
        return {
          status: 'blocked',
          message: 'attachment_search is only available in Thinking mode',
          data: {
            query: input.query,
            references: [],
            count: 0,
          },
          warnings: ['Simple 模式不使用附件。请切换到 Thinking 模式后再检索附件内容。'],
        }
      }

      const attachmentIds =
        input.attachment_ids?.length
          ? input.attachment_ids
          : context.requestContext?.attachmentIds ?? []
      const references = await attachmentService.retrieve({
        attachmentIds,
        query: input.query,
        topK: input.top_k,
      })
      return {
        status: 'ok',
        message: 'attachment search completed',
        data: {
          query: input.query,
          references,
          count: references.length,
        },
        warnings: references.length ? [] : ['没有从已上传附件中检索到可用片段。'],
      }
    },
  }
}
