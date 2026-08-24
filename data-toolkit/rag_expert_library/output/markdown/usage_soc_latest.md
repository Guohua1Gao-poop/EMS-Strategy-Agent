# 如何调用 soc（latest） / How to call soc (latest)

- `doc_id`: `usage_soc_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `soc`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
给出 soc 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for soc.

## 中文内容
当用户想查询最新的 soc 数值时，优先调用 get_data，metric=soc，query_mode=latest。

## English Content
When the user wants the latest soc value, call get_data with metric=soc and query_mode=latest.

## Keywords ZH
soc, SOC, battery_soc, state_of_charge, 怎么查, 如何调用

## Keywords EN
soc, SOC, battery_soc, state_of_charge, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
soc

## Related Docs
metric_soc

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
