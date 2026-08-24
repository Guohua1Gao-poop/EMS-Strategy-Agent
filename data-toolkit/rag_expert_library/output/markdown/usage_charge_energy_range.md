# 如何查询时间段 charge_energy / How to query charge_energy over a time range

- `doc_id`: `usage_charge_energy_range`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `charge_energy`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
说明如何按时间段查询 charge_energy。

## English Summary
Explains how to query charge_energy over a time range.

## 中文内容
当用户想查询某时间段内的 charge_energy 变化时，调用 get_data，metric=charge_energy，query_mode=range，并提供 start_time 和 end_time。

## English Content
When the user wants charge_energy values over a time range, call get_data with metric=charge_energy, query_mode=range, and provide start_time and end_time.

## Keywords ZH
charge_energy, 时间段, range, 趋势

## Keywords EN
charge_energy, time range, range, trend

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "charge_energy",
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
charge_energy

## Related Docs
metric_charge_energy

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
