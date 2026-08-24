# 如何查询时间段 insulation_resistance / How to query insulation_resistance over a time range

- `doc_id`: `usage_insulation_resistance_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `insulation_resistance`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 insulation_resistance。

## English Summary
Explains how to query insulation_resistance over a time range.

## 中文内容
当用户想查询某时间段内的 insulation_resistance 变化时，调用 get_data，metric=insulation_resistance，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants insulation_resistance values over a time range, call get_data with metric=insulation_resistance, query_mode=range, and provide start_time and end_time.

## Keywords ZH
insulation_resistance, 时间段, range, 趋势

## Keywords EN
insulation_resistance, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "insulation_resistance",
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
insulation_resistance

## Related Docs
metric_insulation_resistance

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
