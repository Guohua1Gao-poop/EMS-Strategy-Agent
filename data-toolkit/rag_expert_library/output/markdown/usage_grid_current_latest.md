# 如何调用 grid_current（latest） / How to call grid_current (latest)

- `doc_id`: `usage_grid_current_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `grid_current`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 grid_current 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for grid_current.

## 中文内容
当用户想查询最新的 grid_current 数值时，优先调用 get_data，metric=grid_current，query_mode=latest。

## English Content
When the user wants the latest grid_current value, call get_data with metric=grid_current and query_mode=latest.

## Keywords ZH
grid_current, current, grid_phase_current, 怎么查, 如何调用

## Keywords EN
grid_current, current, grid_phase_current, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_current",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_current

## Related Docs
metric_grid_current

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
