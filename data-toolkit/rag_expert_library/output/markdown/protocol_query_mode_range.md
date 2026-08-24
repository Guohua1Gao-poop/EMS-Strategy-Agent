# range 查询模式说明 / range query mode rule

- `doc_id`: `protocol_query_mode_range`
- `doc_type`: `tool_protocol`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `range`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
说明 range 模式用于查询某时间段内的时序数据。

## English Summary
Explains that range mode is used to query time-series data within a time range.

## 中文内容
range 模式必须提供 start_time 和 end_time。常用于查看 SOC、功率、电压等随时间的变化。

## English Content
range mode requires start_time and end_time. It is commonly used to inspect changes in SOC, power, voltage, and other time-series values.

## Keywords ZH
range, 时间段, 区间查询, 时序变化

## Keywords EN
range, time range, interval query, time-series

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-21T00:00:00Z",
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
soc, power, grid_voltage

## Related Docs
protocol_get_data_request, error_missing_time_range

## Source Files
TOOL_SPEC.md, DATA_METRIC_GUIDE.md
