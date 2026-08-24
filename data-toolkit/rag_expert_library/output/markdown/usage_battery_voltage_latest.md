# 如何调用 battery_voltage（latest） / How to call battery_voltage (latest)

- `doc_id`: `usage_battery_voltage_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `battery_voltage`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 battery_voltage 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for battery_voltage.

## 中文内容
当用户想查询最新的 battery_voltage 数值时，优先调用 get_data，metric=battery_voltage，query_mode=latest。

## English Content
When the user wants the latest battery_voltage value, call get_data with metric=battery_voltage and query_mode=latest.

## Keywords ZH
battery_voltage, total_voltage, battery_total_voltage, 怎么查, 如何调用

## Keywords EN
battery_voltage, total_voltage, battery_total_voltage, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_voltage",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_voltage

## Related Docs
metric_battery_voltage

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
