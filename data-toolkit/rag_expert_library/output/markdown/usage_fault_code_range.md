# 如何查询时间段 fault_code / How to query fault_code over a time range

- `doc_id`: `usage_fault_code_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `fault_code`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 fault_code。

## English Summary
Explains how to query fault_code over a time range.

## 中文内容
当用户想查询某时间段内的 fault_code 变化时，调用 get_data，metric=fault_code，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants fault_code values over a time range, call get_data with metric=fault_code, query_mode=range, and provide start_time and end_time.

## Keywords ZH
fault_code, 时间段, range, 趋势

## Keywords EN
fault_code, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "fault_code",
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
fault_code

## Related Docs
metric_fault_code

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
