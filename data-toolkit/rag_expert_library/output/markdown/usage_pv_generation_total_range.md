# 如何查询时间段 pv_generation_total / How to query pv_generation_total over a time range

- `doc_id`: `usage_pv_generation_total_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pv_generation_total`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 pv_generation_total。

## English Summary
Explains how to query pv_generation_total over a time range.

## 中文内容
当用户想查询某时间段内的 pv_generation_total 变化时，调用 get_data，metric=pv_generation_total，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants pv_generation_total values over a time range, call get_data with metric=pv_generation_total, query_mode=range, and provide start_time and end_time.

## Keywords ZH
pv_generation_total, 时间段, range, 趋势

## Keywords EN
pv_generation_total, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_total",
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
pv_generation_total

## Related Docs
metric_pv_generation_total

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
