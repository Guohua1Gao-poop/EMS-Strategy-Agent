import { resolve, relative, isAbsolute } from 'node:path'

export function resolveInsideWorkspace(workspace, inputPath = '.') {
  const base = resolve(workspace)
  const full = isAbsolute(inputPath)
    ? resolve(inputPath)
    : resolve(base, inputPath)
  const rel = relative(base, full)
  if (rel.startsWith('..') || isAbsolute(rel)) {
    throw new Error(`Path escapes workspace: ${inputPath}`)
  }
  return full
}

