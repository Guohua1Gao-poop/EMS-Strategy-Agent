import { readFile, writeFile } from 'node:fs/promises'
import { resolveInsideWorkspace } from './workspacePath.js'

export const editFileTool = {
  name: 'editFile',
  description: 'Replace exact text in a workspace file.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['path', 'oldText', 'newText'],
    properties: {
      path: { type: 'string', description: 'Workspace-relative file path' },
      oldText: { type: 'string', description: 'Exact text to replace' },
      newText: { type: 'string', description: 'Replacement text' },
    },
  },
  isConcurrencySafe() {
    return false
  },
  isDestructive() {
    return false
  },
  async execute({ path, oldText, newText }, context) {
    const fullPath = resolveInsideWorkspace(context.session.workspace, path)
    const text = await readFile(fullPath, 'utf8')
    if (!text.includes(oldText)) {
      throw new Error(`oldText not found in ${path}`)
    }
    await writeFile(fullPath, text.replace(oldText, newText), 'utf8')
    return `File edited: ${path}`
  },
}

