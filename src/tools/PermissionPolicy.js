export class PermissionPolicy {
  constructor({ shellAllowlist, safetyGuard } = {}) {
    this.shellAllowlist = new Set(
      String(shellAllowlist ?? 'echo,dir,ls,pwd,node,npm,bun,git,python,python3')
        .split(',')
        .map(item => item.trim())
        .filter(Boolean),
    )
    this.safetyGuard = safetyGuard
  }

  async canUse(tool, input, context = {}) {
    if (tool.name === 'shell') {
      const command = String(input.command ?? '').trim()
      const executable = command.split(/\s+/)[0]
      if (!this.shellAllowlist.has(executable)) {
        return {
          behavior: 'deny',
          reason: `Shell command "${executable}" is not in allowlist`,
        }
      }
    }

    if (this.safetyGuard && tool.riskLevel) {
      const decision = this.safetyGuard.authorizeToolCall({
        toolName: tool.name,
        toolRiskLevel: tool.riskLevel,
        arguments: input,
        request: context.requestContext ?? {},
      })
      if (!decision.allowed) {
        return {
          behavior: 'deny',
          reason: decision.reason,
          riskLevel: decision.riskLevel,
          requiresApproval: decision.requiresApproval,
        }
      }
    }

    if (tool.isDestructive?.(input)) {
      return {
        behavior: 'deny',
        reason: `Tool ${tool.name} requested a destructive action`,
      }
    }

    return { behavior: 'allow' }
  }
}
