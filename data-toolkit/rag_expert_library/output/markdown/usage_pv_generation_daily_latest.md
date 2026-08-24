# 如何调用 pv_generation_daily（latest） / How to call pv_generation_daily (latest)

- `doc_id`: `usage_pv_generation_daily_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pv_generation_daily`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 pv_generation_daily 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for pv_generation_daily.

## 中文内容
当用户想查询最新的 pv_generation_daily 数值时，优先调用 get_data，metric=pv_generation_daily，query_mode=latest。

## English Content
When the user wants the latest pv_generation_daily value, call get_data with metric=pv_generation_daily and query_mode=latest.

## Keywords ZH
pv_generation_daily, pv_daily_generation, daily_generation, 怎么查, 如何调用

## Keywords EN
pv_generation_daily, pv_daily_generation, daily_generation, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_daily",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pv_generation_daily

## Related Docs
metric_pv_generation_daily

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
