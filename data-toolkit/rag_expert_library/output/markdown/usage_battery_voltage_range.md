# 如何查询时间段 battery_voltage / How to query battery_voltage over a time range

- `doc_id`: `usage_battery_voltage_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `battery_voltage`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 battery_voltage。

## English Summary
Explains how to query battery_voltage over a time range.

## 中文内容
当用户想查询某时间段内的 battery_voltage 变化时，调用 get_data，metric=battery_voltage，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants battery_voltage values over a time range, call get_data with metric=battery_voltage, query_mode=range, and provide start_time and end_time.

## Keywords ZH
battery_voltage, 时间段, range, 趋势

## Keywords EN
battery_voltage, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_voltage",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-20T12:00:00Z",
    "limit": 100,
    "order": "ASC"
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
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
