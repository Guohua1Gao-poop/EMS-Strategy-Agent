# 指标定义：pvcon_power / Metric definition: pvcon_power

- `doc_id`: `metric_pvcon_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pvcon_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pvcon_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pvcon_power is a timeseries metric with default query_mode latest.

## 中文内容
pvcon_power 的含义是：PV converter total power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pvcon_total_power, dcdc_power。别名包括：dcdc_power_total, pv_converter_power。

## English Content
pvcon_power means: PV converter total power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pvcon_total_power, dcdc_power. Aliases: dcdc_power_total, pv_converter_power.

## Keywords ZH
pvcon_power, dcdc_power_total, pv_converter_power, PV converter total power

## Keywords EN
pvcon_power, dcdc_power_total, pv_converter_power, PV converter total power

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
usage_pvcon_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
