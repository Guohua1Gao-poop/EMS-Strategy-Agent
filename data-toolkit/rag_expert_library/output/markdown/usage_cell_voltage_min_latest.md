# 如何调用 cell_voltage_min（latest） / How to call cell_voltage_min (latest)

- `doc_id`: `usage_cell_voltage_min_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `cell_voltage_min`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 cell_voltage_min 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for cell_voltage_min.

## 中文内容
当用户想查询最新的 cell_voltage_min 数值时，优先调用 get_data，metric=cell_voltage_min，query_mode=latest。

## English Content
When the user wants the latest cell_voltage_min value, call get_data with metric=cell_voltage_min and query_mode=latest.

## Keywords ZH
cell_voltage_min, min_cell_voltage, cell_voltage_min_value, 怎么查, 如何调用

## Keywords EN
cell_voltage_min, min_cell_voltage, cell_voltage_min_value, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_voltage_min",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
cell_voltage_min

## Related Docs
metric_cell_voltage_min

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
