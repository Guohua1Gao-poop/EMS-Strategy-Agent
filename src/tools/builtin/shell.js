import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)

export const shellTool = {
  name: 'shell',
  description: 'Run an allowlisted shell command in the workspace.',
  inputSchema: {
    type: 'object',
    additionalProperties: false,
    required: ['command'],
    properties: {
      command: { type: 'string', description: 'Command to run' },
    },
  },
  isConcurrencySafe() {
    return false
  },
  isDestructive({ command }) {
    return /\b(rm|del|erase|format|shutdown|reset\s+--hard)\b/i.test(command)
  },
  async execute({ command }, context) {
    const [file, ...args] = command.trim().split(/\s+/)
    const { stdout, stderr } = await execFileAsync(file, args, {
      cwd: context.session.workspace,
      timeout: 30000,
      windowsHide: true,
      maxBuffer: 1024 * 1024,
    })
    return [stdout, stderr].filter(Boolean).join('\n') || '(no output)'
  },
}

