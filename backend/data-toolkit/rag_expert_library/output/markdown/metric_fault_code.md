# 指标定义：fault_code / Metric definition: fault_code

- `doc_id`: `metric_fault_code`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `fault_code`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
fault_code 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
fault_code is a timeseries metric with default query_mode latest.

## 中文内容
fault_code 的含义是：Primary fault code。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：fault_code, fault_code_1, tms_fault_code, pv_device_fault_code。别名包括：fault, device_fault_code。

## English Content
fault_code means: Primary fault code. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: fault_code, fault_code_1, tms_fault_code, pv_device_fault_code. Aliases: fault, device_fault_code.

## Keywords ZH
fault_code, fault, device_fault_code, Primary fault code

## Keywords EN
fault_code, fault, device_fault_code, Primary fault code

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "fault_code",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
fault_code

## Related Docs
usage_fault_code_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
