import { mkdir, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { resolveInsideWorkspace } from './workspacePath.js'

export const writeFileTool = {
  name: 'writeFile',
  description: 'Write a UTF-8 text file inside the workspace.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['path', 'content'],
    properties: {
      path: { type: 'string', description: 'Workspace-relative file path' },
      content: { type: 'string', description: 'File content' },
    },
  },
  isConcurrencySafe() {
    return false
  },
  isDestructive({ overwrite = true }) {
    return false
  },
  async execute({ path, content }, context) {
    const fullPath = resolveInsideWorkspace(context.session.workspace, path)
    await mkdir(dirname(fullPath), { recursive: true })
    await writeFile(fullPath, content, 'utf8')
    return `File written: ${path}`
  },
}

