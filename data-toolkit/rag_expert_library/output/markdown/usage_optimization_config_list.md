# 如何调用 optimization_config（list） / How to call optimization_config (list)

- `doc_id`: `usage_optimization_config_list`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `optimization_config`
- `query_mode`: `list`
- `category`: `table`
- `priority`: `medium`

## 中文摘要
给出 optimization_config 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for optimization_config.

## 中文内容
当用户想查询 optimization_config 对应的记录列表时，调用 get_data，metric=optimization_config，query_mode=list。

## English Content
When the user wants a record list for optimization_config, call get_data with metric=optimization_config and query_mode=list.

## Keywords ZH
optimization_config, site_optimization, optimization, 怎么查, 如何调用

## Keywords EN
optimization_config, site_optimization, optimization, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "optimization_config",
    "query_mode": "list",
    "limit": 20
  }
}
```

## Example Response
```json
null
```

## Related Metrics
optimization_config

## Related Docs
metric_optimization_config

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
