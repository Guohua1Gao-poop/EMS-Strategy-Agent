# 如何调用 grid_voltage（latest） / How to call grid_voltage (latest)

- `doc_id`: `usage_grid_voltage_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `grid_voltage`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 grid_voltage 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for grid_voltage.

## 中文内容
当用户想查询最新的 grid_voltage 数值时，优先调用 get_data，metric=grid_voltage，query_mode=latest。

## English Content
When the user wants the latest grid_voltage value, call get_data with metric=grid_voltage and query_mode=latest.

## Keywords ZH
grid_voltage, voltage, grid_phase_voltage, 怎么查, 如何调用

## Keywords EN
grid_voltage, voltage, grid_phase_voltage, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_voltage

## Related Docs
metric_grid_voltage

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
