# 如何查询时间段 pcs_power / How to query pcs_power over a time range

- `doc_id`: `usage_pcs_power_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pcs_power`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 pcs_power。

## English Summary
Explains how to query pcs_power over a time range.

## 中文内容
当用户想查询某时间段内的 pcs_power 变化时，调用 get_data，metric=pcs_power，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants pcs_power values over a time range, call get_data with metric=pcs_power, query_mode=range, and provide start_time and end_time.

## Keywords ZH
pcs_power, 时间段, range, 趋势

## Keywords EN
pcs_power, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_power",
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
pcs_power

## Related Docs
metric_pcs_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
