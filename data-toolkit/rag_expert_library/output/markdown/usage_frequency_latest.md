# 如何调用 frequency（latest） / How to call frequency (latest)

- `doc_id`: `usage_frequency_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `frequency`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 frequency 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for frequency.

## 中文内容
当用户想查询最新的 frequency 数值时，优先调用 get_data，metric=frequency，query_mode=latest。

## English Content
When the user wants the latest frequency value, call get_data with metric=frequency and query_mode=latest.

## Keywords ZH
frequency, grid_frequency, system_frequency, 怎么查, 如何调用

## Keywords EN
frequency, grid_frequency, system_frequency, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "frequency",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
frequency

## Related Docs
metric_frequency

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
