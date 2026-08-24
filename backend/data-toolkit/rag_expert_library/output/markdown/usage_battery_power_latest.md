# 如何调用 battery_power（latest） / How to call battery_power (latest)

- `doc_id`: `usage_battery_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `battery_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 battery_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for battery_power.

## 中文内容
当用户想查询最新的 battery_power 数值时，优先调用 get_data，metric=battery_power，query_mode=latest。

## English Content
When the user wants the latest battery_power value, call get_data with metric=battery_power and query_mode=latest.

## Keywords ZH
battery_power, battery_total_power, battery_active_power, 怎么查, 如何调用

## Keywords EN
battery_power, battery_total_power, battery_active_power, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_power

## Related Docs
metric_battery_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
