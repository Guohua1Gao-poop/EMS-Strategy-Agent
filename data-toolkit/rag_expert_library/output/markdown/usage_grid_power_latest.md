# 如何调用 grid_power（latest） / How to call grid_power (latest)

- `doc_id`: `usage_grid_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `grid_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 grid_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for grid_power.

## 中文内容
当用户想查询最新的 grid_power 数值时，优先调用 get_data，metric=grid_power，query_mode=latest。

## English Content
When the user wants the latest grid_power value, call get_data with metric=grid_power and query_mode=latest.

## Keywords ZH
grid_power, grid_active_power, grid_side_power, 怎么查, 如何调用

## Keywords EN
grid_power, grid_active_power, grid_side_power, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_power

## Related Docs
metric_grid_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
