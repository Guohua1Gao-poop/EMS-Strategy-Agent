import { readFile } from 'node:fs/promises'
import { resolveInsideWorkspace } from './workspacePath.js'

export const readFileTool = {
  name: 'readFile',
  description: 'Read a UTF-8 text file inside the workspace.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['path'],
    properties: {
      path: { type: 'string', description: 'Workspace-relative file path' },
      maxChars: { type: 'integer', description: 'Maximum characters to return' },
    },
  },
  isConcurrencySafe() {
    return true
  },
  isDestructive() {
    return false
  },
  async execute({ path, maxChars = 12000 }, context) {
    const fullPath = resolveInsideWorkspace(context.session.workspace, path)
    const text = await readFile(fullPath, 'utf8')
    if (text.length > maxChars) {
      return `${text.slice(0, maxChars)}\n[truncated ${text.length - maxChars} chars]`
    }
    return text
  },
}

