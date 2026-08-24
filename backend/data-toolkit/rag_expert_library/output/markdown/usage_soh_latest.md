# 如何调用 soh（latest） / How to call soh (latest)

- `doc_id`: `usage_soh_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `soh`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 soh 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for soh.

## 中文内容
当用户想查询最新的 soh 数值时，优先调用 get_data，metric=soh，query_mode=latest。

## English Content
When the user wants the latest soh value, call get_data with metric=soh and query_mode=latest.

## Keywords ZH
soh, SOH, battery_soh, 怎么查, 如何调用

## Keywords EN
soh, SOH, battery_soh, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soh",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
soh

## Related Docs
metric_soh

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
