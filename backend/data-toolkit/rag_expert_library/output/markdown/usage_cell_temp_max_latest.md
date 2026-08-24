# 如何调用 cell_temp_max（latest） / How to call cell_temp_max (latest)

- `doc_id`: `usage_cell_temp_max_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `cell_temp_max`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 cell_temp_max 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for cell_temp_max.

## 中文内容
当用户想查询最新的 cell_temp_max 数值时，优先调用 get_data，metric=cell_temp_max，query_mode=latest。

## English Content
When the user wants the latest cell_temp_max value, call get_data with metric=cell_temp_max and query_mode=latest.

## Keywords ZH
cell_temp_max, max_cell_temp, cell_temp_max_value, 怎么查, 如何调用

## Keywords EN
cell_temp_max, max_cell_temp, cell_temp_max_value, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_temp_max",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
cell_temp_max

## Related Docs
metric_cell_temp_max

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
