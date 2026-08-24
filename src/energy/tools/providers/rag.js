import { invalidArgument, postJson } from './shared.js'

const ALLOWED_DOC_TYPES = new Set([
  'auto',
  'data_query',
  'metric',
  'tool_usage',
  'fault_code',
  'sop',
  'safety_rule',
  'manual',
  'case_history',
  'grid_rule',
  'market_rule',
])

const ALLOWED_ROUTES = new Set(['auto', 'expert', 'graphrag'])
const ALLOWED_METHODS = new Set(['local', 'global', 'basic', 'drift'])

const DOC_TYPE_ALIASES = aliasMap([
  ['automatic', 'auto'],
  ['default', 'auto'],
  ['自动', 'auto'],
  ['默认', 'auto'],
  ['数据查询', 'data_query'],
  ['数据检索', 'data_query'],
  ['查询工具', 'data_query'],
  ['指标', 'metric'],
  ['指标计算', 'metric'],
  ['工具使用', 'tool_usage'],
  ['工具说明', 'tool_usage'],
  ['故障码', 'fault_code'],
  ['故障代码', 'fault_code'],
  ['故障', 'fault_code'],
  ['告警', 'fault_code'],
  ['报警', 'fault_code'],
  ['alarm', 'fault_code'],
  ['warning', 'fault_code'],
  ['standard operating procedure', 'sop'],
  ['操作规程', 'sop'],
  ['标准作业程序', 'sop'],
  ['排查流程', 'sop'],
  ['处理流程', 'sop'],
  ['排除方法', 'sop'],
  ['安全规则', 'safety_rule'],
  ['安全规范', 'safety_rule'],
  ['安全规程', 'safety_rule'],
  ['手册', 'manual'],
  ['产品手册', 'manual'],
  ['说明书', 'manual'],
  ['manuals', 'manual'],
  ['历史案例', 'case_history'],
  ['案例', 'case_history'],
  ['case', 'case_history'],
  ['并网规则', 'grid_rule'],
  ['电网规则', 'grid_rule'],
  ['grid code', 'grid_rule'],
  ['市场规则', 'market_rule'],
  ['电力市场规则', 'market_rule'],
  ['market rules', 'market_rule'],
])

const ROUTE_ALIASES = aliasMap([
  ['automatic', 'auto'],
  ['default', 'auto'],
  ['自动', 'auto'],
  ['默认', 'auto'],
  ['专家', 'expert'],
  ['专家模式', 'expert'],
  ['expert mode', 'expert'],
  ['graph_rag', 'graphrag'],
  ['graph rag', 'graphrag'],
  ['knowledge graph', 'graphrag'],
  ['知识图谱', 'graphrag'],
  ['图谱检索', 'graphrag'],
  ['图检索', 'graphrag'],
])

const METHOD_ALIASES = aliasMap([
  ['本地', 'local'],
  ['局部', 'local'],
  ['局部检索', 'local'],
  ['local search', 'local'],
  ['全局', 'global'],
  ['全局检索', 'global'],
  ['global search', 'global'],
  ['基础', 'basic'],
  ['基础检索', 'basic'],
  ['阈值', 'basic'],
  ['限值', 'basic'],
  ['basic search', 'basic'],
  ['漂移', 'drift'],
  ['漂移检索', 'drift'],
  ['drift search', 'drift'],
])

const PARTIAL_COVERAGE = {
  case_history: '当前 RAG API 未暴露独立历史案例库，结果来自 GraphRAG 综合知识。',
  grid_rule: '当前测试显示并网规则覆盖可能不足，结果需要人工复核。',
  market_rule: '当前 RAG API 未暴露独立市场规则库，结果需要人工复核。',
  manual: '产品手册覆盖取决于知识库导入内容，结果需要结合文档来源复核。',
}

export class RagProvider {
  constructor(settings) {
    this.settings = settings
  }

