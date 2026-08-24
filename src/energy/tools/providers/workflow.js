import { randomUUID } from 'node:crypto'
import { ensureObject, invalidArgument, optionalText, postJson, requireText, validateIsoRange } from './shared.js'

const ALLOWED_ACTIONS = new Set(['create_work_order', 'notify_operator', 'submit_approval', 'generate_report'])
const PRIORITIES = new Set(['P1', 'P2', 'P3', 'P4'])
const CHANNELS = new Set(['email', 'sms', 'webhook', 'feishu', 'teams'])
const SEVERITIES = new Set(['info', 'minor', 'major', 'critical'])
const APPROVAL_TYPES = new Set(['dispatch_change', 'parameter_change', 'control_command', 'maintenance_exception'])
const REPORT_TYPES = new Set(['daily_site_report', 'weekly_site_report', 'monthly_site_report', 'fault_report', 'revenue_report', 'health_report'])
const REPORT_FORMATS = new Set(['pdf', 'docx', 'html', 'json'])

export class WorkflowProvider {
  constructor(settings) {
    this.settings = settings
  }

  async execute({ action, payload = {} }) {
    let request
    try {
      request = buildRequest({ action, payload })
    } catch (error) {
      return invalidArgument(error.message)
    }

    if (!this.settings.workflowServiceBaseUrl) {
      return {
        status: 'not_configured',
        message: 'workflow_action interface is ready, but workflow service is not configured.',
        data: {
          action: request.action,
          preview: true,
          idempotency_key: request.idempotency_key,
          payload: request.payload,
        },
        source: source(this.settings, false),
        warnings: ['未配置真实流程系统，未执行外部写操作。'],
      }
    }

    const response = await postJson({
      baseUrl: this.settings.workflowServiceBaseUrl,
      endpointPath: this.settings.workflowServiceEndpointPath,
      apiKey: this.settings.workflowServiceApiKey,
      timeoutSeconds: this.settings.workflowServiceTimeoutSeconds,
      headers: { 'Idempotency-Key': request.idempotency_key },
      body: {
        action: request.action,
        payload: request.payload,
      },
    })
    if (!response.ok) {
      return {
        status: 'error',
        message: response.statusCode
          ? `Workflow service returned HTTP ${response.statusCode}.`
          : 'Workflow service request failed.',
        data: request,
        error: {
          code: response.errorCode ?? `HTTP_${response.statusCode}`,
          detail: response.errorText,
        },
        source: source(this.settings, true),
        warnings: [],
      }
    }

    const raw = response.json
    const rawData = raw.data && typeof raw.data === 'object' ? raw.data : raw
    return {
      status: 'ok',
      message: 'workflow action executed',
      data: {
        action: request.action,
        external_id: rawData.external_id ?? rawData.id,
        status: rawData.status,
        idempotency_key: request.idempotency_key,
        payload: request.payload,
        raw,
      },
      source: source(this.settings, true),
      warnings: [],
    }
  }
}

function buildRequest({ action, payload }) {
  const normalizedAction = String(action ?? '').trim()
  if (!normalizedAction) throw new Error('action is required.')
  if (!ALLOWED_ACTIONS.has(normalizedAction)) throw new Error(`unsupported workflow action: ${normalizedAction}`)
  const normalizedPayload = { ...ensureObject(payload, 'payload') }
  if (normalizedAction === 'create_work_order') validateCreateWorkOrder(normalizedPayload)
  if (normalizedAction === 'notify_operator') validateNotifyOperator(normalizedPayload)
  if (normalizedAction === 'submit_approval') validateSubmitApproval(normalizedPayload)
  if (normalizedAction === 'generate_report') validateGenerateReport(normalizedPayload)
  const idempotencyKey = String(normalizedPayload.idempotency_key ?? `workflow-${randomUUID()}`).trim()
  normalizedPayload.idempotency_key = idempotencyKey
  return {
    action: normalizedAction,
    payload: normalizedPayload,
    idempotency_key: idempotencyKey,
  }
}

function validateCreateWorkOrder(payload) {
  requireText(payload, 'site_id')
  requireText(payload, 'title', { maxLength: 200 })
  requireText(payload, 'description', { maxLength: 4000 })
  const priority = requireText(payload, 'priority').toUpperCase()
  if (!PRIORITIES.has(priority)) throw new Error('priority must be one of P1, P2, P3, P4.')
  payload.priority = priority
  optionalText(payload, 'asset_id')
  optionalText(payload, 'category')
  optionalText(payload, 'suggested_assignee_role')
  optionalList(payload, 'evidence')
}

function validateNotifyOperator(payload) {
  requireText(payload, 'site_id')
  const channel = requireText(payload, 'channel').toLowerCase()
  if (!CHANNELS.has(channel)) throw new Error('channel must be one of email, sms, webhook, feishu, teams.')
  payload.channel = channel
  if (!Array.isArray(payload.recipients) || payload.recipients.length === 0) {
    throw new Error('recipients must be a non-empty list.')
  }
  if (payload.recipients.some(item => !String(item).trim())) {
    throw new Error('recipients must not contain empty values.')
  }
  requireText(payload, 'title', { maxLength: 200 })
  requireText(payload, 'message', { maxLength: 4000 })
  const severity = requireText(payload, 'severity').toLowerCase()
  if (!SEVERITIES.has(severity)) throw new Error('severity must be one of info, minor, major, critical.')
  payload.severity = severity
}

function validateSubmitApproval(payload) {
  requireText(payload, 'site_id')
  const approvalType = requireText(payload, 'approval_type').toLowerCase()
  if (!APPROVAL_TYPES.has(approvalType)) {
    throw new Error('approval_type must be one of dispatch_change, parameter_change, control_command, maintenance_exception.')
  }
  payload.approval_type = approvalType
  requireText(payload, 'title', { maxLength: 200 })
  requireText(payload, 'reason', { maxLength: 4000 })
  requireText(payload, 'requested_by')
  if (!payload.details || typeof payload.details !== 'object' || Array.isArray(payload.details)) {
    throw new Error('details must be a non-empty object.')
  }
  optionalList(payload, 'evidence')
}

function validateGenerateReport(payload) {
  const reportType = requireText(payload, 'report_type').toLowerCase()
  if (!REPORT_TYPES.has(reportType)) {
    throw new Error('report_type must be one of daily_site_report, weekly_site_report, monthly_site_report, fault_report, revenue_report, health_report.')
  }
  payload.report_type = reportType
  requireText(payload, 'site_id')
  const start = requireText(payload, 'start')
  const end = requireText(payload, 'end')
  validateIsoRange(start, end)
  const format = requireText(payload, 'format').toLowerCase()
  if (!REPORT_FORMATS.has(format)) throw new Error('format must be one of pdf, docx, html, json.')
  payload.format = format
  if (!payload.content || typeof payload.content !== 'object' || Array.isArray(payload.content)) {
    throw new Error('content must be an object.')
  }
}

function optionalList(payload, field) {
  if (!(field in payload) || payload[field] === null || payload[field] === undefined) return
  if (!Array.isArray(payload[field])) throw new Error(`${field} must be a list.`)
}

function source(settings, configured) {
  return {
    system: 'workflow_service',
    configured,
    base_url: settings.workflowServiceBaseUrl || null,
    endpoint_path: settings.workflowServiceEndpointPath,
  }
}
