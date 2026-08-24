import { readdir, stat } from 'node:fs/promises'
import { resolveInsideWorkspace } from './workspacePath.js'

export const listFilesTool = {
  name: 'listFiles',
  description: 'List files and directories in a workspace-relative path.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: [],
    properties: {
      path: { type: 'string', description: 'Workspace-relative directory path' },
    },
  },
  isConcurrencySafe() {
    return true
  },
  isDestructive() {
    return false
  },
  async execute({ path = '.' }, context) {
    const fullPath = resolveInsideWorkspace(context.session.workspace, path)
    const entries = await readdir(fullPath)
    const rows = []
    for (const entry of entries.slice(0, 200)) {
      const entryPath = resolveInsideWorkspace(context.session.workspace, `${path}/${entry}`)
      const info = await stat(entryPath)
      rows.push(`${info.isDirectory() ? 'dir ' : 'file'} ${entry}`)
    }
    return rows.join('\n') || '(empty directory)'
  },
}

