# 如何调用 power（latest） / How to call power (latest)

- `doc_id`: `usage_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
给出 power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for power.

## 中文内容
当用户想查询最新的 power 数值时，优先调用 get_data，metric=power，query_mode=latest。

## English Content
When the user wants the latest power value, call get_data with metric=power and query_mode=latest.

## Keywords ZH
power, active_power, 总功率, 怎么查, 如何调用

## Keywords EN
power, active_power, 总功率, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
power

## Related Docs
metric_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
