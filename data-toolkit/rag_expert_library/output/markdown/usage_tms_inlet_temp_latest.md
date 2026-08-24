# 如何调用 tms_inlet_temp（latest） / How to call tms_inlet_temp (latest)

- `doc_id`: `usage_tms_inlet_temp_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `tms_inlet_temp`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 tms_inlet_temp 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for tms_inlet_temp.

## 中文内容
当用户想查询最新的 tms_inlet_temp 数值时，优先调用 get_data，metric=tms_inlet_temp，query_mode=latest。

## English Content
When the user wants the latest tms_inlet_temp value, call get_data with metric=tms_inlet_temp and query_mode=latest.

## Keywords ZH
tms_inlet_temp, inlet_temp, tms_temp_in, 怎么查, 如何调用

## Keywords EN
tms_inlet_temp, inlet_temp, tms_temp_in, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "tms_inlet_temp",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
tms_inlet_temp

## Related Docs
metric_tms_inlet_temp

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
