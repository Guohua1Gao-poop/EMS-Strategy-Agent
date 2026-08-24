# 如何调用 battery_current（latest） / How to call battery_current (latest)

- `doc_id`: `usage_battery_current_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `battery_current`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 battery_current 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for battery_current.

## 中文内容
当用户想查询最新的 battery_current 数值时，优先调用 get_data，metric=battery_current，query_mode=latest。

## English Content
When the user wants the latest battery_current value, call get_data with metric=battery_current and query_mode=latest.

## Keywords ZH
battery_current, total_current, battery_total_current, 怎么查, 如何调用

## Keywords EN
battery_current, total_current, battery_total_current, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_current",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_current

## Related Docs
metric_battery_current

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
