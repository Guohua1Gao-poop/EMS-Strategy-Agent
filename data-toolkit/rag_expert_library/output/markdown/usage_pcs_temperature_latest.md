# 如何调用 pcs_temperature（latest） / How to call pcs_temperature (latest)

- `doc_id`: `usage_pcs_temperature_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pcs_temperature`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 pcs_temperature 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for pcs_temperature.

## 中文内容
当用户想查询最新的 pcs_temperature 数值时，优先调用 get_data，metric=pcs_temperature，query_mode=latest。

## English Content
When the user wants the latest pcs_temperature value, call get_data with metric=pcs_temperature and query_mode=latest.

## Keywords ZH
pcs_temperature, pcs_temp, 怎么查, 如何调用

## Keywords EN
pcs_temperature, pcs_temp, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_temperature",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pcs_temperature

## Related Docs
metric_pcs_temperature

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
