# RAG 专家库条目 Schema / RAG Expert Library Entry Schema

## 1. 目标 / Goal

本专家库用于指导 LLM 如何正确理解并调用 `get_data` 及其相关底层工具。  
This expert library is designed to help an LLM understand and correctly use `get_data` and its related underlying tools.

设计目标：

- 完整覆盖工具协议 / Complete tool protocol coverage
- 完整覆盖 metric 语义 / Complete metric semantic coverage
- 覆盖常见调用场景 / Cover common invocation scenarios
- 覆盖错误恢复与回退策略 / Cover error recovery and fallback strategies
- 支持中英文检索 / Support both Chinese and English retrieval

---

## 2. 条目类型 / Entry Types

每条知识条目必须属于以下类型之一：  
Each knowledge entry must belong to one of the following types:

- `tool_protocol`
- `metric_definition`
- `usage_scenario`
- `example_request`
- `error_recovery`
- `coverage_status`

---

## 3. 标准字段 / Standard Fields

每条知识建议使用以下结构：  
Each knowledge item should follow the structure below:

```json
{
  "doc_id": "unique_id",
  "doc_type": "metric_definition",
  "title_zh": "中文标题",
  "title_en": "English title",
  "summary_zh": "中文摘要",
  "summary_en": "English summary",
  "keywords_zh": ["关键词1", "关键词2"],
  "keywords_en": ["keyword1", "keyword2"],
  "tool": "get_data",
  "metric": "soc",
  "query_mode": "latest",
  "category": "timeseries",
  "source_files": ["metric_catalog.json", "DATA_METRIC_GUIDE.md"],
  "content_zh": "中文正文",
  "content_en": "English body",
  "example_request": {},
  "example_response": {},
  "related_metrics": ["soc", "soh"],
  "related_docs": ["usage_soc_latest", "metric_soc"],
  "priority": "high"
}
```

---

## 4. 字段说明 / Field Definitions

### `doc_id`
- 中文：全库唯一 ID，稳定且可追踪
- English: Stable globally unique entry ID

### `doc_type`
- 中文：条目类别
- English: Entry category

### `title_zh` / `title_en`
- 中文：中英文标题，便于双语检索
- English: Bilingual titles for retrieval

### `summary_zh` / `summary_en`
- 中文：一句话摘要，适合 rerank
- English: One-sentence summary for retrieval and reranking

### `keywords_zh` / `keywords_en`
- 中文：关键词与同义词
- English: Keywords, aliases, synonyms

### `tool`
- 中文：当前主要工具，通常为 `get_data`
- English: Main tool, usually `get_data`

### `metric`
- 中文：若条目与某个 metric 直接相关，则写 metric 名
- English: Metric name if directly relevant

### `query_mode`
- 中文：若条目与某种查询模式直接相关，则写 `latest/range/list`
- English: Query mode if directly relevant

### `category`
- 中文：时序类或表类
- English: `timeseries` or `table`

### `source_files`
- 中文：来源文件，便于回溯
- English: Source files for traceability

### `content_zh` / `content_en`
- 中文：条目完整正文
- English: Full bilingual body text

### `example_request`
- 中文：建议保留结构化 JSON 请求模板
- English: Structured JSON request template

### `example_response`
- 中文：建议保留结构化 JSON 响应模板
- English: Structured JSON response template

### `related_metrics`
- 中文：相关指标，用于扩展检索上下文
- English: Related metrics for context expansion

### `related_docs`
- 中文：相关条目 ID
- English: Related document IDs

### `priority`
- 中文：`high/medium/low`
- English: importance level

---

## 5. 推荐切分规则 / Recommended Chunking Rules

### 5.1 按问题切分 / Question-centered chunking

每条知识只回答一个核心问题。  
Each knowledge entry should answer one core question.

例如 / Examples:

- 如何查询最新 SOC / How to query latest SOC
- 如何查询时间段功率 / How to query power over a time range
- `query_mode=range` 必须带什么参数 / What parameters are required for `query_mode=range`

### 5.2 不按整篇文档直接入库 / Do not ingest whole documents as one chunk

长文档应拆成多个问题导向条目。  
Long documents should be split into question-oriented entries.

### 5.3 保留结构化示例 / Keep structured examples

每个场景尽量附带一条 `example_request`。  
Each scenario should include an `example_request` whenever possible.

---

## 6. 必须覆盖的知识面 / Required Coverage

专家库至少应覆盖：

- `get_data` 协议说明 / protocol
- `query_mode` 规则 / query mode rules
- 参数说明 / argument definitions
- 成功与失败响应 / success and error responses
- 所有已支持 metric / all supported metrics
- 高频场景调用模板 / high-frequency invocation templates
- 错误恢复策略 / recovery strategies
- 覆盖边界与回退路径 / coverage boundaries and fallbacks

---

## 7. 当前实现策略 / Current Implementation Strategy

当前生成器会自动产出三大类知识：

- 协议类 / protocol entries
- metric 定义类 / metric definition entries
- 使用场景类 / usage scenario entries

同时生成：

- JSONL 数据集 / JSONL dataset
- 按条目拆分的 Markdown 文件 / per-entry Markdown files
