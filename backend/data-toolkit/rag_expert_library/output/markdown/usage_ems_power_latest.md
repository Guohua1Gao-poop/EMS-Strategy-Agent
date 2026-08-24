# 如何调用 ems_power（latest） / How to call ems_power (latest)

- `doc_id`: `usage_ems_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `ems_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 ems_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for ems_power.

## 中文内容
当用户想查询最新的 ems_power 数值时，优先调用 get_data，metric=ems_power，query_mode=latest。

## English Content
When the user wants the latest ems_power value, call get_data with metric=ems_power and query_mode=latest.

## Keywords ZH
ems_power, grid_total_active_power, ems_active_power, 怎么查, 如何调用

## Keywords EN
ems_power, grid_total_active_power, ems_active_power, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "ems_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
ems_power

## Related Docs
metric_ems_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
