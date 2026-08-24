const SUPPORTED_METRICS = new Set(['revenue_gap', 'availability', 'rte'])

export function calculateMetric(metricName, inputs) {
  const metric = String(metricName ?? '').trim().toLowerCase()
  if (!SUPPORTED_METRICS.has(metric)) {
    return {
      status: 'unsupported_metric',
      metric: metric || metricName,
      message: 'Only revenue_gap, availability, and rte are supported in this version.',
      data: null,
      error: {
        code: 'UnsupportedMetric',
        detail: 'Supported metric_name values: revenue_gap, availability, rte.',
      },
      warnings: [],
    }
  }

  if (!isPlainObject(inputs)) {
    return invalidArgument(metric, 'inputs must be an object.')
  }

  try {
    if (metric === 'revenue_gap') return calculateRevenueGap(inputs)
    if (metric === 'availability') return calculateAvailability(inputs)
    if (metric === 'rte') return calculateRte(inputs)
  } catch (error) {
    return invalidArgument(metric, error.message)
  }

  return invalidArgument(metric, 'unsupported calculation path.')
}

function calculateRevenueGap(inputs) {
  const planned = requireNumber(inputs, 'planned_revenue')
  const actual = requireNumber(inputs, 'actual_revenue')
  if (planned <= 0) throw new Error('planned_revenue must be greater than 0.')

  const gap = actual - planned
  const gapRatio = gap / planned
  const currency = optionalText(inputs, 'currency')
  return {
    status: 'ok',
    metric: 'revenue_gap',
    formula: 'actual_revenue - planned_revenue; gap_ratio = gap / planned_revenue',
    unit: {
      gap: currency || 'same_as_input',
      gap_ratio: 'ratio',
    },
    data: {
      planned_revenue: planned,
      actual_revenue: actual,
      gap,
      gap_ratio: gapRatio,
      gap_ratio_percent: gapRatio * 100,
      currency,
    },
    warnings: [],
  }
}

function calculateAvailability(inputs) {
  const availableHours = requireNumber(inputs, 'available_hours')
  const totalHours = requireNumber(inputs, 'total_hours')
  if (totalHours <= 0) throw new Error('total_hours must be greater than 0.')
  if (availableHours < 0) throw new Error('available_hours must be greater than or equal to 0.')
  if (availableHours > totalHours) {
    throw new Error('available_hours must be less than or equal to total_hours.')
  }

  const availability = availableHours / totalHours
  return {
    status: 'ok',
    metric: 'availability',
    formula: 'available_hours / total_hours',
    unit: {
      availability: 'ratio',
    },
    data: {
      availability,
      availability_percent: availability * 100,
      available_hours: availableHours,
      total_hours: totalHours,
    },
    warnings: [],
  }
}

function calculateRte(inputs) {
  const chargeEnergy = requireNumber(inputs, 'charge_energy')
  const dischargeEnergy = requireNumber(inputs, 'discharge_energy')
  if (chargeEnergy <= 0) throw new Error('charge_energy must be greater than 0.')
  if (dischargeEnergy < 0) throw new Error('discharge_energy must be greater than or equal to 0.')

  const rte = dischargeEnergy / chargeEnergy
  const energyUnit = optionalText(inputs, 'unit') || optionalText(inputs, 'energy_unit')
  return {
    status: 'ok',
    metric: 'rte',
    formula: 'discharge_energy / charge_energy',
    unit: {
      rte: 'ratio',
      energy: energyUnit || 'same_as_input',
    },
    data: {
      rte,
      rte_percent: rte * 100,
      discharge_energy: dischargeEnergy,
      charge_energy: chargeEnergy,
      energy_unit: energyUnit,
    },
    warnings: [],
  }
}

function requireNumber(inputs, field) {
  if (!(field in inputs) || inputs[field] === null || inputs[field] === '') {
    throw new Error(`${field} is required.`)
  }
  if (typeof inputs[field] === 'boolean') throw new Error(`${field} must be a number.`)
  const number = Number(inputs[field])
  if (!Number.isFinite(number)) throw new Error(`${field} must be a finite number.`)
  return number
}

function optionalText(inputs, field) {
  if (!(field in inputs) || inputs[field] === null) return null
  const value = String(inputs[field]).trim()
  return value || null
}

function invalidArgument(metric, message) {
  return {
    status: 'invalid_argument',
    metric,
    message,
    data: null,
    error: {
      code: 'InvalidArgument',
      detail: message,
    },
    warnings: [],
  }
}

function isPlainObject(value) {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}
