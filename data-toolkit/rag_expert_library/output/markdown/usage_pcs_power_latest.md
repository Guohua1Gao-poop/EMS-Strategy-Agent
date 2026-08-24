# 如何调用 pcs_power（latest） / How to call pcs_power (latest)

- `doc_id`: `usage_pcs_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pcs_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 pcs_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for pcs_power.

## 中文内容
当用户想查询最新的 pcs_power 数值时，优先调用 get_data，metric=pcs_power，query_mode=latest。

## English Content
When the user wants the latest pcs_power value, call get_data with metric=pcs_power and query_mode=latest.

## Keywords ZH
pcs_power, pcs_active_power, pcs_total_power, 怎么查, 如何调用

## Keywords EN
pcs_power, pcs_active_power, pcs_total_power, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_power",
    "query_mode": "latest"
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
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
