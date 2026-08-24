import { randomUUID } from 'node:crypto'
import { ensureObject, invalidArgument, optionalText, postJson, requireText } from './shared.js'

const APPROVAL_TYPES = new Set(['control_command', 'parameter_change', 'dispatch_override', 'maintenance_action'])
const TARGET_SYSTEMS = new Set(['EMS', 'PCS', 'BMS'])
const COMMAND_TYPES = new Set(['reset_fault', 'start', 'stop', 'set_parameter', 'dispatch_override'])

export class ControlApprovalProvider {
  constructor(settings) {
    this.settings = settings
  }

  async submit(request) {
    let approvalRequest
    try {
      approvalRequest = buildRequest(request)
    } catch (error) {
      return {
        ...invalidArgument(error.message, {
          data: {
            control_executed: false,
            control_intent_risk: 'L4',
          },
        }),
        warnings: ['未执行 EMS/PCS/BMS 控制命令。'],
      }
    }

    if (!this.settings.controlApprovalServiceBaseUrl) {
      return {
        status: 'not_configured',
        message: 'submit_control_approval interface is ready, but approval service is not configured.',
        data: {
          preview: true,
          approval_id: null,
          approval_status: 'not_submitted',
          control_executed: false,
          control_intent_risk: 'L4',
          idempotency_key: approvalRequest.idempotency_key,
          approval: approvalRequest.approval,
        },
        source: source(this.settings, false),
        warnings: [
          '未配置真实控制审批系统，未创建审批单。',
          '该工具只提交审批，不执行 EMS/PCS/BMS 控制命令。',
        ],
      }
    }

    const response = await postJson({
      baseUrl: this.settings.controlApprovalServiceBaseUrl,
      endpointPath: this.settings.controlApprovalServiceEndpointPath,
      apiKey: this.settings.controlApprovalServiceApiKey,
      timeoutSeconds: this.settings.controlApprovalServiceTimeoutSeconds,
      headers: { 'Idempotency-Key': approvalRequest.idempotency_key },
      body: {
        approval_type: approvalRequest.approval.approval_type,
        approval: approvalRequest.approval,
      },
    })

    if (!response.ok) {
      return {
        status: 'error',
        message: response.statusCode
          ? `Control approval service returned HTTP ${response.statusCode}.`
          : 'Control approval service request failed.',
        data: {
          control_executed: false,
          control_intent_risk: 'L4',
          approval: approvalRequest.approval,
        },
        error: {
          code: response.errorCode ?? `HTTP_${response.statusCode}`,
          detail: response.errorText,
        },
        source: source(this.settings, true),
        warnings: ['未执行 EMS/PCS/BMS 控制命令。'],
      }
    }

    const raw = response.json
    const rawData = raw.data && typeof raw.data === 'object' ? raw.data : raw
    return {
      status: 'submitted',
      message: 'control approval submitted; no control command executed',
      data: {
        approval_id: rawData.approval_id ?? rawData.external_id ?? rawData.id,
        approval_status: rawData.status ?? 'pending',
        control_executed: false,
        control_intent_risk: 'L4',
        idempotency_key: approvalRequest.idempotency_key,
        approval: approvalRequest.approval,
        raw,
      },
      source: source(this.settings, true),
      warnings: ['该工具只提交审批，不执行 EMS/PCS/BMS 控制命令。'],
    }
  }
}

function buildRequest(request) {
  const approval = { ...ensureObject(request, 'request') }
  const approvalType = requireText(approval, 'approval_type').toLowerCase()
  if (!APPROVAL_TYPES.has(approvalType)) {
    throw new Error('approval_type must be one of control_command, parameter_change, dispatch_override, maintenance_action.')
  }
  approval.approval_type = approvalType

  requireText(approval, 'site_id')
  const targetSystem = requireText(approval, 'target_system').toUpperCase()
  if (!TARGET_SYSTEMS.has(targetSystem)) throw new Error('target_system must be one of EMS, PCS, BMS.')
  approval.target_system = targetSystem

  const command = { ...ensureObject(approval.command, 'command') }
  const commandType = requireText(command, 'command_type').toLowerCase()
  if (!COMMAND_TYPES.has(commandType)) {
    throw new Error('command.command_type must be one of reset_fault, start, stop, set_parameter, dispatch_override.')
  }
  command.command_type = commandType
  validateCommand(commandType, command, targetSystem)
  approval.command = command

  requireText(approval, 'reason', { maxLength: 4000 })
  requireText(approval, 'requested_by')
  requireText(approval, 'rollback_plan', { maxLength: 4000 })
  optionalText(approval, 'target_asset_id')
  optionalText(approval, 'expected_effect', { maxLength: 4000 })
  optionalTime(approval, 'expires_at')

  const risk = { ...ensureObject(approval.risk_assessment, 'risk_assessment') }
  risk.risk_level = 'L4'
  const impact = String(risk.possible_impact ?? '').trim()
  if (!impact) throw new Error('risk_assessment.possible_impact is required.')
  risk.possible_impact = impact
  approval.risk_assessment = risk

  if (!Array.isArray(approval.evidence) || approval.evidence.length === 0) {
    throw new Error('evidence must be a non-empty list.')
  }
  if (approval.evidence.some(item => !item || typeof item !== 'object' || Array.isArray(item))) {
    throw new Error('each evidence item must be a non-empty object.')
  }

  const idempotencyKey = String(approval.idempotency_key ?? `control-approval-${randomUUID()}`).trim()
  approval.idempotency_key = idempotencyKey
  approval.control_executed = false
  approval.control_intent_risk = 'L4'
  return {
    approval,
    idempotency_key: idempotencyKey,
  }
}

function validateCommand(commandType, command, targetSystem) {
  if (commandType === 'dispatch_override' && targetSystem !== 'EMS') {
    throw new Error('dispatch_override command requires target_system EMS.')
  }
  if (commandType === 'set_parameter') {
    requireText(command, 'parameter_name')
    if (!('proposed_value' in command)) {
      throw new Error('command.proposed_value is required for set_parameter.')
    }
  }
  if (commandType === 'reset_fault') optionalText(command, 'fault_code')
}

function optionalTime(payload, field) {
  if (!(field in payload) || payload[field] === null || payload[field] === undefined) return
  const value = String(payload[field]).trim()
  if (!Number.isFinite(Date.parse(value))) throw new Error(`${field} must be an ISO-8601 datetime string.`)
  payload[field] = value
}

function source(settings, configured) {
  return {
    system: 'control_approval_service',
    configured,
    base_url: settings.controlApprovalServiceBaseUrl || null,
    endpoint_path: settings.controlApprovalServiceEndpointPath,
  }
}
