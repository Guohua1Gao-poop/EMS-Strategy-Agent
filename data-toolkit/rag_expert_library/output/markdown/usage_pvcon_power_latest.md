# 如何调用 pvcon_power（latest） / How to call pvcon_power (latest)

- `doc_id`: `usage_pvcon_power_latest`
- `doc_type`: `usage_scenario`
- `tool`: `get_data`
- `metric`: `pvcon_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
给出 pvcon_power 的推荐调用方式。

## English Summary
Provides the recommended invocation pattern for pvcon_power.

## 中文内容
当用户想查询最新的 pvcon_power 数值时，优先调用 get_data，metric=pvcon_power，query_mode=latest。

## English Content
When the user wants the latest pvcon_power value, call get_data with metric=pvcon_power and query_mode=latest.

## Keywords ZH
pvcon_power, dcdc_power_total, pv_converter_power, 怎么查, 如何调用

## Keywords EN
pvcon_power, dcdc_power_total, pv_converter_power, how to query, how to call

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pvcon_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pvcon_power

## Related Docs
metric_pvcon_power

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md, examples
