# get_data 覆盖边界说明 / Coverage boundaries of get_data

- `doc_id`: `coverage_get_data_boundaries`
- `doc_type`: `coverage_status`
- `tool`: `get_data`
- `metric`: `None`
- `query_mode`: `None`
- `category`: `None`
- `priority`: `high`

## 中文摘要
说明 get_data 适合查询哪些信息，以及哪些场景应退回底层工具。

## English Summary
Explains what get_data is good at and when to fall back to lower-level tools.

## 中文内容
get_data 适合查询高频业务指标和业务实体信息，例如 SOC、功率、设备、站点、告警、工单、日志。若需求非常底层、非常临时、或某个字段尚未注册成 metric，应退回 query_table、query_timeseries 或 query_sql。

## English Content
get_data is suitable for high-frequency business metrics and business entities such as SOC, power, devices, stations, alarms, work orders, and logs. If the request is low-level, ad-hoc, or references a field not registered as a metric yet, fall back to query_table, query_timeseries, or query_sql.

## Keywords ZH
覆盖范围, 边界, 回退, fallback

## Keywords EN
coverage, boundary, fallback, limitations

## Example Request
```json
null
```

## Example Response
```json
null
```

## Related Metrics


## Related Docs
protocol_get_data_request

## Source Files
DATA_METRIC_GUIDE.md, TOOL_SPEC.md
