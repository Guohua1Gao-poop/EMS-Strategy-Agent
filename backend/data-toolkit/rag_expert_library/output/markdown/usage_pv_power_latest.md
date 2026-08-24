# 如何调用 pv_power（latest） / How to call pv_power (latest)

- `doc_id`: `usage_pv_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pv_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 pv_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for pv_power.

## 中文内容
当用户想查询最新的 pv_power 数值时，优先调用 get_data，metric=pv_power，query_mode=latest。

## English Content
When the user wants the latest pv_power value, call get_data with metric=pv_power and query_mode=latest.

## Keywords ZH
pv_power, pv_total_power, 光伏功率, 怎么查, 如何调用

## Keywords EN
pv_power, pv_total_power, 光伏功率, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pv_power

## Related Docs
metric_pv_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
