import { calculateMetric } from './calculations.js'
import { TOOL_SCHEMAS } from './schemas.js'
import { BusinessDbProvider } from './providers/businessDb.js'
import { TimeSeriesProvider, TimeSeriesTrendProvider } from './providers/timeseries.js'
import { DerivedMetricProvider, DerivedMetricTrendProvider } from './providers/derivedMetrics.js'
import { RagProvider } from './providers/rag.js'
import { ForecastProvider } from './providers/forecast.js'
import { OpenMeteoProvider } from './providers/openMeteo.js'
import { EntsoePriceProvider } from './providers/entsoe.js'
import { WorkflowProvider } from './providers/workflow.js'
import { ControlApprovalProvider } from './providers/controlApproval.js'

export function createEnergyStorageTools(settings) {
  const businessDb = new BusinessDbProvider(settings)
  const timeseries = new TimeSeriesProvider(settings)
  const timeseriesTrend = new TimeSeriesTrendProvider(settings)
  const derivedMetric = new DerivedMetricProvider(settings)
  const derivedMetricTrend = new DerivedMetricTrendProvider(settings)
  const rag = new RagProvider(settings)
  const forecast = new ForecastProvider(settings)
  const openMeteo = new OpenMeteoProvider(settings)
  const entsoePrice = new EntsoePriceProvider(settings)
  const workflow = new WorkflowProvider(settings)
  const control = new ControlApprovalProvider(settings)

  return [
    tool('business_db_query', (args, context) => businessDb.query(args, context)),
    tool('timeseries_query', (args, context) => timeseries.query(args, context)),
    tool('timeseries_trend_query', (args, context) => timeseriesTrend.query(args, context)),
    tool('derived_metric_query', (args, context) => derivedMetric.query(args, context)),
    tool('derived_metric_trend_query', (args, context) => derivedMetricTrend.query(args, context)),
    tool('rag_search', args => rag.search(args)),
    tool('forecast_query', (args, context) => forecast.query(args, context)),
    tool('open_meteo_query', args => openMeteo.query(args)),
    tool('entsoe_price_query', args => entsoePrice.query(args)),
    tool('calculate_metric', args => calculateMetric(args.metric_name, args.inputs ?? {})),
    tool('workflow_action', args => workflow.execute(args), { destructive: true }),
    tool('submit_control_approval', args => control.submit(args), { destructive: true }),
  ]
}

function tool(name, execute, options = {}) {
  const schema = TOOL_SCHEMAS[name]
  return {
    name,
    description: schema.description,
    inputSchema: schema.inputSchema,
    riskLevel: schema.riskLevel,
    isConcurrencySafe() {
      return !options.destructive
    },
    isDestructive() {
      return false
    },
    async execute(input, context) {
      return execute(input, context)
    },
    mapResult(raw) {
      return formatToolResult(raw)
    },
  }
}

export function formatToolResult(raw) {
  if (typeof raw === 'string') return raw
  return JSON.stringify(raw, null, 2)
}
