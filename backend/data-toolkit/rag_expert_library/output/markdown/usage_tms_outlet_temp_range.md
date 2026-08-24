# 如何查询时间段 tms_outlet_temp / How to query tms_outlet_temp over a time range

- `doc_id`: `usage_tms_outlet_temp_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `tms_outlet_temp`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 tms_outlet_temp。

## English Summary
Explains how to query tms_outlet_temp over a time range.

## 中文内容
当用户想查询某时间段内的 tms_outlet_temp 变化时，调用 get_data，metric=tms_outlet_temp，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants tms_outlet_temp values over a time range, call get_data with metric=tms_outlet_temp, query_mode=range, and provide start_time and end_time.

## Keywords ZH
tms_outlet_temp, 时间段, range, 趋势

## Keywords EN
tms_outlet_temp, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "tms_outlet_temp",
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
tms_outlet_temp

## Related Docs
metric_tms_outlet_temp

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
