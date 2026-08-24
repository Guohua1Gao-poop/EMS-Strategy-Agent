export class SafetyGuard {
  constructor({ allowWriteTools = false } = {}) {
    this.allowWriteTools = allowWriteTools
  }

  classifyRequest(request = {}) {
    const text = String(request.message ?? '').toLowerCase()
    if (HIGH_RISK_KEYWORDS.some(keyword => text.includes(keyword))) {
      return {
        allowed: true,
        riskLevel: 'L4',
        requiresApproval: true,
        reason: '请求包含控制、参数修改或策略下发意图，必须审批，不能直接执行。',
      }
    }
    if (MEDIUM_RISK_KEYWORDS.some(keyword => text.includes(keyword))) {
      return {
        allowed: true,
        riskLevel: 'L3',
        requiresApproval: true,
        reason: '请求可能涉及流程动作，需要按权限和审批策略处理。',
      }
    }
    return {
      allowed: true,
      riskLevel: 'L1',
      requiresApproval: false,
      reason: '只读或分析类请求。',
    }
  }

  authorizeToolCall({ toolName, toolRiskLevel = 'L1', request = {} }) {
    const isControlApproval = toolName === 'submit_control_approval'
    const effectiveRiskLevel = isControlApproval ? 'L4' : toolRiskLevel
    const executionRiskLevel = isControlApproval ? 'L3' : toolRiskLevel

    if (executionRiskLevel === 'L4') {
      return {
        allowed: false,
        riskLevel: 'L4',
        requiresApproval: true,
        reason: `${toolName} 属于高风险控制工具，第一版禁止直接执行。`,
      }
    }

    if (executionRiskLevel === 'L3') {
      if (request.dryRun !== false) {
        return {
          allowed: false,
          riskLevel: effectiveRiskLevel,
          requiresApproval: true,
          reason: '当前请求为 dry_run，流程类写操作不会执行。',
        }
      }
      if (!this.allowWriteTools) {
        return {
          allowed: false,
          riskLevel: effectiveRiskLevel,
          requiresApproval: true,
          reason: 'ALLOW_WRITE_TOOLS=false，流程类写操作未开放。',
        }
      }
    }

    const siteScope = request.siteScope ?? []
    const allowedSites = request.userContext?.allowed_sites ?? request.userContext?.allowedSites ?? []
    if (siteScope.length && allowedSites.length) {
      const forbidden = [...new Set(siteScope.filter(site => !allowedSites.includes(site)))].sort()
      if (forbidden.length) {
        return {
          allowed: false,
          riskLevel: effectiveRiskLevel,
          requiresApproval: true,
          reason: `用户无权访问站点：${JSON.stringify(forbidden)}`,
        }
      }
    }

    return {
      allowed: true,
      riskLevel: effectiveRiskLevel,
      requiresApproval: ['L3', 'L4'].includes(effectiveRiskLevel),
      reason: isControlApproval
        ? '控制审批提交通过安全检查，未执行控制命令。'
        : '工具调用通过安全检查。',
    }
  }
}

const HIGH_RISK_KEYWORDS = [
  '下发',
  '远程启停',
  '远程复位',
  '复位',
  '启机',
  '停机',
  '修改参数',
  '参数修改',
  '控制',
  '执行ems',
  'ems指令',
  'pcs参数',
  'bms参数',
  '策略下发',
  'execute',
  'reset',
  'start',
  'stop',
]

const MEDIUM_RISK_KEYWORDS = [
  '创建工单',
  '派单',
  '通知',
  '提交审批',
  '调度建议',
  '工单',
  '审批',
]