  async search({ query, top_k: topK = 5, filters = {} }) {
    let request
    try {
      request = buildRequest({ query, topK, filters })
    } catch (error) {
      return invalidArgument(error.message)
    }

    const response = await postJson({
      baseUrl: this.settings.ragApiBaseUrl,
      endpointPath: '/query/graphrag',
      timeoutSeconds: this.settings.ragApiTimeoutSeconds,
      body: {
        question: request.query,
        method: request.method,
        community_level: request.communityLevel,
      },
    })

    if (!response.ok) {
      return {
        status: 'error',
        message: response.statusCode
          ? `RAG API returned HTTP ${response.statusCode}.`
          : 'RAG API request failed.',
        data: {
          query: request.query,
          route: 'graphrag',
          doc_type: request.docType,
          method: request.method,
          community_level: request.communityLevel,
        },
        error: {
          code: response.errorCode ?? `HTTP_${response.statusCode}`,
          detail: response.errorText,
        },
        source: source(this.settings),
        warnings: request.warnings,
      }
    }

    const raw = response.json
    const answer = raw.answer ?? raw.data?.answer ?? ''
    return {
      status: 'ok',
      message: 'rag search succeeded',
      data: {
        query: request.query,
        route: 'graphrag',
        doc_type: request.docType,
        answer,
        results: [
          {
            doc_id: 'graphrag_answer',
            title: 'GraphRAG analysis',
            doc_type: request.docType,
            content: answer,
            score: null,
            metadata: {
              method: raw.method ?? request.method,
              community_level: request.communityLevel,
            },
          },
        ],
        raw,
      },
      source: source(this.settings),
      warnings: request.warnings,
    }
  }
}

export function buildRequest({ query, topK, filters }) {
  const queryText = String(query ?? '').trim()
  if (!queryText) throw new Error('query is required.')
  if (queryText.length > 2000) throw new Error('query must be 2000 characters or fewer.')

  const normalizedTopK = Math.min(Math.max(Number.parseInt(topK ?? 5, 10), 1), 10)
  if (!Number.isFinite(normalizedTopK)) throw new Error('top_k must be an integer.')
  if (!filters || typeof filters !== 'object' || Array.isArray(filters)) throw new Error('filters must be an object.')

  const docType = normalizeOption(filters.doc_type, 'auto', DOC_TYPE_ALIASES)
  const route = normalizeOption(filters.route, 'auto', ROUTE_ALIASES)
  const method = normalizeOption(filters.method, inferMethod(queryText), METHOD_ALIASES)
  const communityLevel = Number.parseInt(filters.community_level ?? 2, 10)

  if (!ALLOWED_DOC_TYPES.has(docType)) throw new Error(`unsupported doc_type: ${docType}`)
  if (!ALLOWED_ROUTES.has(route)) throw new Error(`unsupported route: ${route}`)
  if (!ALLOWED_METHODS.has(method)) throw new Error('method must be local, global, basic, or drift.')
  if (!Number.isFinite(communityLevel) || communityLevel < 0) {
    throw new Error('community_level must be >= 0.')
  }

  const warnings = []
  if (PARTIAL_COVERAGE[docType]) warnings.push(PARTIAL_COVERAGE[docType])
  return {
    query: queryText,
    topK: normalizedTopK,
    docType,
    route: 'graphrag',
    method,
    communityLevel,
    warnings,
  }
}

function normalizeOption(value, fallback, aliases) {
  const text = String(value ?? fallback).trim()
  if (!text) return fallback
  const normalized = normalizeAliasKey(text)
  return aliases.get(normalized) ?? normalized
}

function aliasMap(entries) {
  return new Map(entries.map(([key, value]) => [normalizeAliasKey(key), value]))
}

function normalizeAliasKey(value) {
  return String(value)
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_')
}

function inferMethod(query) {
  const lowered = query.toLowerCase()
  const keywords = ['threshold', 'limit', 'upper', 'lower', '阈值', '限值', '上下限', '上限', '下限', '保护值']
  return keywords.some(keyword => lowered.includes(keyword)) ? 'basic' : 'local'
}

function source(settings) {
  return {
    system: 'GraphRAG API',
    base_url: settings.ragApiBaseUrl.replace(/\/$/, ''),
    endpoint: '/query/graphrag',
  }
}
